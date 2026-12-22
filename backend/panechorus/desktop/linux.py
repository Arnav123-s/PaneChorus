"""Real Linux control through AT-SPI, the accessibility service that GTK, Qt, Firefox, Chrome and LibreOffice speak.

The rules are those of ``windows.py``: background work never takes the user's
focus, mouse or keyboard, and where only real input works, ``NeedsInput`` is
raised. On X11 everything works. Wayland does not let a program see where
windows are, move the pointer or take pictures without asking each time, so
there agents read, click and write through AT-SPI only.
"""

from __future__ import annotations

import io
import os
import queue
import re
import select
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

from jeepney import DBusAddress, HeaderFields, MessageType, new_method_call
from jeepney.io.blocking import open_dbus_connection

from ..overlay import has_x11
from ..safety import TERMINALS
from . import DesktopError, Element, NeedsInput, PointerOverride, Snapshot, Window, is_web_address, keep_guard, whereabouts
from .pages import on_lines
from .posix import Commands, _clean_env, _normal
from .rooms import Rooms

A11Y = "org.a11y.atspi."
PROPERTIES = "org.freedesktop.DBus.Properties"
ROOT = ("org.a11y.atspi.Registry", "/org/a11y/atspi/accessible/root")
OWN_TITLE = "PaneChorus"
MAX_ELEMENTS = 90
MAX_VISITED = 1500
MAX_PAGE = 6000  # parts of a web page, most of them out of view
MAX_TEXT = 20_000
GLIDE_STEPS = 45
PATIENCE = (15, 40)  # seconds for a new window: of an app that is open already, and of one that has to start first

Ref = tuple[str, str]  # bus name and path of an accessible object

