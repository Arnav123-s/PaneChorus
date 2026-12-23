"""The icon next to the clock on Linux, over D-Bus: StatusNotifierItem for the icon, com.canonical.dbusmenu for its menu and
org.freedesktop.Notifications for messages. KDE, Xfce, Cinnamon, LXQt and Ubuntu show such icons. Elsewhere there are only the messages.
"""

from __future__ import annotations

import html
import os
import threading
from typing import Any, Callable

from jeepney import DBusAddress, HeaderFields, MatchRule, MessageType, message_bus, new_error, new_method_call, new_method_return, new_signal
from jeepney.io.threading import ReceiveStopped, open_dbus_connection
from PIL import Image

from .tray import NAME, menu, picture, portrait

ITEM, MENU = "org.kde.StatusNotifierItem", "com.canonical.dbusmenu"
WATCHER = DBusAddress("/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", "org.kde.StatusNotifierWatcher")
MESSAGES = DBusAddress("/org/freedesktop/Notifications", "org.freedesktop.Notifications", "org.freedesktop.Notifications")
PROPERTIES = "org.freedesktop.DBus.Properties"
SIZES = (22, 32, 48)


def _pixels(image: Image.Image) -> tuple[int, int, bytes]:
    red, green, blue, alpha = image.split()
    return image.width, image.height, Image.merge("RGBA", (alpha, red, green, blue)).tobytes()


