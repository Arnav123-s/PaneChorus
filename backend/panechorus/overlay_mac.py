"""The labelled cursors of ``overlay.py`` for the Mac.

A Mac only lets the main thread of a program draw windows, and that thread is
busy with the service here. So the cursors have a small program of their own,
``--overlay``: ``MacOverlay`` tells it what to show, and it answers with what
was pressed on the approval card. It also waits for the keys that stop all
agents and has the menu at the top of the screen, as the service itself shows
nothing. Its windows let the mouse through and never become active, so the
user's keyboard stays where it is.

Everything is measured in points. Pictures are drawn with as many pixels as the
screen has for each point, so that they are sharp.
"""

from __future__ import annotations

import collections
import io
import os
import pickle
import queue
import struct
import subprocess
import sys
import threading
import time
from typing import Any, Callable

from PIL import Image, ImageDraw

from . import card, companion, cursors, tray

LEVEL = 26  # above the menu bar and the Dock. What takes clicks, the card with a question, is one higher
DOCK = 20  # what is on this level or above is not a window that somebody works in
FAR = (-9000, -9000)


def _send(pipe: Any, message: tuple) -> None:
    data = pickle.dumps(message)
    pipe.write(struct.pack("<I", len(data)) + data)
    pipe.flush()


def _receive(pipe: Any) -> tuple | None:
    size = pipe.read(4)
    return pickle.loads(pipe.read(struct.unpack("<I", size)[0])) if len(size) == 4 else None


class MacOverlay(cursors.Pointers):
    """The side of the service."""

    def __init__(self) -> None:
        super().__init__()
        self._queue: queue.Queue = queue.Queue()
        self._answer: Callable[[str, str], None] | None = None
        self.do: Callable[[str], None] = lambda _what: None  # what was chosen in the menu, see tray.py. Ctrl+Option+Esc is "stop" as well
        self.there = True
        command = [sys.executable, "--overlay"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "panechorus", "--overlay"]
        self._program = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for work in (self._tell, self._listen):
            threading.Thread(target=work, name="overlay", daemon=True).start()

    def ask(self, request: dict | None, answer: Callable[[str, str], None]) -> None:
        """Show this request, or none, in its "style": a card, pet or pointer. ``answer`` gets its id and "no", "yes" or "always", on a thread of the overlay."""
        self._answer = answer
        self._queue.put(("ask", request))

    def state(self, line: str, asks: bool, paused: bool) -> None:
        self._queue.put(("state", line, asks, paused))

    def notify(self, key: str, title: str, text: str, agent: dict) -> None:
        self._queue.put(("notify", key, title, text, tray.portrait(agent, 128)))

    def forget(self, key: str) -> None:
        self._queue.put(("forget", key))

    def close(self) -> None:
        self._queue.put(("close",))
        try:
            self._program.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self._program.kill()

    def _tell(self) -> None:
        while True:
            message = self._queue.get()
            try:
                _send(self._program.stdin, message)
            except (OSError, ValueError):
                return  # it is gone: the agents go on without cursors, and the app window still asks for permission

    def _listen(self) -> None:
        while message := _receive(self._program.stdout):
            if message[0] == "area":
                self.area, self.fine = message[1:]
            elif message[0] == "do":
                self.do(message[1])
            elif self._answer:
                self._answer(*message[1:])


def serve() -> None:
    """The program with the windows. It ends when the service does."""
    commands: queue.Queue = queue.Queue()
    source, answers = sys.stdin.buffer, os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # so that nothing else is ever mixed into the answers
    screen = _Screen(lambda *answer: _send(answers, answer))

    def listen() -> None:
        while message := _receive(source):
            commands.put(message)
            screen.wake()
        commands.put(("close",))
        screen.wake()

    threading.Thread(target=listen, daemon=True).start()
    screen.run(commands)
    os._exit(0)  # the thread that still reads would make Python end with an error