# name -> commands, the first one that is installed is used
APPS: dict[str, list[list[str]]] = {
    "notepad": [["gnome-text-editor", "--new-window"], ["gedit", "--new-window"], ["kwrite"], ["kate", "--new"], ["mousepad", "--opening-mode", "window"], ["xed", "--new-window"],
                ["pluma", "--new-window"], ["featherpad", "--win"], ["leafpad"]],
    "calculator": [["gnome-calculator"], ["kcalc"], ["mate-calc"], ["galculator"], ["qalculate-gtk"]],
    "paint": [["drawing"], ["kolourpaint"], ["pinta"], ["gimp"]],
    "wordpad": [["libreoffice", "--writer"], ["abiword"]],
    "explorer": [["nautilus", "--new-window"], ["dolphin", "--new-window"], ["nemo"], ["thunar"], ["caja"], ["pcmanfm-qt"], ["pcmanfm"]],
    "settings": [["gnome-control-center"], ["systemsettings"], ["cinnamon-settings"], ["xfce4-settings-manager"], ["mate-control-center"]],
    # Firefox comes last: agents cannot type in it yet while the user goes on in another window.
    "browser": [*([name, "--new-window", "--force-renderer-accessibility", "--no-first-run"] for name in (
        "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "microsoft-edge")), ["firefox", "--new-window"]],
}
APP_ALIASES = {
    "text editor": "notepad", "editor": "notepad", "gedit": "notepad", "kate": "notepad", "mousepad": "notepad", "calc": "calculator",
    "files": "explorer", "file manager": "explorer", "file explorer": "explorer", "nautilus": "explorer", "dolphin": "explorer",
    "firefox": "browser", "chrome": "browser", "chromium": "browser", "writer": "wordpad", "libreoffice": "wordpad",
}

FRAMES = {2, 16, 19, 23, 69}  # alert, dialog, file chooser, frame, window
PASSWORD, MENU, TEXT, COMBO = 40, 33, 61, 11
KINDS = {
    7: "CheckBox", 8: "CheckBox", 62: "Button", 43: "Button", 129: "Button", 11: "ComboBox", 32: "ListItem", 26: "ListItem", 56: "ListItem", 90: "ListItem",
    35: "MenuItem", 33: "MenuItem", 45: "RadioButton", 44: "RadioButton", 37: "TabItem", 88: "Hyperlink", 91: "TreeItem",
    61: "Edit", 79: "Edit", 40: "Edit", 52: "Edit", 77: "Edit",
    82: "Document", 92: "Document", 93: "Document", 94: "Document", 95: "Document", 96: "Document",
    29: "Text", 73: "Text", 83: "Text", 116: "Text", 54: "Text",
}
# What reading a window needs to know about every element, and about the ones that show.
BATCH = 40
FIRST_QUESTIONS = ((A11Y + "Accessible", "GetRole", None, ()), (A11Y + "Accessible", "GetState", None, ()))
WHERE = (A11Y + "Component", "GetExtents", "u", (0,))
MORE_QUESTIONS = (
    (A11Y + "Accessible", "GetChildren", None, ()), (A11Y + "Accessible", "GetInterfaces", None, ()),
    (PROPERTIES, "Get", "ss", (A11Y + "Accessible", "Name")),
)
ACTIVE, CHECKED, EDITABLE, ENABLED, FOCUSED, SENSITIVE, SHOWING, HAS_POPUP = 1, 4, 7, 8, 12, 24, 25, 42
# What an application may call the action that a click does. Others, such as "clipboard.cut", are not a click.
WEB, LINK, BUSY, ASKS = 95, 88, 3, (2, 16)  # an alert or a dialog of the browser asks something
# Browsers and apps built on Chromium. Their pages take typing from a program only as keys, see ``_told_it_has_focus``.
CHROMIUM = re.compile(r"chrom|brave|msedge|microsoft-edge|vivaldi|opera")
# What the window belongs to when the browser was open already, and the command only asked it for one more.
RUNS_AS = {"google-chrome": "chrome", "microsoft-edge": "msedge"}
MODIFIERS = {"Shift_L": 1, "Control_L": 4, "Alt_L": 8, "Super_L": 64}
CLICKS = ("click", "press", "activate", "toggle", "jump", "select", "open", "invoke", "do default", "check", "uncheck", "switch", "clickancestor")

KEYS = {
    "ctrl": "Control_L", "control": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "win": "Super_L", "super": "Super_L", "enter": "Return", "return": "Return",
    "tab": "Tab", "esc": "Escape", "escape": "Escape", "delete": "Delete", "del": "Delete", "backspace": "BackSpace", "home": "Home", "end": "End",
    "pageup": "Prior", "pagedown": "Next", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "space": "space", "insert": "Insert",
    **{f"f{n}": f"F{n}" for n in range(1, 13)},
}


def _comes_from(pid: int, starter: int) -> bool:
    """Whether a process was started by another one, or by one that that one started."""
    for _ in range(12):
        if pid == starter:
            return True
        try:
            pid = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError):
            return False
        if pid <= 1:
            return False
    return False


def _process_name(pid: int) -> str:
    """The program, or for a script what it is called, such as ``drawing`` and not ``python3``."""
    try:
        words = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "replace").split("\0")
    except OSError:
        return ""
    if " " in words[0]:  # Chrome puts everything into one, with the address that it opened at the end
        try:
            words = [os.readlink(f"/proc/{pid}/exe").removesuffix(" (deleted)")]
        except OSError:
            words = [words[0].split(" ")[0]]
    name = os.path.basename(words[0]).lower()
    if re.match(r"(python|gjs|perl|bash|sh$|java|electron)", name):
        script = next((w for w in words[1:] if w and not w.startswith("-")), "")
        name = os.path.basename(script).lower() or name
    return name


def _is_own(title: str, pid: int, process: str) -> bool:
    # Agents must never see or click PaneChorus itself, or one could approve its own request.
    if pid == os.getpid() or title.startswith(OWN_TITLE):
        return True
    return process in TERMINALS and OWN_TITLE.lower() in title.lower()


class _Bus:
    """The accessibility bus. One connection per thread."""

    def __init__(self) -> None:
        session = open_dbus_connection("SESSION")
        try:
            status = DBusAddress("/org/a11y/bus", "org.a11y.Bus", PROPERTIES)
            # Applications only answer while this is on, like when a screen reader runs.
            self._send(session, new_method_call(status, "Set", "ssv", ("org.a11y.Status", "IsEnabled", ("b", True))))
            address = self._send(session, new_method_call(DBusAddress("/org/a11y/bus", "org.a11y.Bus", "org.a11y.Bus"), "GetAddress"))[0]
        finally:
            session.close()
        self.connection = open_dbus_connection(address)
        self._ahead: dict[tuple, Any] = {}

    @staticmethod
    def _send(connection: Any, message: Any) -> tuple:
        reply = connection.send_and_get_reply(message, timeout=3)
        if reply.header.message_type == MessageType.error:
            raise LookupError(str(reply.body))
        return reply.body

    def call(self, ref: Ref, interface: str, method: str, signature: str | None = None, body: tuple = ()) -> tuple:
        if (known := self._ahead.get((ref, method, body))) is not None:
            if isinstance(known, LookupError):
                raise known
            return known
        return self._send(self.connection, new_method_call(DBusAddress(ref[1], ref[0], interface), method, signature, body))

    def look_ahead(self, refs: list[Ref], *questions: tuple) -> None:
        """Ask all questions about all elements at once, instead of waiting for each answer. ``call`` then finds the answers here."""
        waiting = {}
        for ref in refs:
            for interface, method, signature, body in questions:
                serial = next(self.connection.outgoing_serial)
                self.connection.send(new_method_call(DBusAddress(ref[1], ref[0], interface), method, signature, body), serial=serial)
                waiting[serial] = (ref, method, body)
        deadline = time.monotonic() + 3
        while waiting:
            reply = self.connection.receive(timeout=max(deadline - time.monotonic(), 0.01))
            if key := waiting.pop(reply.header.fields.get(HeaderFields.reply_serial), None):
                failed = reply.header.message_type == MessageType.error
                self._ahead[key] = LookupError(str(reply.body)) if failed else reply.body

    def forget(self) -> None:
        self._ahead.clear()

    def name(self, ref: Ref) -> str:
        return str(self.call(ref, PROPERTIES, "Get", "ss", (A11Y + "Accessible", "Name"))[0][1])

    def role(self, ref: Ref) -> int:
        return self.call(ref, A11Y + "Accessible", "GetRole")[0]

    def children(self, ref: Ref) -> list[Ref]:
        return [tuple(child) for child in self.call(ref, A11Y + "Accessible", "GetChildren")[0]]

    def states(self, ref: Ref) -> set[int]:
        low, high = self.call(ref, A11Y + "Accessible", "GetState")[0]
        bits = low | high << 32
        return {n for n in range(64) if bits >> n & 1}

    def interfaces(self, ref: Ref) -> set[str]:
        return {name.rsplit(".", 1)[1] for name in self.call(ref, A11Y + "Accessible", "GetInterfaces")[0]}

    def box(self, ref: Ref, relative: bool = False) -> tuple[int, int, int, int]:
        left, top, width, height = self.call(ref, A11Y + "Component", "GetExtents", "u", (int(relative),))[0]
        return (left, top, left + width, top + height)

    def text(self, ref: Ref) -> str:
        return self.call(ref, A11Y + "Text", "GetText", "ii", (0, MAX_TEXT))[0] if self._length(ref) > MAX_TEXT else \
            self.call(ref, A11Y + "Text", "GetText", "ii", (0, -1))[0]

    def _length(self, ref: Ref) -> int:
        return self.call(ref, PROPERTIES, "Get", "ss", (A11Y + "Text", "CharacterCount"))[0][1]

    def click_number(self, ref: Ref) -> int | None:
        names = [str(a[0]).lower() for a in self.call(ref, A11Y + "Action", "GetActions")[0]]
        if len(names) > 1 and not any(names):  # Chrome only tells them one by one
            names = [str(self.call(ref, A11Y + "Action", "GetName", "i", (n,))[0]).lower() for n in range(len(names))]
        return next((names.index(wanted) for wanted in CLICKS if wanted in names), 0 if names == [""] else None)

    def pid(self, bus_name: str) -> int:
        return self.call(("org.freedesktop.DBus", "/org/freedesktop/DBus"), "org.freedesktop.DBus", "GetConnectionUnixProcessID", "s", (bus_name,))[0]

    def frames(self) -> list[tuple[Ref, str, int]]:
        """Every window of every application that answers: reference, title and process id."""
        found = []
        for app in self.children(ROOT):
            try:
                pid = self.pid(app[0])
                for ref in self.children(app):
                    if self.role(ref) in FRAMES:
                        found.append((ref, self.name(ref), pid))
            except (LookupError, TimeoutError):
                continue
        return found


class _Screen:
    """What X11 knows: windows, focus, pointer and keys. One connection per thread."""

    def __init__(self) -> None:
        from Xlib import X, XK, display, error

        self.X, self.XK, self.gone = X, XK, (error.BadWindow, error.BadDrawable, error.BadMatch)
        self.display = display.Display()
        self.display.set_error_handler(lambda *_: None)  # a window that closed meanwhile is normal
        self.root = self.display.screen().root

    def _get(self, window: Any, name: str) -> Any:
        try:
            found = window.get_full_property(self.display.intern_atom(name), self.X.AnyPropertyType)
        except self.gone:
            return None
        return found.value if found else None

    def window(self, handle: int) -> Any:
        return self.display.create_resource_object("window", handle)

    def stack(self) -> list[int]:
        """The windows of applications, the front one first."""
        order, known = ([int(h) for h in self._get(self.root, name) or ()] for name in ("_NET_CLIENT_LIST_STACKING", "_NET_CLIENT_LIST"))
        if set(order) >= set(known):
            return order[::-1]
        # Xfce says nothing about the order until it changes for the first time.
        front = self.front()
        return sorted((h for h in known if h not in order), key=lambda h: h != front) + order[::-1]

    def title(self, handle: int) -> str:
        found = self._get(self.window(handle), "_NET_WM_NAME") or self._get(self.window(handle), "WM_NAME") or b""
        return found.decode("utf-8", "replace") if isinstance(found, bytes) else str(found)

    def pid(self, handle: int) -> int:
        found = self._get(self.window(handle), "_NET_WM_PID")
        return int(found[0]) if found is not None and len(found) else 0

    def made_by(self, handle: int) -> int:
        """The process that made a window, which X11 knows before the window says so."""
        from Xlib.ext import res

        for found in self.display.res_query_client_ids([{"client": handle, "mask": res.LocalClientPIDMask}]).ids:
            if found.value:
                return int(found.value[0])
        return 0

    def usual(self, handle: int) -> bool:
        """Not a panel, the desktop background or a notification."""
        found = self._get(self.window(handle), "_NET_WM_WINDOW_TYPE")
        kinds = {self.display.get_atom_name(a) for a in found} if found is not None else set()
        return not kinds or any(k.endswith(("_NORMAL", "_DIALOG", "_UTILITY")) for k in kinds)

    def minimized(self, handle: int) -> bool:
        found = self._get(self.window(handle), "_NET_WM_STATE")
        return found is not None and self.display.intern_atom("_NET_WM_STATE_HIDDEN") in found

    def box(self, handle: int) -> tuple[int, int, int, int]:
        try:
            window = self.window(handle)
            size, place = window.get_geometry(), window.translate_coords(self.root, 0, 0)
        except self.gone as exc:
            raise DesktopError("That window is closed.") from exc
        return (-place.x, -place.y, size.width - place.x, size.height - place.y)

    def front(self) -> int:
        found = self._get(self.root, "_NET_ACTIVE_WINDOW")
        return int(found[0]) if found is not None and len(found) else 0

    def activate(self, handle: int) -> None:
        from Xlib.protocol import event

        message = event.ClientMessage(window=self.window(handle), client_type=self.display.intern_atom("_NET_ACTIVE_WINDOW"), data=(32, [2, self.X.CurrentTime, 0, 0, 0]))
        self.root.send_event(message, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
        self.display.sync()

    def desktop_of(self, handle: int) -> int | None:
        """The number of its workspace. None if it is on all of them."""
        found = self._get(self.window(handle), "_NET_WM_DESKTOP")
        return None if found is None or not len(found) or found[0] == 0xFFFFFFFF else int(found[0])

    def elsewhere(self, handle: int) -> bool:
        """On a workspace that the user is not looking at."""
        there = self.desktop_of(handle)
        return there is not None and there != self.number("_NET_CURRENT_DESKTOP")

    def number(self, name: str) -> int:
        found = self._get(self.root, name)
        return int(found[0]) if found is not None and len(found) else 0

    def tell(self, name: str, value: int, handle: int = 0) -> None:
        """Ask the window manager for something."""
        from Xlib.protocol import event

        message = event.ClientMessage(window=self.window(handle) if handle else self.root, client_type=self.display.intern_atom(name),
                                      data=(32, [value, 2 if handle else self.X.CurrentTime, 0, 0, 0]))
        self.root.send_event(message, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
        self.display.sync()

    def at(self, x: int, y: int) -> int:
        """The window that the user sees at this point."""
        for handle in self.stack():
            if not self.minimized(handle) and not self.elsewhere(handle):
                left, top, right, bottom = self.box(handle)
                if left <= x < right and top <= y < bottom:
                    return handle
        return 0

    def under_pointer(self) -> int:
        """The application's window that a click would go to, or 0 for anything else, such as a panel or our own approval card."""
        known, window = set(self.stack()), self.root
        while window := window.query_pointer().child:
            if window.id in known:
                return window.id
        return 0

    def idle_ms(self) -> int:
        return self.root.screensaver_query_info().idle

    def pointer(self) -> tuple[int, int]:
        found = self.root.query_pointer()
        return found.root_x, found.root_y

    def move(self, x: int, y: int) -> None:
        self.root.warp_pointer(x, y)
        self.display.sync()

    def press(self, button: int) -> None:
        for kind in (self.X.ButtonPress, self.X.ButtonRelease):
            self.display.xtest_fake_input(kind, button)
            self.display.sync()
            time.sleep(0.04)

    def _stroke(self, kind: int, code: int, held: int, only: int) -> None:
        """One key of the real keyboard, or one that only this window gets."""
        if not only:
            self.display.xtest_fake_input(kind, code)
            return
        from Xlib.protocol import event

        window = self.window(only)
        window.send_event((event.KeyPress if kind == self.X.KeyPress else event.KeyRelease)(
            time=self.X.CurrentTime, root=self.root, window=window, same_screen=1, child=self.X.NONE,
            root_x=0, root_y=0, event_x=0, event_y=0, state=held, detail=code))

    def tell_focus(self, handle: int, has_it: bool) -> None:
        """Chromium ignores keys while it thinks that its window is in the background. The user's focus stays where it is."""
        from Xlib.protocol import event

        window = self.window(handle)
        message = (event.FocusIn if has_it else event.FocusOut)(window=window, mode=self.X.NotifyNormal, detail=self.X.NotifyNonlinear)
        window.send_event(message, event_mask=self.X.FocusChangeMask)
        self.display.sync()

    def show_behind(self, handle: int, gently: bool = False) -> None:
        """Bring back a minimized window, below all others. ``gently`` is a way in which it never gets the focus, but not every window manager knows it."""
        window = self.window(handle)
        if gently:
            from Xlib.protocol import event

            message = event.ClientMessage(window=window, client_type=self.display.intern_atom("WM_CHANGE_STATE"), data=(32, [1, 0, 0, 0, 0]))  # 1: normal
            self.root.send_event(message, event_mask=self.X.SubstructureRedirectMask | self.X.SubstructureNotifyMask)
        else:
            window.map()
        window.configure(stack_mode=self.X.Below)
        self.display.sync()

    def tell_visible(self, handle: int) -> None:
        """Chromium stops drawing a page, and saying what is on it, while other windows cover it. Then nobody could work there."""
        from Xlib.protocol import event

        window = self.window(handle)
        window.send_event(event.VisibilityNotify(window=window, state=self.X.VisibilityUnobscured), event_mask=self.X.VisibilityChangeMask)
        self.display.sync()

    def keys(self, names: list[str], only: int = 0) -> None:
        """Hold all of these down together, then let go in reverse."""
        codes = [self.display.keysym_to_keycode(self.XK.string_to_keysym(n)) for n in names]
        if not all(codes):
            raise DesktopError("This keyboard does not have one of those keys.")
        held = sum({MODIFIERS.get(n, 0) for n in names[:-1]})
        for kind, order in ((self.X.KeyPress, codes), (self.X.KeyRelease, codes[::-1])):
            for code in order:
                self._stroke(kind, code, held if code == codes[-1] else 0, only)
            self.display.sync()
            time.sleep(0.03)

    def type(self, text: str, only: int = 0) -> None:
        """Type any text. Characters that the user's keyboard does not have borrow an unused key for a moment."""
        first, last = self.display.display.info.min_keycode, self.display.display.info.max_keycode
        table = self.display.get_keyboard_mapping(first, last - first + 1)
        spare = next((first + i for i, row in reversed(list(enumerate(table))) if not any(row)), 0)
        shift = self.display.keysym_to_keycode(self.XK.string_to_keysym("Shift_L"))
        borrowed = False  # every change makes the window manager and all applications read the whole keyboard again
        try:
            for char in text.replace("\r\n", "\n"):
                sym = {"\n": 0xFF0D, "\t": 0xFF09}.get(char) or (ord(char) if ord(char) < 256 else 0x01000000 | ord(char))
                code, level = next(((c, lv) for c, lv in self.display.keysym_to_keycodes(sym) if lv in (0, 1)), (0, 0))
                if not code:
                    if not spare:
                        raise DesktopError(f"The keyboard cannot type {char!r}.")
                    borrowed = True
                    self.display.change_keyboard_mapping(spare, [(sym, sym)])
                    self.display.sync()
                    time.sleep(0.02)  # applications read the new key first
                    code, level = spare, 0
                strokes = [(self.X.KeyPress, code), (self.X.KeyRelease, code)]
                if only and char == "\n":
                    level = 1  # Enter alone would send a form or a message
                if level and not only:
                    strokes = [(self.X.KeyPress, shift), *strokes, (self.X.KeyRelease, shift)]
                for kind, key in strokes:
                    self._stroke(kind, key, level, only)
                self.display.sync()
                time.sleep(0.005)
        finally:
            if borrowed:
                self.display.change_keyboard_mapping(spare, [(0, 0)])
                self.display.sync()


class _Workspaces:
    """How Linux window managers do it, see ``rooms.py``. The number of a workspace is its name."""

    def __init__(self, screen: Callable[[], _Screen]) -> None:
        self._screen = screen

    def _wait(self, done: Callable[[], bool]) -> bool:
        for _ in range(20):
            if done():
                return True
            time.sleep(0.05)
        return False

    def here(self) -> int:
        return self._screen().number("_NET_CURRENT_DESKTOP")

    def exists(self, desktop: int) -> bool:
        return desktop < self._screen().number("_NET_NUMBER_OF_DESKTOPS")

    def add(self, name: str) -> int:
        screen = self._screen()
        count = screen.number("_NET_NUMBER_OF_DESKTOPS")
        screen.tell("_NET_NUMBER_OF_DESKTOPS", count + 1)
        if self._wait(lambda: screen.number("_NET_NUMBER_OF_DESKTOPS") > count):
            return count
        # GNOME decides about the number itself and always keeps an empty one at the end.
        if count > 1 and self.here() != count - 1 and not self.used(count - 1):
            return count - 1
        raise DesktopError("This desktop does not let PaneChorus add a workspace.")

    def remove(self, desktop: int) -> None:
        count = self._screen().number("_NET_NUMBER_OF_DESKTOPS")
        if desktop == count - 1:  # another one in between would give the ones behind it a new number
            self._screen().tell("_NET_NUMBER_OF_DESKTOPS", count - 1)
            self._wait(lambda: self._screen().number("_NET_NUMBER_OF_DESKTOPS") < count)

    def go(self, desktop: int) -> None:
        self._screen().tell("_NET_CURRENT_DESKTOP", desktop)
        if not self._wait(lambda: self.here() == desktop):
            raise DesktopError("The desktop did not switch.")

    def of(self, handle: int) -> int | None:
        return self._screen().desktop_of(handle)

    def move(self, handle: int, desktop: int) -> None:
        self._screen().tell("_NET_WM_DESKTOP", desktop, handle)
        if not self._wait(lambda: self.of(handle) == desktop):
            raise DesktopError("The window did not move to the other workspace.")

    def everywhere(self, on: bool) -> None:
        screen = self._screen()
        for handle in screen.stack():
            pid = screen.pid(handle)
            if _is_own(screen.title(handle), pid, _process_name(pid)):
                screen.tell("_NET_WM_DESKTOP", 0xFFFFFFFF if on else self.here(), handle)

    def used(self, desktop: int) -> bool:
        screen = self._screen()
        return any(screen.desktop_of(h) == desktop for h in screen.stack())


_starts: queue.SimpleQueue[threading.Thread] | None = None


def guards_go_first() -> None:
    """Call this before the program lowers its own priority. On Linux a thread has the priority of the one that
    started it, so focus guards are started by a thread that kept the normal one: they have only milliseconds."""
    global _starts
    waiting = _starts = queue.SimpleQueue()

    def starter() -> None:
        while True:
            waiting.get().start()

    threading.Thread(target=starter, name="focus guard starter", daemon=True).start()


class _FocusGuard:
    """While an agent works, keeps the keyboard with the user when the agent's app opens windows.

    A new window can ask not to get the focus, by a user time of 0, and one that
    says it takes no input gets none either. So new windows of the agent's app
    say both until they are on the screen. If one gets it all the same, the
    focus goes straight back. If the user goes to another window meanwhile, that
    is the one that keeps it.
    """

    def __init__(self, previous: int, is_agents: Callable[[int], bool], is_agents_app: Callable[[int], bool], agents: frozenset[int], returning: int = 0, by_app: bool = False) -> None:
        """``returning`` is a minimized window of the agent that is about to come back. With ``by_app``, new windows of other apps are the user's."""
        self._by_app = by_app
        self._from_app: dict[int, bool] = {}
        self._returning = returning
        self._previous, self._is_agents, self._is_agents_app, self._agents = previous, is_agents, is_agents_app, agents
        self._timeless: set[int] = set()
        self._leaving_until = self._clicked_until = self._asked_at = 0.0
        self._done = threading.Event()
        self._ready = threading.Event()
        self._appearing_until = 0.0  # a window of the agent has just come up
        self._holding_until = self._held_at = 0.0
        self._thread = threading.Thread(target=self._watch, name="focus guard", daemon=True)
        if _starts:
            _starts.put(self._thread)
        else:
            self._thread.start()
        self._ready.wait(2)

    def close(self) -> None:
        self._done.set()
        self._thread.join()

    def _watch(self) -> None:
        self._screen = screen = _Screen()
        self._hints, self._protocols, self._take_focus, self._atom = (screen.display.intern_atom(n) for n in ("WM_HINTS", "WM_PROTOCOLS", "WM_TAKE_FOCUS", "ATOM"))
        x11 = screen.X
        active, user_time, cardinal = (screen.display.intern_atom(n) for n in ("_NET_ACTIVE_WINDOW", "_NET_WM_USER_TIME", "CARDINAL"))
        screen.root.change_attributes(event_mask=x11.SubstructureNotifyMask | x11.PropertyChangeMask)
        # None: another agent's window has the keyboard just now, so it is not known yet where in the user's window it was.
        self._users_focus = screen.display.get_input_focus().focus if screen.front() == self._previous else None
        if self._users_focus is not None and not isinstance(self._users_focus, int):
            self._users_focus.change_attributes(event_mask=x11.FocusChangeMask)  # the quickest sign
        self._user_time, self._cardinal = user_time, cardinal
        # KWin does not notice a focus that did not come from KWin, and then goes on naming the wrong window as the active one.
        manager = screen._get(screen.root, "_NET_SUPPORTING_WM_CHECK")
        self._kwin = bool(manager) and screen.title(int(manager[0])) == "KWin"
        self._give_time(self._previous)
        self._elsewhere, self._window_type = (screen.display.intern_atom(n) for n in ("_NET_WM_USER_TIME_WINDOW", "WINDOW"))
        said: dict[int, dict] = {}  # new windows, and what they said themselves
        restore: dict[int, float] = {}  # when to put that back
        users: set[int] = set()  # new windows of others
        if self._returning:
            said[self._returning] = {}
            screen.window(self._returning).change_attributes(event_mask=x11.PropertyChangeMask | x11.StructureNotifyMask)
            self._silence(self._returning, said[self._returning])
        screen.display.sync()
        self._ready.set()
        try:
            while not self._done.is_set():
                appearing = time.monotonic() < self._appearing_until or self._holding_until
                select.select([screen.display], [], [], 0.004 if appearing else 0.02)
                while screen.display.pending_events():
                    event = screen.display.next_event()
                    if event.type == x11.CreateNotify and not event.override:
                        if not self._is_agents_app(self._screen.made_by(event.window.id)):
                            users.add(event.window.id)
                            event.window.change_attributes(event_mask=x11.StructureNotifyMask)
                            continue
                        event.window.change_property(user_time, cardinal, 32, [0])
                        said[event.window.id] = {}
                        event.window.change_attributes(event_mask=x11.PropertyChangeMask | x11.StructureNotifyMask)
                        self._silence(event.window.id, said[event.window.id])
                    elif event.type == x11.PropertyNotify and event.window.id in said:
                        # Only what matters: there are many changes, and just milliseconds until the window shows.
                        if event.atom in (self._hints, self._protocols, self._elsewhere, self._user_time) and event.window.id not in restore:
                            self._silence(event.window.id, said[event.window.id])
                    elif event.type == x11.MapNotify and event.window.id in users:
                        self._leaving_until = time.monotonic() + 1.5  # the user opened something, so do not hold on to the old window
                    elif event.type == x11.MapNotify and event.window.id in said:
                        self._appearing_until = time.monotonic() + 1
                        self._holding_until = self._holding_until and min(self._held_at + 0.3, time.monotonic() + 0.1)
                        restore[event.window.id] = time.monotonic() + 0.3
                    elif event.type == x11.FocusOut or (event.type == x11.PropertyNotify and event.atom == active):
                        self._give_back()
                for handle, when in list(restore.items()):
                    if time.monotonic() > when:
                        self._restore(handle, said.pop(handle))
                        del restore[handle]
                self._give_back()
                self._let_go()
        finally:
            for handle, before in said.items():
                self._restore(handle, before)
            for handle in self._timeless:
                screen.window(handle).delete_property(user_time)
            screen.display.sync()
            screen.display.close()

    def _hold_the_keys(self, handle: int) -> None:
        """Right before its window shows, an app often asks for the keyboard itself, which is too quick to be taken back.

        So the keys wait in the X server for a moment, at most 0.3 s, and then all go to the window of the user. If this program ends, they go on at once.
        """
        if self._holding_until or handle == self._returning or self._screen.front() != self._previous:
            return
        x11, self._held_at = self._screen.X, time.monotonic()
        # The keys are frozen, and the mouse goes on.
        if self._screen.root.grab_keyboard(True, x11.GrabModeAsync, x11.GrabModeSync, x11.CurrentTime) == x11.GrabSuccess:
            self._holding_until = self._held_at + 0.15

    def _let_go(self) -> None:
        clock = time.monotonic()
        if self._holding_until and (clock > self._held_at + 0.3 or (clock > self._holding_until and self._screen.display.get_input_focus().focus == self._users_focus)):
            self._holding_until = 0.0
            self._screen.display.ungrab_keyboard(self._screen.X.CurrentTime)
            self._screen.display.flush()

    def _give_time(self, handle: int) -> None:
        """Window managers compare the two windows, and without a time of its own the user's window would lose."""
        window = self._screen.window(handle)
        if all(self._screen._get(window, name) is None for name in ("_NET_WM_USER_TIME", "_NET_WM_USER_TIME_WINDOW")):
            window.change_property(self._user_time, self._cardinal, 32, [1])
            self._timeless.add(handle)

    def _follow(self, now: int, focus: Any) -> None:
        """The user went to another window of theirs."""
        if now != self._previous:
            self._previous = whereabouts.users = now
            self._give_time(now)
        self._users_focus = focus
        if focus is not None:
            focus.change_attributes(event_mask=self._screen.X.FocusChangeMask)

    def _is_the_agents(self, handle: int) -> bool:
        """The user can open something as well just now, and that must not lose the keyboard."""
        if handle != self._previous and whereabouts.is_agents(handle, self._screen):
            return True
        if not self._is_agents(handle) or not self._by_app:
            return self._is_agents(handle)
        if handle not in self._from_app:
            pid = self._screen.made_by(handle)
            self._from_app[handle] = not pid or self._is_agents_app(pid)
        return self._from_app[handle]

    def _is_users(self, handle: int) -> bool:
        return bool(handle) and not self._is_the_agents(handle) and handle not in self._agents

    def _watch_hands(self) -> None:
        """A click says where the user wants to be, before the window manager gets there. With other keys they may be on their way too."""
        mask = self._screen.root.query_pointer().mask
        if mask & 0x74C:  # a mouse button, Ctrl, Alt or the Super key
            self._leaving_until = time.monotonic() + 0.4
        if mask & 0x700 and self._is_users(clicked := self._screen.under_pointer()):
            self._clicked_until = time.monotonic() + 0.5
            if clicked != self._previous:
                self._follow(clicked, None)

    def _give_back(self) -> None:
        self._watch_hands()
        screen, now, clock = self._screen, self._screen.front(), time.monotonic()
        focus = screen.display.get_input_focus().focus
        clicked = clock < self._clicked_until
        if not isinstance(focus, int) and focus != self._users_focus and self._is_users(now) and (now == self._previous or not clicked) \
                and screen.made_by(focus.id) == screen.made_by(now) and not self._is_agents_app(screen.made_by(now)):
            self._follow(now, focus)
        users = not isinstance(focus, int) and focus == self._users_focus
        wrong = bool(now) and now != self._previous and (self._is_the_agents(now) or clicked)
        if users and not self._kwin and (clock < self._appearing_until or wrong) and clock > self._leaving_until:
            # X11 refuses a request for the focus that is older than the last time it was set, so set it again just now.
            # Not right after the user pressed a mouse button, Alt or such: that would beat their own way to another window.
            focus.set_input_focus(screen.X.RevertToParent, screen.X.CurrentTime)
        taken = not isinstance(focus, int) and focus != self._users_focus and self._is_agents_app(screen.made_by(focus.id))
        if (taken or wrong) and self._previous in screen.stack():
            if taken and not self._kwin and self._users_focus is not None and not isinstance(self._users_focus, int):
                self._users_focus.set_input_focus(screen.X.RevertToParent, screen.X.CurrentTime)  # at once, the window manager follows
            if clock > self._asked_at + 0.05:  # it needs a moment, and requests that pile up would still work after the user went elsewhere
                self._asked_at = clock
                screen.activate(self._previous)

    def _silence(self, handle: int, said: dict) -> None:
        """Applications can say it again before the window shows, so this runs on every change."""
        screen, window = self._screen, self._screen.window(handle)
        hints, protocols = screen._get(window, "WM_HINTS"), screen._get(window, "WM_PROTOCOLS")
        elsewhere = screen._get(window, "_NET_WM_USER_TIME_WINDOW")
        if elsewhere or (hints and len(hints) > 1 and hints[0] & 1 and hints[1]):  # GTK makes such a window for its user time a few milliseconds before it shows
            self._hold_the_keys(handle)
        if elsewhere:
            # GTK keeps the user time in a window of its own and writes it again and again, so that must not count for now.
            said[self._elsewhere] = (self._window_type, list(elsewhere))
            window.delete_property(self._elsewhere)
        if (since := screen._get(window, "_NET_WM_USER_TIME")) is None or since[0]:
            window.change_property(self._user_time, self._cardinal, 32, [0])
        screen.display.flush()
        if hints is None or len(hints) < 2:  # Chrome says nothing about it, and then gets the keyboard
            hints = [1, 1, 0, 0, 0, 0, 0, 0, 0]
        if protocols is not None and self._take_focus in protocols:
            said[self._protocols] = (self._atom, list(protocols))
            window.change_property(self._protocols, said[self._protocols][0], 32, [a for a in protocols if a != self._take_focus])
        if not hints[0] & 1 or hints[1]:  # 1: says something about input
            said[self._hints] = (self._hints, list(hints))
            window.change_property(self._hints, self._hints, 32, [hints[0] | 1, 0, *hints[2:]])
        screen.display.flush()

    def _restore(self, handle: int, said: dict) -> None:
        for name, (kind, value) in said.items():
            self._screen.window(handle).change_property(name, kind, 32, value)
        self._screen.display.sync()


class LinuxDesktop(Commands):
    available = True
    aliases = APP_ALIASES
    system = "linux"

    def __init__(self) -> None:
        super().__init__()
        self._thread = threading.local()
        sys.setswitchinterval(0.001)  # so that the focus guard gets its turn quickly while other threads read windows
        self._x11 = has_x11()
        self._launch_lock = threading.Lock()
        self._numbers: dict[Ref, int] = {}  # on Wayland windows have no number, so they get one
        self._known: dict[int, Ref] = {}
        self._controls: dict[str, tuple[int, dict[int, tuple[Ref, int, set[int]]]]] = {}
        self._bus.call(ROOT, A11Y + "Accessible", "GetRole")  # fails here if there is no accessibility service
        self.note = "" if self._x11 else (
            "This is a Wayland session: agents read, click and write, but cannot show their cursors, press keys or borrow your mouse. "
            "Choose an X11 (Xorg) session when you sign in for everything."
        )
        self._rooms: Rooms | None = None
        if self._x11:
            self._screen.front()

    @property
    def rooms(self) -> Rooms | None:
        # Asked again until the window manager says that it has desktops: it may start after us.
        if self._rooms is None and self._x11 and self._screen.number("_NET_NUMBER_OF_DESKTOPS"):
            self._rooms = Rooms(_Workspaces(lambda: self._screen))
        return self._rooms

    @property
    def _bus(self) -> _Bus:
        if not hasattr(self._thread, "bus"):
            self._thread.bus = _Bus()
        return self._thread.bus

    @property
    def _screen(self) -> _Screen:
        if not hasattr(self._thread, "screen"):
            self._thread.screen = _Screen()
        return self._thread.screen

    # -- windows ----------------------------------------------------------
    def windows(self) -> list[Window]:
        found = []
        if self._x11:
            screen = self._screen
            for handle in screen.stack():
                title, pid = screen.title(handle), screen.pid(handle)
                process = _process_name(pid)
                if title and screen.usual(handle) and not _is_own(title, pid, process):
                    try:
                        found.append(Window(handle, title, process, screen.box(handle)))
                    except DesktopError:
                        continue
            return found
        for ref, title, pid in self._bus.frames():
            process = _process_name(pid)
            if title and not _is_own(title, pid, process):
                handle = self._numbers.setdefault(ref, len(self._numbers) + 1)
                self._known[handle] = ref
                found.append(Window(handle, title, process))
        return found

    def user_window(self) -> int:
        """The window the user is working in right now, or 0 if they have not touched the computer for a while."""
        if self._x11:
            return self._screen.front() if self._screen.idle_ms() < 30_000 else 0
        for ref, _title, _pid in self._bus.frames():
            if ACTIVE in self._bus.states(ref):
                return self._numbers.get(ref, 0)
        return 0

    def low_memory(self) -> bool:
        """True when starting more work could make the whole computer stall."""
        found = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
        return bool(found) and int(found[1]) < 400 * 1024

    def _window(self, handle: int) -> Window:
        if self._x11:
            if handle not in self._screen.stack():
                raise DesktopError("That window is closed.")
            title, pid, box = self._screen.title(handle), self._screen.pid(handle), self._screen.box(handle)
        else:
            ref, box = self._known.get(handle, ("", "")), (0, 0, 0, 0)
            try:
                title, pid = self._bus.name(ref), self._bus.pid(ref[0])
            except (LookupError, TimeoutError, ValueError) as exc:
                raise DesktopError("That window is closed.") from exc
        process = _process_name(pid)
        if _is_own(title, pid, process):
            raise DesktopError("Agents are not allowed to use the PaneChorus window.")
        return Window(handle, title, process, box)

    def _frame(self, window: Window, older: frozenset[Ref] = frozenset()) -> Ref:
        """The accessible object of a window. X11 and AT-SPI do not know of each other, so compare what both say."""
        if not self._x11:
            return self._known[window.handle]
        if known := self._known.get(window.handle):  # without asking other applications, which may be busy
            try:
                if self._bus.role(known) in FRAMES and self._bus.pid(known[0]) == self._screen.pid(window.handle):
                    return known
            except (LookupError, TimeoutError):
                pass
        frames = self._bus.frames()
        taken = {ref for handle, ref in self._known.items() if handle != window.handle and handle in self._screen.stack()}
        pid = self._screen.pid(window.handle)
        fits = [(ref, title) for ref, title, owner in frames if owner == pid and ref not in taken]
        if (known := self._known.get(window.handle)) and any(ref == known for ref, _ in fits):
            return known
        fits = fits or [(ref, title) for ref, title, _ in frames if title == window.title and ref not in taken]  # in a sandbox, process ids differ
        if len(fits) > 1:
            fits = [f for f in fits if f[1] == window.title] or fits
        if len(fits) > 1:
            left, top, right, bottom = window.rect
            fits = [f for f in fits if all(abs(a - b) <= 60 for a, b in zip(self._bus.box(f[0]), (left, top, right, bottom)))]
        if len(fits) > 1:
            fits = [f for f in fits if f[0] not in older] or fits  # the one that just opened
        if not fits:
            raise DesktopError("That app does not say what is in its window, or it has several that look the same. Use another window.")
        if len(fits) > 1:
            raise DesktopError("Several windows of that app look the same, so it is not certain which one this is. Open your own.")
        self._known[window.handle] = fits[0][0]
        return fits[0][0]

    # -- reading ----------------------------------------------------------
    def snapshot(self, handle: int, owner: str) -> Snapshot:
        try:
            return self._look_at(handle, owner)
        finally:
            self._bus.forget()

    def _look_at(self, handle: int, owner: str) -> Snapshot:
        window, bus = self._window(handle), self._bus
        root = self._frame(window)
        minimized = self._x11 and self._screen.minimized(handle)
        places = self._places(root, window)
        web = self._x11 and self._in_browser(handle)
        page = self._see(handle, root) if web else None
        beyond: list[Ref] = []  # parts of the page that do not show right now
        content = {page}  # the page and questions of the browser, but not its many buttons
        view = bus.box(page) if page else None

        def shows(ref: Ref, states: set[int]) -> bool:
            if view and ref in content and ref != page:  # Chrome says it late after the page moved, but always knows the place
                try:
                    left, top, right, bottom = bus.box(ref)
                except LookupError:
                    return SHOWING in states
                if right - left > 1 and bottom - top > 1:
                    return left < view[2] - 1 and right > view[0] + 1 and top < view[3] - 1 and bottom > view[1] + 1
            return SHOWING in states

        found: list[tuple[Ref, int, set[int], Element]] = []
        menus: list[tuple[Ref, int, set[int], Element]] = []
        stack: list[tuple[Ref, str, str]] = [(root, "", "")]
        visited, truncated, deadline = 0, False, time.monotonic() + 4
        seen: set[Ref] = set()
        while stack:
            if page and time.monotonic() > deadline:
                truncated = True
                break
            if stack[-1][0] not in seen:
                batch = [item[0] for item in stack[:-BATCH - 1:-1] if item[0] not in seen]
                seen.update(batch)
                try:
                    bus.look_ahead(batch, *FIRST_QUESTIONS, *([WHERE] if page else []))
                    shown = [item[0] for item in stack[:-BATCH - 1:-1] if item[0] in batch and (item[2] or item[0] in content or minimized or item[0] == root or shows(item[0], bus.states(item[0])))]
                    bus.look_ahead(shown, *MORE_QUESTIONS)
                except (LookupError, TimeoutError):
                    pass  # asked one by one below
            ref, above, menu = stack.pop()
            visited += 1
            if visited > (MAX_PAGE if page else MAX_VISITED) or len(found) >= MAX_ELEMENTS * (3 if page else 1):
                truncated = True
                break
            try:
                role, states = bus.role(ref), bus.states(ref)
                if page and (ref in content or role in ASKS):
                    content.update(bus.children(ref))
                if not (menu or ref == root or (minimized and ref not in content) or shows(ref, states)):
                    if not (page and ref in content):
                        continue
                    beyond.append(ref)  # what is in it can still show
                    if len(content) < MAX_PAGE:
                        stack.extend((child, above, "") for child in reversed(bus.children(ref)))
                    continue
                name = " ".join(bus.name(ref).split()) if role in KINDS else ""
                if menu:  # inside a closed menu. Its entries work without opening it, which would take the user's keyboard
                    if role == MENU and menu.count(">") < 1:
                        stack.extend((child, "", f"{menu} > {name}") for child in reversed(bus.children(ref)))
                    elif role in KINDS and name and role != MENU and bus.click_number(ref) is not None:
                        menus.append((ref, role, states, Element(0, "MenuItem", f"{menu} > {name}"[:120], "", True, places(root))))
                    elif role not in KINDS:
                        stack.extend((child, "", menu) for child in reversed(bus.children(ref)))
                    continue
                if role == MENU and name:
                    stack.extend((child, "", name) for child in reversed(bus.children(ref)))
                    continue
                element = self._read(ref, role, states, name, above, web) if role in KINDS else None
                if element and page and element.type != "TabItem" and ref not in content:
                    element = None
                if element:
                    element.rect = places(ref)
                    if page and element.type == "Text":
                        element.name = " ".join(element.name.replace("\ufffc", " ").split())  # where a picture or a link is
                    found.append((ref, role, states, element))
                stack.extend((child, element.name if element else above, "") for child in reversed(bus.children(ref)))
            except (LookupError, TimeoutError, ValueError):  # the element vanished while we were reading it
                continue
        if page:
            found = on_lines(found, lambda item: item[3])
        truncated |= len(found) + len(menus) > MAX_ELEMENTS
        found = (found + menus)[:MAX_ELEMENTS]
        for number, item in enumerate(found, 1):
            item[3].index = number
        self._controls[owner] = (handle, {e.index: (ref, role, states) for ref, role, states, e in found})
        return Snapshot(window, [item[3] for item in found], truncated, *(self._more(page, beyond) if page else (False, False)))

    def _in_browser(self, handle: int) -> bool:
        return bool(CHROMIUM.search(_process_name(self._screen.pid(handle))))

    def _page(self, root: Ref, minimized: bool = False) -> Ref | None:
        """The web page that shows in a window of Chromium, or would show if the window were not minimized."""
        level, pages = [root], []
        for _ in range(14):
            below = []
            for ref in level:
                try:
                    if minimized or ref == root or SHOWING in self._bus.states(ref):
                        if self._bus.role(ref) == WEB:
                            pages.append((self._bus.box(ref), ref))
                        else:
                            below += self._bus.children(ref)
                except (LookupError, TimeoutError):
                    continue
            level = below[:200]
        # The list under the address bar is a small page too.
        return max(pages, key=lambda p: (p[0][2] - p[0][0]) * (p[0][3] - p[0][1]), default=(None, None))[1]

    def _see(self, handle: int, root: Ref) -> Ref | None:
        """The page of a browser window, also when other windows cover it."""
        minimized = self._screen.minimized(handle) and not self._lay_behind(handle)
        self._screen.tell_visible(handle)
        for wait in (0.1, 0.2, 0.3, 0.4, 0):
            page = self._page(root, minimized)
            try:
                if not page or self._bus.children(page):
                    return page
            except (LookupError, TimeoutError):
                pass
            time.sleep(wait)
        return page

    def _lay_behind(self, handle: int) -> bool:
        """Chromium does not draw new pages in a minimized window. So it comes back, but behind everything that the user has open."""
        others = [h for h in self._screen.stack() if h != handle]
        with self._user_keeps_focus(lambda front: front == handle, lambda _pid: False, linger=0.2, returning=handle):
            for attempt in range(240):  # a busy window manager can take seconds to hear it
                if attempt % 8 == 0:  # the window manager does not hear it while it still minimizes the window
                    self._screen.show_behind(handle, gently=attempt < 8)
                time.sleep(0.05)
                # Once it is at the bottom, the window manager is done with all of it, also with giving it the focus.
                if not self._screen.minimized(handle) and (not others or self._screen.stack()[-1:] == [handle]):
                    break
        return not self._screen.minimized(handle)

    def _more(self, page: Ref, beyond: list[Ref]) -> tuple[bool, bool]:
        """Whether the page goes on above and below of what shows."""
        above = below = False
        try:
            above = self._bus.box(self._bus.children(page)[0])[1] < self._bus.box(page)[1] - 3
        except (LookupError, TimeoutError, IndexError):
            pass
        for ref in (*beyond[:6], *beyond[-12:]):
            try:
                bottom = self._bus.box(page)[3]
                left, a, right, b = self._bus.box(ref)
            except (LookupError, TimeoutError):
                continue
            if b - a > 1 and right - left > 1:
                below = below or a >= bottom - 1
        return above, below

    def _whole_page(self, page: Ref) -> list[tuple[Ref, int, str, tuple[int, int, int, int]]]:
        """Everything on a web page, also what does not show: reference, role, text and place."""
        found, stack, deadline = [], [page], time.monotonic() + 4
        ask = (*FIRST_QUESTIONS[:1], MORE_QUESTIONS[0], MORE_QUESTIONS[2], WHERE)
        while stack and time.monotonic() < deadline:
            batch = [stack.pop() for _ in range(min(BATCH, len(stack)))]
            try:
                self._bus.look_ahead(batch, *ask)
            except (LookupError, TimeoutError):
                break
            for ref in batch:
                try:
                    box = self._bus.box(ref)
                    if ref != page and box[3] - box[1] > 1 and box[2] - box[0] > 1:
                        found.append((ref, self._bus.role(ref), " ".join(self._bus.name(ref).split()), box))
                    stack.extend(self._bus.children(ref))
                except (LookupError, TimeoutError):
                    continue
        self._bus.forget()
        return found

    def scroll(self, handle: int, where: str, words: str = "") -> str:
        """Move a web page inside its window. The user's mouse wheel and focus are not used."""
        window = self._window(handle)
        page = self._see(handle, self._frame(window)) if self._x11 and self._in_browser(handle) else None
        if not page:
            raise DesktopError("Only web pages can be scrolled.")
        parts = self._whole_page(page)
        _, top, _, bottom = self._bus.box(page)
        small = [p for p in parts if p[3][3] - p[3][1] < bottom - top]  # not what surrounds everything
        edge = 2  # to the top of the view
        if words:
            wanted = " ".join(words.lower().split())
            fits = [p for p in small if wanted in p[2].lower()]
            if not fits:
                raise DesktopError(f"{words!r} is not on this page.")
            goal = min((p for p in fits if p[3][1] >= bottom - 1), key=lambda p: (p[3][1], len(p[2])), default=min(fits, key=lambda p: (p[3][1], len(p[2]))))
        elif where in ("down", "bottom"):
            under = [p for p in small if p[3][3] > bottom + 1]
            if not under:
                return "This is already the end of the page."
            goal = min(under, key=lambda p: p[3][1]) if where == "down" else max(under, key=lambda p: p[3][3])
            edge = 2 if where == "down" else 3
        else:
            over = [p for p in small if p[3][1] < top - 1]
            if not over:
                return "This is already the start of the page."
            goal = max(over, key=lambda p: p[3][3]) if where == "up" else min(over, key=lambda p: p[3][1])
            edge = 3 if where == "up" else 2
        before = self._bus.box(goal[0])
        with self._user_keeps_focus(lambda front: front == handle, lambda _pid: False):
            self._bus.call(goal[0], A11Y + "Component", "ScrollTo", "u", (edge,))
            last = before
            for _ in range(20):
                time.sleep(0.05)
                now = self._bus.box(goal[0])
                if now == last != before:
                    break
                last = now
        return f"Went to {goal[2][:80]!r}." if words else f"Scrolled {'to the ' if where in ('top', 'bottom') else ''}{where}."

    def _face(self, handle: int) -> tuple | None:
        """What changes when a window goes to another page. None while that page is loading."""
        try:
            page = self._page(self._frame(self._window(handle)), self._screen.minimized(handle))
            if not page or BUSY in self._bus.states(page):
                return None
            return page, self._screen.title(handle), len(self._bus.children(page)), self._bus.name(page)
        except (DesktopError, LookupError, TimeoutError):
            return None

    def _loaded(self, handle: int, was: tuple | None = None, start: float = 0.0, patience: float = 8.0) -> None:
        """Wait until the page is there. A person would not click on a half empty page either.

        ``was`` is how the window looked before a step that may lead to another page, which gets ``start`` seconds to appear.
        """
        begun, calm, last = time.monotonic(), 0, None
        self._screen.tell_visible(handle)
        while (passed := time.monotonic() - begun) < patience and calm < 2:
            time.sleep(0.12)
            now = self._face(handle)
            calm, last = calm + 1 if now and now == last and (now != was or passed > start) else 0, now

    def _places(self, root: Ref, window: Window) -> Callable[[Ref], tuple[int, int, int, int]]:
        """How to get positions on the screen. GTK 4 only knows them within its window."""
        left, top, _right, _bottom = window.rect
        own = self._bus.box(root)
        exact = own[:2] != (0, 0)

        def place(ref: Ref) -> tuple[int, int, int, int]:
            if not self._x11:
                return (0, 0, 0, 0)
            if ref == root:
                return window.rect
            try:
                if exact:
                    return self._bus.box(ref)
                a, b, c, d = self._bus.box(ref, relative=True)
                return (left + a, top + b, left + c, top + d)
            except LookupError:
                return window.rect

        return place

    def _is_web_field(self, ref: Ref) -> bool:
        """A field of the page, and not the address bar, which would also run what is written there."""
        try:
            return "tag" in self._bus.call(ref, A11Y + "Accessible", "GetAttributes")[0]
        except (LookupError, TimeoutError):
            return False

    def _read(self, ref: Ref, role: int, states: set[int], name: str, above: str, web: bool = False) -> Element | None:
        kind, value, able = KINDS[role], "", self._bus.interfaces(ref)
        if kind in ("Edit", "Document"):
            writable = EDITABLE in states and (self._is_web_field(ref) if web and kind == "Edit" else "EditableText" in able)
            value = self._bus.text(ref) if "Text" in able and role != PASSWORD else ""
            if not writable:
                if kind == "Document" or not value.strip():
                    return None  # only its contents matter
                kind, name, value = "Text", value.strip(), ""
            name = name or "Text Editor" if kind == "Edit" else name
        elif kind == "CheckBox":
            value = "checked" if CHECKED in states else "not checked"
        elif kind == "Text":
            name = name or (self._bus.text(ref).strip() if "Text" in able else "")
            if name == above or (web and name in above):
                return None  # the label inside a button
        elif "Action" not in able or self._bus.click_number(ref) is None:
            if kind not in ("ListItem", "TabItem", "TreeItem"):
                return None
        if not name and kind not in ("Edit", "Document"):
            return None
        return Element(0, kind, name[:400 if web and kind == "Text" else 120], value[:MAX_TEXT], ENABLED in states or SENSITIVE in states)

    def _control(self, owner: str, index: int) -> tuple[int, Ref, int]:
        handle, controls = self._controls.get(owner, (0, {}))
        if index not in controls:
            raise DesktopError(f"There is no element {index} on the current screen.")
        self._window(handle)  # still open, still not PaneChorus
        ref, role, _states = controls[index]
        try:
            states = self._bus.states(ref)
        except (LookupError, TimeoutError) as exc:
            raise DesktopError(f"Element {index} is gone.") from exc
        if not states & {ENABLED, SENSITIVE}:
            raise DesktopError(f"Element {index} is disabled.")
        return handle, ref, role

    # -- opening ----------------------------------------------------------
    def open_app(self, name: str, folder: str = "", agents: frozenset[int] = frozenset()) -> Window:
        key = name.lower().strip()
        key = APP_ALIASES.get(key, key)
        if key not in APPS:
            raise DesktopError(f"'{name}' is not on the allowed app list: {', '.join(APPS)}.")
        command = next((c for c in APPS[key] if shutil.which(c[0])), None)
        if not command:
            raise DesktopError(f"No app for '{key}' is installed. These would work: {', '.join(c[0] for c in APPS[key])}.")
        command = list(command)
        if folder and key == "explorer":
            path = Path(os.path.expandvars(folder)).expanduser()
            if not path.is_dir():
                raise DesktopError(f"'{folder}' is not a folder.")
            command.append(str(path))
        return self._launch(command, agents)

    def open_url(self, url: str, agents: frozenset[int] = frozenset(), window: int = 0) -> Window:
        """``window`` is a browser window of this agent, which then goes there instead of opening one more."""
        if not is_web_address(url):
            raise DesktopError("Only plain http(s) addresses can be opened.")
        if window and self._go_to(window, url):
            return self._window(window)
        command = next((c for c in APPS["browser"] if shutil.which(c[0])), None)
        if not command:
            raise DesktopError("No browser is installed.")
        opened = self._launch([*command, url], agents)
        if self._x11 and self._in_browser(opened.handle):
            blank = self._face(opened.handle)
            self._loaded(opened.handle, blank if blank and not blank[3] else None, 5.0)
        return self._window(opened.handle)

    def _go_to(self, handle: int, url: str) -> bool:
        """Type an address into the address bar of this window."""
        if not self.types_quietly(handle):
            return False
        bar, level = None, [self._frame(self._window(handle))]
        while level and not bar:  # it is above the page, so not far down
            below = []
            for ref in level[:200]:
                try:
                    role, states = self._bus.role(ref), self._bus.states(ref)
                    if SHOWING not in states or role == WEB:
                        continue
                    if role in (79, 61, 52) and EDITABLE in states and not self._is_web_field(ref):
                        bar = ref
                        break
                    below += self._bus.children(ref)
                except (LookupError, TimeoutError):
                    continue
            level = below
        if not bar:
            return False
        with self._told_it_has_focus(handle):
            self._bus.call(bar, A11Y + "Component", "GrabFocus")
            time.sleep(0.1)
            self._screen.keys(["Control_L", "a"], handle)
            self._screen.type(url, handle)
            self._screen.keys(["Delete"], handle)  # what the browser added from its history
            if not self._holds(bar, url):
                return False
            self._screen.keys(["Return"], handle)
            self._loaded(handle)
        return True

    def types_quietly(self, handle: int) -> bool:
        """Whether this window takes keys that only it gets, while the user goes on typing elsewhere."""
        return bool(self._x11 and self._in_browser(handle))

    @contextmanager
    def _told_it_has_focus(self, handle: int) -> Iterator[None]:
        before = set(self._screen.stack())
        with self._user_keeps_focus(lambda front: front == handle or front not in before, lambda _pid: False, linger=0.1):
            self._screen.tell_focus(handle, True)
            time.sleep(0.05)
            try:
                yield
            finally:
                if self._screen.front() != handle:
                    self._screen.tell_focus(handle, False)

    def _launch(self, command: list[str], agents: frozenset[int]) -> Window:
        with self._launch_lock:  # so two agents never confuse each other's new window
            before = {w.handle for w in self.windows()}
            there = before | set(self._screen.stack() if self._x11 else ())  # also those that agents never see, such as PaneChorus
            older = frozenset(ref for ref, _, _ in self._bus.frames())
            names = {command[0], command[0].split("-")[0], RUNS_AS.get(command[0], command[0])}
            # The time 0 tells the window manager that the user did not ask for this window, so it does not get the focus.
            env = {**_clean_env(), "DESKTOP_STARTUP_ID": f"panechorus-{time.monotonic_ns()}_TIME0"}
            program: subprocess.Popen | None = None

            def is_agents_app(pid: int) -> bool:
                return any(n in _process_name(pid) for n in names) or bool(program and _comes_from(pid, program.pid))

            guard, late = self._user_keeps_focus(lambda handle: handle not in there, is_agents_app, 0.3, agents, by_app=True), False
            guard.__enter__()
            try:
                program = subprocess.Popen(command, env=env, cwd=str(Path.home()), start_new_session=True,
                                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                threading.Thread(target=program.wait, daemon=True).start()  # or it stays behind as a zombie
                deadline = time.monotonic() + PATIENCE[not any(any(n in w.process for n in names) for w in self.windows())]
                while time.monotonic() < deadline:
                    time.sleep(0.15)
                    fresh = [w for w in self.windows() if w.handle not in before]
                    ours = [w for w in fresh if any(n in w.process for n in names)] or (fresh if program.poll() is None and len(fresh) == 1 else [])
                    if ours and self._answers(ours[0], older):
                        return self._window(ours[0].handle)
                late = True
            finally:
                if late:
                    # It may still come, and then it must not take the keyboard either.
                    came = lambda: any(h not in there and is_agents_app(self._screen.made_by(h)) for h in (self._screen.stack() if self._x11 else ()))  # noqa: E731
                    threading.Thread(target=keep_guard, args=(guard, came), name="late window", daemon=True).start()
                else:
                    guard.__exit__(None, None, None)
            same = [w for w in self.windows() if any(n in w.process for n in names)]
            users = 0 if self.user_window() in agents else self.user_window()
            if same and all(w.handle == users for w in same):
                raise DesktopError("That app only has one window and the user is working in it.")
            if window := next((w for w in same if w.handle != users), None):
                return window
        raise DesktopError("The app did not open a window in time.")

    def _answers(self, window: Window, older: frozenset[Ref]) -> bool:
        """The window is there a moment before its contents are."""
        try:
            return bool(self._bus.children(self._frame(window, older)))
        except (DesktopError, LookupError, TimeoutError):
            return False

    @contextmanager
    def _user_keeps_focus(self, is_agents: Callable[[int], bool], is_agents_app: Callable[[int], bool], linger: float = 0.0,
                          agents: frozenset[int] = frozenset(), returning: int = 0, by_app: bool = False) -> Iterator[None]:
        """While an agent works, hand focus straight back whenever one of its windows takes it."""
        previous = self._screen.front() if self._x11 else 0
        me = object()

        def works_in(handle: int, screen: _Screen) -> bool:
            return is_agents(handle) and (not by_app or not (pid := screen.made_by(handle)) or is_agents_app(pid))

        users = whereabouts.begin(me, previous, works_in, self._screen) if previous else None
        if not users:
            yield  # the user is not in a window of their own
            return
        guard = _FocusGuard(users, is_agents, is_agents_app, agents, returning, by_app)
        try:
            yield
            time.sleep(linger)  # dialogs can open a moment later
        finally:
            guard.close()
            whereabouts.end(me)

    # -- acting -----------------------------------------------------------
    def click(self, owner: str, index: int, real_mouse: bool, override_px: int, borrow: bool = False) -> str:
        handle, ref, role = self._control(owner, index)
        if real_mouse and self._x11 and role in KINDS and SHOWING in self._bus.states(ref):
            self._real_click(handle, ref, override_px, restore=False)
            return "Clicked with the real mouse pointer."
        if (HAS_POPUP in self._bus.states(ref) or role == COMBO) and not (borrow or real_mouse):
            raise NeedsInput("Opening this menu takes the keyboard for a moment.")
        before = set(self._screen.stack()) if self._x11 else set()
        app = self._screen.pid(handle) if self._x11 else 0
        browser = self.types_quietly(handle)
        was = self._face(handle) if browser else None
        # A click in a browser opens windows of that browser. Others can start any app.
        with self._user_keeps_focus(lambda front: front == handle or front not in before, lambda pid: pid == app, linger=0.3, by_app=browser):
            if self._quiet_click(ref):
                if browser:
                    self._loaded(handle, was, 2.0 if role == LINK else 0.4)
                return "Clicked through the accessibility service (your mouse was not used)."
        if not self._x11:
            raise DesktopError("That element cannot be clicked. Try another one.")
        if not borrow:
            raise NeedsInput("This can only be clicked with your real mouse.")
        self._real_click(handle, ref, override_px, restore=True)
        return "Clicked with the real mouse pointer."

    def _quiet_click(self, ref: Ref) -> bool:
        try:
            if "Action" in self._bus.interfaces(ref) and (number := self._bus.click_number(ref)) is not None:
                if self._bus.call(ref, A11Y + "Action", "DoAction", "i", (number,))[0]:
                    return True
            parent = tuple(self._bus.call(ref, PROPERTIES, "Get", "ss", (A11Y + "Accessible", "Parent"))[0][1])
            if "Selection" not in self._bus.interfaces(parent):
                return False
            place = self._bus.call(ref, A11Y + "Accessible", "GetIndexInParent")[0]
            return bool(self._bus.call(parent, A11Y + "Selection", "SelectChild", "i", (place,))[0])
        except TimeoutError:
            return True  # it opened a dialog and answers only when that is closed
        except LookupError:
            return False

    def _real_click(self, handle: int, ref: Ref, override_px: int, restore: bool) -> None:
        window = self._window(handle)
        left, top, right, bottom = self._places(self._frame(window), window)(ref)
        if right <= left or bottom <= top or left < -10_000:
            raise DesktopError("That element is not visible.")
        screen, x, y = self._screen, (left + right) // 2, (top + bottom) // 2
        self._wait_until_user_idle()
        previous = screen.front()
        self._bring_to_front(handle)
        start = screen.pointer()
        # About a second, so the user can see where the pointer is going and take it back.
        for step in range(1, GLIDE_STEPS + 1):
            part = step / GLIDE_STEPS
            want = (round(start[0] + (x - start[0]) * part), round(start[1] + (y - start[1]) * part))
            screen.move(*want)
            time.sleep(0.02)
            now = screen.pointer()
            if abs(now[0] - want[0]) + abs(now[1] - want[1]) >= override_px:
                raise PointerOverride("You moved the mouse, so the agent stopped using it.")
        covered = screen.under_pointer() != handle
        if not covered:
            screen.press(1)
            time.sleep(0.2)
        if restore:
            screen.move(*start)
            if previous and previous != handle and screen.front() == handle:
                screen.activate(previous)
        if covered:
            raise DesktopError("Another window is covering that element.")

    def write_text(self, owner: str, index: int, text: str, borrow: bool = False, after: str | None = None) -> str:
        handle, ref, role = self._control(owner, index)
        if role == PASSWORD:
            raise DesktopError("Agents are not allowed to fill in password fields.")
        wanted = _normal(text)
        if after is not None and _normal(self._bus.call(ref, A11Y + "Text", "GetText", "ii", (0, -1))[0]) != _normal(after):
            raise DesktopError("Somebody else wrote there at the same moment. Look again before you write.")
        with self._user_keeps_focus(lambda front: front == handle, lambda _pid: False):
            try:
                self._bus.call(ref, A11Y + "EditableText", "SetTextContents", "s", (wanted,))
            except LookupError:
                pass
            if self._holds(ref, wanted) or (self.types_quietly(handle) and self._type_there(handle, ref, wanted)):
                return f"Wrote {len(text)} characters without using your keyboard, and read them back to check."
        if not self._x11:
            raise DesktopError("The text could not be written there. Try another element.")
        if not borrow:
            raise NeedsInput("This field only accepts text from your real keyboard.")
        self._wait_until_user_idle()
        previous = self._screen.front()
        self._bring_to_front(handle)
        self._bus.call(ref, A11Y + "Component", "GrabFocus")
        self._screen.keys(["Control_L", "a"])
        self._screen.type(wanted)
        time.sleep(0.2)
        if previous and previous != handle:
            self._screen.activate(previous)
        if self._holds(ref, wanted):
            return f"Wrote {len(text)} characters typed with the real keyboard, and read them back to check."
        raise DesktopError("The text could not be written there. Try another element.")

    def _type_there(self, handle: int, ref: Ref, wanted: str) -> bool:
        """Into a field of a web page, with keys that only this window gets."""
        for _ in range(3):  # a busy browser can hear late that it is not the active window, and drops the keys then
            with self._told_it_has_focus(handle):
                self._bus.call(ref, A11Y + "Component", "GrabFocus")
                deadline = time.monotonic() + 1
                time.sleep(0.1)
                while FOCUSED not in self._bus.states(ref) and time.monotonic() < deadline:
                    time.sleep(0.05)
                if FOCUSED not in self._bus.states(ref):
                    continue
                self._screen.keys(["Control_L", "a"], handle)
                self._screen.type(wanted, handle) if wanted else self._screen.keys(["Delete"], handle)
                if self._holds(ref, wanted):
                    return True
        return False

    def _holds(self, ref: Ref, wanted: str) -> bool:
        for _ in range(10):
            try:
                if _normal(self._bus.call(ref, A11Y + "Text", "GetText", "ii", (0, -1))[0]) == wanted.rstrip("\n"):
                    return True
            except (LookupError, TimeoutError):
                pass
            time.sleep(0.05)
        return False

    def press_keys(self, handle: int, keys: str, borrow: bool = False) -> str:
        self._window(handle)
        parts = [part.strip().lower() for part in keys.split("+") if part.strip()]
        if not parts:
            raise DesktopError("No keys were given.")
        for part in parts:
            if part not in KEYS and not (len(part) == 1 and part.isalnum()):
                raise DesktopError(f"Unknown key '{part}'. Use forms such as ctrl+s or enter.")
        if not self._x11:
            raise DesktopError("On Wayland, agents cannot press keys. Click or write instead.")
        names = [KEYS.get(part, part) for part in parts]
        if self.types_quietly(handle) and set(names[:-1]) <= MODIFIERS.keys():
            was = self._face(handle)
            with self._told_it_has_focus(handle):
                self._screen.keys(names, handle)
                self._loaded(handle, was, 2.5 if names[-1] == "Return" else 0.8 if "Alt_L" in names else 0.2)
            return f"Pressed {keys} in that window, without using your keyboard."
        if not borrow:
            raise NeedsInput("Pressing keys needs your real keyboard.")
        self._wait_until_user_idle()
        previous = self._screen.front()
        self._bring_to_front(handle)
        self._screen.keys(names)
        time.sleep(0.4)
        if previous and previous != handle and self._screen.front() == handle:
            self._screen.activate(previous)
        return f"Pressed {keys} in that window."

    def idle_ms(self) -> int:
        return self._screen.idle_ms() if self._x11 else 1_000_000

    def _wait_until_user_idle(self, idle_ms: int = 800, limit: float = 3.0) -> None:
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if self._screen.idle_ms() >= idle_ms:
                return
            time.sleep(0.1)
        raise DesktopError("You are using the mouse or keyboard, so the agent did not take it.")

    def _bring_to_front(self, handle: int) -> None:
        for _ in range(8):
            if self._screen.front() == handle:
                return
            self._screen.activate(handle)
            time.sleep(0.15)
        raise DesktopError("The desktop did not allow that window to come to the front.")

    # -- pictures ---------------------------------------------------------
    def screenshot(self, handle: int | None = None, max_width: int = 1280) -> bytes:
        if not self._x11:
            raise DesktopError("Wayland does not allow live pictures of the screen.")
        import mss
        from PIL import Image

        with mss.MSS() as grabber:
            area = grabber.monitors[1]
            if handle:
                box = self._window(handle).rect
                left, top = max(box[0], area["left"]), max(box[1], area["top"])
                right, bottom = min(box[2], area["left"] + area["width"]), min(box[3], area["top"] + area["height"])
                if right - left < 10 or bottom - top < 10 or self._screen.minimized(handle) or self._screen.elsewhere(handle):
                    raise DesktopError("That window is not visible.")
                area = {"left": left, "top": top, "width": right - left, "height": bottom - top}
            shot = grabber.grab(area)
        image = Image.frombytes("RGB", shot.size, shot.rgb)
        if image.width > max_width:
            image = image.resize((max_width, round(image.height * max_width / image.width)))
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=72)
        return buffer.getvalue()