class LinuxTray:
    def __init__(self, do: Callable[[str], None]) -> None:
        self._do = do
        self._line, self._asks, self._paused, self._revision = "", False, False, 1
        self._asked: dict[int, tuple[str, str]] = {}  # calls that are not answered yet: what for, and which message
        self._messages: dict[str, int] = {}
        self.there = False  # whether a panel shows the icon
        self._bus = open_dbus_connection()
        for rule in (MatchRule(type="signal", interface=MESSAGES.interface, path=MESSAGES.object_path),
                     MatchRule(type="signal", interface="org.freedesktop.DBus", member="NameOwnerChanged", path="/org/freedesktop/DBus")):
            self._bus.send(message_bus.AddMatch(rule))
        self._register()
        threading.Thread(target=self._listen, name="tray", daemon=True).start()

    def state(self, line: str, asks: bool, paused: bool) -> None:
        self._line, self._asks, self._paused, self._revision = line, asks, paused, self._revision + 1
        item = DBusAddress("/StatusNotifierItem", interface=ITEM)
        self._send(new_signal(item, "NewIcon"))
        self._send(new_signal(item, "NewToolTip"))
        self._send(new_signal(DBusAddress("/Menu", interface=MENU), "LayoutUpdated", "ui", (self._revision, 0)))

    def notify(self, key: str, title: str, text: str, agent: dict) -> None:
        image = portrait(agent, 64)
        hints = {"desktop-entry": ("s", "panechorus"), "image-data": ("(iiibiiay)", (64, 64, 64 * 4, True, 8, 4, image.tobytes()))}
        self._ask("message", key, new_method_call(MESSAGES, "Notify", "susssasa{sv}i", (
            NAME, self._messages.get(key, 0), "", title, html.escape(text, quote=False), ["default", "Open"], hints, -1)))

    def forget(self, key: str) -> None:
        if number := self._messages.pop(key, 0):
            self._send(new_method_call(MESSAGES, "CloseNotification", "u", (number,)))

    def close(self) -> None:
        for key in list(self._messages):
            self.forget(key)
        self._bus.close()

    def _send(self, message: Any, serial: int | None = None) -> None:
        try:
            self._bus.send(message, serial=serial)
        except OSError:
            pass  # the user signs out

    def _ask(self, what: str, key: str, message: Any) -> None:
        serial = next(self._bus.outgoing_serial)
        self._asked[serial] = what, key
        self._send(message, serial)

    def _register(self) -> None:
        # The path alone: the panel then uses the connection that it came from.
        self._ask("icon", "", new_method_call(WATCHER, "RegisterStatusNotifierItem", "s", ("/StatusNotifierItem",)))

    # Everything below runs on the thread of the icon.
    def _listen(self) -> None:
        while True:
            try:
                message = self._bus.receive()
            except (ReceiveStopped, OSError, EOFError, ValueError, KeyError):
                return  # closed
            kind, fields = message.header.message_type, message.header.fields
            if kind in (MessageType.method_return, MessageType.error):
                what, key = self._asked.pop(fields.get(HeaderFields.reply_serial, 0), ("", ""))
                if what == "icon":
                    self.there = kind == MessageType.method_return
                elif what == "message" and kind == MessageType.method_return:
                    self._messages[key] = message.body[0]
            elif kind == MessageType.signal:
                self._heard(fields.get(HeaderFields.member), message.body)
            elif kind == MessageType.method_call:
                try:
                    answer = self._answer(fields.get(HeaderFields.interface, ""), fields.get(HeaderFields.member, ""), fields.get(HeaderFields.path, ""), message.body)
                except (KeyError, IndexError, TypeError, ValueError):
                    answer = None
                self._send(new_method_return(message, *answer) if answer is not None else new_error(message, "org.freedesktop.DBus.Error.UnknownMethod"))

    def _heard(self, signal: str | None, body: tuple) -> None:
        if signal == "NameOwnerChanged" and body[0] == WATCHER.bus_name:
            self.there = False
            if body[2]:  # the panel has started, or started again
                self._register()
        elif signal in ("ActionInvoked", "NotificationClosed") and body[0] in self._messages.values():
            self._messages = {key: number for key, number in self._messages.items() if number != body[0]}
            if signal == "ActionInvoked":
                self._do("open")

    def _answer(self, interface: str, member: str, path: str, body: tuple) -> tuple | None:
        if interface == PROPERTIES:
            known = self._icon() if path == "/StatusNotifierItem" else self._about_menu()
            return ("v", (known[body[1]],)) if member == "Get" else ("a{sv}", (known,)) if member == "GetAll" else None
        if interface == ITEM:
            if member in ("Activate", "SecondaryActivate"):
                self._do("open")
            return ("", ()) if member in ("Activate", "SecondaryActivate", "ContextMenu", "Scroll", "ProvideXdgActivationToken") else None
        if interface != MENU:
            return None
        items = self._items()
        if member == "GetLayout":
            if body[0]:
                return "u(ia{sv}av)", (self._revision, (body[0], items[body[0]], []))
            rows = [("(ia{sv}av)", (number, item, [])) for number, item in items.items() if number] if body[1] else []
            return "u(ia{sv}av)", (self._revision, (0, items[0], rows))
        if member == "GetGroupProperties":
            return "a(ia{sv})", ([(number, items[number]) for number in body[0] or items if number in items],)
        if member == "GetProperty":
            return "v", (items[body[0]][body[1]],)
        if member in ("Event", "EventGroup"):
            for number, what, *_ in [body] if member == "Event" else body[0]:
                if what == "clicked" and (chosen := menu(self._line, self._paused)[number - 1][1]):
                    self._do(chosen)
            return ("", ()) if member == "Event" else ("ai", ([],))
        return {"AboutToShow": ("b", (False,)), "AboutToShowGroup": ("aiai", ([], []))}.get(member)

    def _items(self) -> dict[int, dict]:
        items = {0: {"children-display": ("s", "submenu")}}
        for number, (says, does) in enumerate(menu(self._line, self._paused), 1):
            items[number] = {"label": ("s", says.replace("_", "__")), "enabled": ("b", bool(does)), "visible": ("b", True)} if says else {"type": ("s", "separator")}
        return items

    def _icon(self) -> dict[str, tuple[str, Any]]:
        pictures = [_pixels(picture(size, self._asks, self._paused)) for size in SIZES]
        return {
            "Category": ("s", "ApplicationStatus"), "Id": ("s", "panechorus"), "Title": ("s", NAME), "Status": ("s", "Active"), "WindowId": ("i", 0),
            "IconName": ("s", ""), "IconPixmap": ("a(iiay)", pictures), "IconThemePath": ("s", ""), "OverlayIconName": ("s", ""), "OverlayIconPixmap": ("a(iiay)", []),
            "AttentionIconName": ("s", ""), "AttentionIconPixmap": ("a(iiay)", []), "AttentionMovieName": ("s", ""),
            "ToolTip": ("(sa(iiay)ss)", ("", [], NAME, self._line)), "ItemIsMenu": ("b", False), "Menu": ("o", "/Menu"),
        }

    def _about_menu(self) -> dict[str, tuple[str, Any]]:
        return {"Version": ("u", 3), "TextDirection": ("s", "ltr"), "Status": ("s", "normal"), "IconThemePath": ("as", [])}


def raise_window() -> bool:
    from .desktop.linux import _Screen

    screen = _Screen()
    try:
        # Exactly this title, as the window of a browser that only shows PaneChorus has. Others can begin with it, such as an editor.
        found = next((handle for handle in screen.stack() if screen.title(handle) == NAME and screen.pid(handle) != os.getpid()), 0)
        if found:
            screen.activate(found)
        return bool(found)
    finally:
        screen.display.close()