class _Screen:
    def __init__(self, tell: Callable[..., None]) -> None:
        import AppKit
        import objc
        import Quartz

        self._kit, self._quartz, self._pool, self._tell = AppKit, Quartz, objc.autorelease_pool, tell
        self._app = AppKit.NSApplication.sharedApplication()
        self._app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)  # no icon in the Dock, and never active
        self._app.finishLaunching()
        self._cursors: dict[str, dict] = {}
        self._outlines: dict[str, Any] = {}
        self._open_menus: dict[str, Any] = {}
        self._pictures: collections.OrderedDict = collections.OrderedDict()
        self._card, self._asked, self._places, self._shown = None, None, {}, 0.0
        self._friend, self._follower, self._frame = None, None, None
        self._measure()
        _on_stop_keys(lambda: tell("do", "stop"))
        self._messages: dict[str, Any] = {}
        self._menu = self._menu_at_the_top()
        self._show_state("No agent is working", False, False)

    def _menu_at_the_top(self) -> tuple:
        kit, target = self._kit, _menu_class().alloc().init()
        target.tell = self._tell
        item = kit.NSStatusBar.systemStatusBar().statusItemWithLength_(kit.NSVariableStatusItemLength)
        # Messages need an app of its own, so there are none when it runs from its source.
        self._center = kit.NSUserNotificationCenter.defaultUserNotificationCenter() if kit.NSBundle.mainBundle().bundleIdentifier() else None
        if self._center:
            self._center.setDelegate_(target)
        return item, target  # both are gone when nothing holds them

    def _show_state(self, line: str, asks: bool, paused: bool) -> None:
        kit, (item, target) = self._kit, self._menu
        item.button().setImage_(self._photo(tray.picture(36, asks, paused), 2))
        item.button().setToolTip_(f"{tray.NAME}: {line}")
        menu = kit.NSMenu.alloc().init()
        for title, does in tray.menu(line, paused):
            if not title:
                menu.addItem_(kit.NSMenuItem.separatorItem())
                continue
            entry = menu.addItemWithTitle_action_keyEquivalent_(title, "chosen:" if does else None, "")
            entry.setTarget_(target)
            entry.setRepresentedObject_(does)
        item.setMenu_(menu)

    def _notify(self, key: str, title: str, text: str, image: Image.Image) -> None:
        if not self._center:
            return
        self._forget(key)
        message = self._messages[key] = self._kit.NSUserNotification.alloc().init()
        message.setIdentifier_(key)
        message.setTitle_(title)
        message.setInformativeText_(text)
        message.setContentImage_(self._photo(image, 2))
        self._center.deliverNotification_(message)

    def _forget(self, key: str) -> None:
        if message := self._messages.pop(key, None):
            self._center.removeDeliveredNotification_(message)

    def _measure(self) -> None:
        first = self._kit.NSScreen.screens()[0]
        self._height, self._fine = first.frame().size.height, max(round(first.backingScaleFactor()), 1)
        # In halves, so that a square of a drawing is a whole number of points.
        self._scale = round(card.scale_for(self._height) * 2) / 2
        self._area = self._free_part(first)
        self._tell("area", (*self._area, self._scale), self._fine)

    def _free_part(self, screen: Any) -> tuple[int, int, int, int]:
        """Without the menu bar and the Dock. A Mac counts from the bottom, everything else here from the top."""
        part = screen.visibleFrame()
        left, top = round(part.origin.x), round(self._height - part.origin.y - part.size.height)
        return left, top, left + round(part.size.width), top + round(part.size.height)

    def _room(self, x: int, y: int) -> tuple[int, int, int, int]:
        there = (x, self._height - y)
        return next((self._free_part(s) for s in self._kit.NSScreen.screens() if self._kit.NSPointInRect(there, s.frame())), self._area)

    def _mouse(self) -> tuple[int, int]:
        at = self._kit.NSEvent.mouseLocation()
        return round(at.x), round(self._height - at.y)

    def wake(self) -> None:
        with self._pool():
            self._app.postEvent_atStart_(self._kit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                self._kit.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0), False)

    def run(self, commands: queue.Queue) -> None:
        looked = 0.0
        while True:
            with self._pool():
                until = self._kit.NSDate.distantFuture() if (pause := self._pause()) is None else self._kit.NSDate.dateWithTimeIntervalSinceNow_(pause)
                event = self._app.nextEventMatchingMask_untilDate_inMode_dequeue_(self._kit.NSEventMaskAny, until, self._kit.NSDefaultRunLoopMode, True)
                while event:
                    self._app.sendEvent_(event)
                    event = self._app.nextEventMatchingMask_untilDate_inMode_dequeue_(self._kit.NSEventMaskAny, self._kit.NSDate.distantPast(), self._kit.NSDefaultRunLoopMode, True)
                while not commands.empty():
                    command = commands.get()
                    if command[0] == "close":
                        return
                    {"hide": self._leave, "ask": self._show_card, "menu": self._show_menu, "show": self._place,
                     "state": self._show_state, "notify": self._notify, "forget": self._forget}[command[0]](*command[1:])
                self._follow()
                look = time.monotonic() - looked > 0.15
                self._move(look)
                looked = time.monotonic() if look else looked

    def _pause(self) -> float | None:
        """Fast only while something moves."""
        now = time.monotonic()
        if self._friend or any(c["is"].moves(now) for c in self._cursors.values()):
            return 0.015
        return 0.05 if self._cursors or self._card else None

    # -- windows ----------------------------------------------------------
    def _photo(self, image: Image.Image, fine: int) -> Any:
        png = io.BytesIO()
        image.save(png, "PNG", compress_level=1)
        data = png.getvalue()
        photo = self._kit.NSImage.alloc().initWithData_(self._kit.NSData.dataWithBytes_length_(data, len(data)))
        photo.setSize_((image.width / fine, image.height / fine))
        return photo

    def _window(self, image: Image.Image, x: int, y: int, fine: int = 1, press: Callable[[float, float], None] | None = None) -> Any:
        """A window that is only there where the picture is, and that the mouse goes through unless it has something to ``press``."""
        kit = self._kit
        wide, high = image.width / fine, image.height / fine
        window = kit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (wide, high)), kit.NSWindowStyleMaskBorderless | kit.NSWindowStyleMaskNonactivatingPanel, kit.NSBackingStoreBuffered, False)
        window.setReleasedWhenClosed_(False)
        window.setOpaque_(False)
        window.setBackgroundColor_(kit.NSColor.clearColor())
        window.setHasShadow_(False)
        window.setHidesOnDeactivate_(False)
        window.setLevel_(LEVEL if press is None else LEVEL + 1)
        window.setAnimationBehavior_(kit.NSWindowAnimationBehaviorNone)
        window.setIgnoresMouseEvents_(press is None)
        # On every Space and beside full screen apps, and not something that the user can switch to.
        window.setCollectionBehavior_(kit.NSWindowCollectionBehaviorCanJoinAllSpaces | kit.NSWindowCollectionBehaviorFullScreenAuxiliary
                                      | kit.NSWindowCollectionBehaviorStationary | kit.NSWindowCollectionBehaviorIgnoresCycle)
        view = _view_class().alloc().initWithFrame_(((0, 0), (wide, high)))
        view.press = press
        window.setContentView_(view)
        self._paint(window, self._photo(image, fine))
        self._put(window, x, y)
        window.orderFrontRegardless()
        return window

    def _paint(self, window: Any, photo: Any) -> None:
        window.contentView().photo = photo
        window.contentView().setNeedsDisplay_(True)

    def _put(self, window: Any, x: int, y: int) -> None:
        window.setFrameOrigin_((x, self._height - y - window.frame().size.height))

    # -- menus, drawings and the question ---------------------------------
    def _show_menu(self, agent_id: str, image: Image.Image | None, x: int, y: int, fine: int = 1) -> None:
        window = self._open_menus.pop(agent_id, None)
        if image is None:
            if window:
                window.close()
            return
        if window:
            self._paint(window, self._photo(image, fine))
        else:
            window = self._window(image, x, y, fine)
        self._open_menus[agent_id] = window
        for cursor in self._cursors.values():
            cursor["window"].orderFrontRegardless()

    def _show_card(self, request: dict | None) -> None:
        if request == self._asked:
            return
        for window in (self._card, self._friend):
            if window:
                window.close()
        self._card, self._friend, self._asked = None, None, request
        if not request:
            return
        left, top, right, bottom = self._area
        if request.get("style") in ("pet", "pointer"):
            screens = [s.frame() for s in self._kit.NSScreen.screens()]
            whole = (round(min(f.origin.x for f in screens)), round(min(self._height - f.origin.y - f.size.height for f in screens)),
                     round(max(f.origin.x + f.size.width for f in screens)), round(max(self._height - f.origin.y for f in screens)))
            image = self._companion(0, ("wave", 0, 0))
            self._follower = companion.Follower((image.width // self._fine, image.height // self._fine), whole, self._mouse(), self._scale, self._room)
            self._friend, self._frame = self._window(image, *self._follower.box[:2], self._fine), None
            return
        self._open_card(lambda size: (right - size[0] - 16, bottom - size[1] - 16))

    def _open_card(self, place: Callable[[tuple[int, int]], tuple[int, int]]) -> None:
        image, self._places = card.draw(self._asked, self._scale * self._fine)
        self._card = self._window(image.convert("RGBA"), *place((image.width // self._fine, image.height // self._fine)), self._fine, press=self._pressed)
        self._shown = time.monotonic()

    def _pressed(self, x: float, y: float) -> None:
        chosen = card.answer_at(self._places, round(x * self._fine), round(y * self._fine))
        if chosen and time.monotonic() - self._shown >= card.READY_AFTER:
            self._tell("answer", self._asked["id"], chosen)

    def _companion(self, frame: int, pose: tuple[str, int, int]) -> Image.Image:
        asked = self._asked
        return companion.draw(asked["style"], asked["agentName"], asked["color"], self._scale * self._fine, frame, pose, asked.get("pet", "cat"))

    def _follow(self) -> None:
        """The pet or pointer goes after the mouse, and its card opens and closes."""
        if not self._friend:
            return
        now, before, mouse = time.monotonic(), self._follower.box, self._mouse()
        opened = self._follower.step(mouse, now)
        if opened and not self._card:
            self._open_card(self._follower.open)
        elif self._card and not opened:
            self._card.close()
            self._card = None
        if self._follower.box != before:
            self._put(self._friend, *self._follower.box[:2])
        if (frame := (int(now / companion.FRAME), self._follower.pose(mouse))) != self._frame:
            self._frame = frame
            self._paint(self._friend, self._photo(self._companion(*frame), self._fine))

    # -- cursors ----------------------------------------------------------
    def _drop(self, agent_id: str) -> None:
        for window in ((self._cursors.pop(agent_id, None) or {}).get("window"), self._outlines.pop(agent_id, None)):
            if window:
                window.close()

    def _leave(self, agent_id: str, cheer: bool) -> None:
        cursor = self._cursors.get(agent_id)
        if not cheer or not cursor or not cursor["seen"]:
            return self._drop(agent_id)
        cursor["is"].leave(time.monotonic())

    def _picture(self, its: cursors.Cursor, frame: tuple) -> Any:
        key = (its.look, frame)
        if key not in self._pictures:
            self._pictures[key] = self._photo(cursors.draw(*its.look, self._scale * self._fine, *frame), self._fine)
            if len(self._pictures) > 300:
                self._pictures.popitem(last=False)
        return self._pictures[key]

    def _move(self, look: bool) -> None:
        now = time.monotonic()
        for agent_id in [name for name, c in self._cursors.items() if c["is"].gone(now)]:
            self._drop(agent_id)
        there = self._stack() if look and self._cursors else []
        for cursor in self._cursors.values():
            its = cursor["is"]
            if look:
                cursor["seen"] = self._stays(cursor, there, now)
            place = its.place(now) if cursor["seen"] else FAR
            if place != cursor["shown"]:
                self._put(cursor["window"], *place)
                cursor["shown"] = place
            if cursor["seen"] and (frame := its.frame(now)) != cursor["frame"]:
                cursor["frame"] = frame
                self._paint(cursor["window"], self._picture(its, frame))

    def _stack(self) -> list[tuple[int, float, float, float, float]]:
        """The windows of applications, the front one first: number and place."""
        q, found = self._quartz, []
        for window in q.CGWindowListCopyWindowInfo(q.kCGWindowListOptionOnScreenOnly | q.kCGWindowListExcludeDesktopElements, 0) or ():
            if 0 <= window["kCGWindowLayer"] < DOCK and window.get("kCGWindowAlpha", 1):
                box = window["kCGWindowBounds"]
                found.append((window["kCGWindowNumber"], box["X"], box["Y"], box["X"] + box["Width"], box["Y"] + box["Height"]))
        return found

    def _stays(self, cursor: dict, stack: list[tuple[int, float, float, float, float]], now: float) -> bool:
        window = cursor["behind"]
        return cursor["is"].stay_with(next((box for n, *box in stack if n == window), None), lambda point: self._can_be_seen(window, point, stack), now)

    @staticmethod
    def _can_be_seen(window: int, point: tuple[int, int], stack: list[tuple[int, float, float, float, float]]) -> bool:
        return not window or next((n for n, left, top, right, bottom in stack if left <= point[0] < right and top <= point[1] < bottom), 0) == window

    def _place(self, agent_id: str, look: tuple[str, str, str, str], goal: tuple[int, int], doing: str, word: str, outline: tuple | None, window: int) -> None:
        now, cursor = time.monotonic(), self._cursors.get(agent_id)
        if cursor and cursor["is"].look != look:
            self._drop(agent_id)
            cursor = None
        if cursor is None:
            its = cursors.Cursor(*look, self._scale, goal, now)
            first = cursors.draw(*look, self._scale * self._fine, *its.frame(now))
            cursor = self._cursors[agent_id] = {"is": its, "window": self._window(first, *FAR, self._fine), "shown": None, "frame": None}
        cursor["is"].go(goal, doing, word, now)
        cursor["behind"] = window
        cursor["seen"] = self._stays(cursor, self._stack(), now)
        old = self._outlines.pop(agent_id, None)
        if old:
            old.close()
        if outline:
            left, top, right, bottom = outline
            image = Image.new("RGBA", (right - left + 8, bottom - top + 8))
            ImageDraw.Draw(image).rectangle((0, 0, image.width - 1, image.height - 1), outline=look[1], width=4)
            self._outlines[agent_id] = self._window(image, left - 4, top - 4)
        cursor["window"].orderFrontRegardless()


def _on_stop_keys(stop: Callable[[], None]) -> None:
    """Ctrl+Option+Esc, whichever window is in front. macOS tells about these keys alone and never what else the user types."""
    import ctypes

    carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
    pointer = ctypes.c_void_p
    carbon.GetApplicationEventTarget.restype = pointer
    kind = ctypes.CFUNCTYPE(ctypes.c_int32, pointer, pointer, pointer)
    carbon.InstallEventHandler.argtypes = [pointer, kind, ctypes.c_ulong, pointer, pointer, pointer]
    carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint64, pointer, ctypes.c_uint32, pointer]
    pressed = kind(lambda *_: stop() or 0)
    _kept.append(pressed)  # else Python throws it away while macOS still calls it
    target, which = carbon.GetApplicationEventTarget(), (ctypes.c_uint32 * 2)(int.from_bytes(b"keyb", "big"), 5)
    carbon.InstallEventHandler(target, pressed, 1, which, None, None)
    if carbon.RegisterEventHotKey(53, 0x1000 | 0x0800, 1, target, 0, ctypes.byref(pointer())):
        print("Note: Ctrl+Option+Esc is taken by another app. Use the Stop all button.", file=sys.stderr, flush=True)


_kept: list[Any] = []
_made: Any = None  # a class of the Mac can only be made once
_made_menu: Any = None


def _menu_class() -> Any:
    global _made_menu
    if _made_menu is None:
        import AppKit

        class PaneChorusMenu(AppKit.NSObject):
            tell = None

            def chosen_(self, entry: Any) -> None:
                self.tell("do", str(entry.representedObject()))

            def userNotificationCenter_didActivateNotification_(self, center: Any, message: Any) -> None:
                center.removeDeliveredNotification_(message)
                self.tell("do", "open")

            def userNotificationCenter_shouldPresentNotification_(self, _center: Any, _message: Any) -> bool:
                return True

        _made_menu = PaneChorusMenu
    return _made_menu


def _view_class() -> Any:
    """Shows a picture, and says where it was pressed, also while another app is active."""
    global _made
    if _made is None:
        import AppKit
        import Quartz

        class PaneChorusPicture(AppKit.NSView):
            photo = press = None

            def isFlipped(self) -> bool:
                return True

            def acceptsFirstMouse_(self, _event: Any) -> bool:
                return True

            def drawRect_(self, _part: Any) -> None:
                AppKit.NSColor.clearColor().set()
                AppKit.NSRectFill(self.bounds())
                if self.photo:
                    self.photo.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(self.bounds(), AppKit.NSZeroRect, AppKit.NSCompositingOperationSourceOver, 1.0, True, None)

            def mouseDown_(self, event: Any) -> None:
                # Only the user counts, and not a click that the service made up.
                source = Quartz.CGEventGetIntegerValueField(event.CGEvent(), Quartz.kCGEventSourceUnixProcessID) if event.CGEvent() else 0
                if self.press and source != os.getppid():
                    at = self.convertPoint_fromView_(event.locationInWindow(), None)
                    self.press(at.x, at.y)

        _made = PaneChorusPicture
    return _made
