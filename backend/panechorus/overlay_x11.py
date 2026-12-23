"""The labelled cursors of ``overlay.py`` for Linux with X11.

Each cursor is a small window in the shape of its picture, see cursors.py. It has no
input area, so the mouse goes straight through, and the window manager does not
know it, so it can never take the focus.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Callable

from PIL import Image, ImageDraw

from . import card, companion, cursors


class X11Overlay(cursors.Pointers):
    def __init__(self) -> None:
        super().__init__()
        self._queue: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="overlay", daemon=True)
        self._thread.start()

    def ask(self, request: dict | None, answer: Callable[[str, str], None]) -> None:
        """Show this request, or none, in its "style": a card, pet or pointer. ``answer`` gets its id and "no", "yes" or "always", on the overlay thread."""
        self._queue.put(("ask", request, answer))

    def close(self) -> None:
        self._queue.put(("close",))
        self._thread.join(timeout=2)

    # Everything below runs on the overlay thread.
    def _run(self) -> None:
        from Xlib.ext import shape

        from .desktop.linux import _Screen

        self._shape, self._screen = shape, _Screen()
        self._cursors: dict[str, dict] = {}
        self._outlines: dict[str, object] = {}
        self._card, self._asked, self._answer, self._places, self._shown = None, None, None, {}, 0.0
        self._friend, self._follower, self._frame = None, None, -1
        self._open_menus: dict[str, object] = {}
        left, top, width, height = self._work_area()
        self.area = left, top, left + width, top + height, card.scale_for(self._screen.display.screen().height_in_pixels)
        looked = 0.0
        while True:
            try:
                # Without a cursor or a card there is nothing to do, so wait for work.
                command = self._queue.get(timeout=self._pause())
                if command[0] == "close":
                    self._screen.display.close()
                    return
                if command[0] == "hide":
                    self._leave(*command[1:])
                elif command[0] == "ask":
                    self._show_card(*command[1:])
                elif command[0] == "menu":
                    self._show_menu(*command[1:])
                else:
                    self._place(*command[1:])
            except queue.Empty:
                pass
            self._follow()
            look = time.monotonic() - looked > 0.15
            self._move(look)
            looked = time.monotonic() if look else looked
            self._clicks()

    def _pause(self) -> float | None:
        """Fast only while something moves."""
        now = time.monotonic()
        if self._friend or any(c["is"].moves(now) for c in self._cursors.values()):
            return 0.015
        return 0.05 if self._cursors or self._card else None

    def _work_area(self) -> tuple[int, int, int, int]:
        whole = self._screen.display.screen()
        return tuple((self._screen._get(self._screen.root, "_NET_WORKAREA") or (0, 0, whole.width_in_pixels, whole.height_in_pixels))[:4])

    def _show_menu(self, agent_id: str, image: Image.Image | None, x: int, y: int) -> None:
        window = self._open_menus.pop(agent_id, None)
        if image is None:
            if window:
                window.destroy()
        elif window:
            self._paint(window, image.convert("RGBA"))
            window.clear_area()
            self._open_menus[agent_id] = window
        else:
            self._open_menus[agent_id] = self._window(image.convert("RGBA"), x, y)
        self._screen.display.flush()

    def _show_card(self, request: dict | None, answer: Callable[[str, str], None]) -> None:
        if request == self._asked:
            return
        for window in (self._card, self._friend):
            if window:
                window.destroy()
        self._card, self._friend, self._asked, self._answer = None, None, request, answer
        if not request:
            return
        whole = self._screen.display.screen()
        left, top, width, height = self._work_area()
        if request.get("style") in ("pet", "pointer"):
            scale = card.scale_for(whole.height_in_pixels)
            image = self._picture(0, ("wave", 0, 0))
            self._follower = companion.Follower(image.size, (left, top, left + width, top + height), self._mouse(), scale)
            self._friend, self._frame = self._window(image, *self._follower.box[:2]), None
            return
        self._open_card(lambda size: (left + width - size[0] - 16, top + height - size[1] - 16))

    def _open_card(self, place: Callable[[tuple[int, int]], tuple[int, int]]) -> None:
        image, self._places = card.draw(self._asked, card.scale_for(self._screen.display.screen().height_in_pixels))
        self._card = self._window(image.convert("RGBA"), *place(image.size), clicks=True)
        self._shown = time.monotonic()

    def _mouse(self) -> tuple[int, int]:
        at = self._screen.root.query_pointer()
        return at.root_x, at.root_y

    def _picture(self, frame: int, pose: tuple[str, int, int]) -> Image.Image:
        scale = card.scale_for(self._screen.display.screen().height_in_pixels)
        return companion.draw(self._asked["style"], self._asked["agentName"], self._asked["color"], scale, frame, pose, self._asked.get("pet", "cat"))

    def _follow(self) -> None:
        """The pet or pointer goes after the mouse, and its card opens and closes."""
        if not self._friend:
            return
        now, before, mouse = time.monotonic(), self._follower.box, self._mouse()
        opened = self._follower.step(mouse, now)
        if opened and not self._card:
            self._open_card(self._follower.open)
        elif self._card and not opened:
            self._card.destroy()
            self._card = None
        if self._follower.box != before:
            self._friend.configure(x=self._follower.box[0], y=self._follower.box[1])
        if (frame := (int(now / companion.FRAME), self._follower.pose(mouse))) != self._frame:
            self._frame = frame
            self._paint(self._friend, self._picture(*frame))
            self._friend.clear_area()
            self._friend.configure(stack_mode=self._screen.X.Above)

    def _clicks(self) -> None:
        while self._screen.display.pending_events():
            event = self._screen.display.next_event()
            # Only the real mouse counts, not a click that another program made up.
            if event.type != self._screen.X.ButtonPress or event.send_event or event.detail != 1 or not self._card or event.window.id != self._card.id:
                continue
            chosen = card.answer_at(self._places, event.event_x, event.event_y)
            if chosen and time.monotonic() - self._shown >= card.READY_AFTER:
                self._answer(self._asked["id"], chosen)

    def _window(self, image: Image.Image, x: int, y: int, clicks: bool = False):
        """A window that is only there where the picture is not transparent."""
        screen, x11 = self._screen, self._screen.X
        window = screen.root.create_window(
            x, y, image.width, image.height, 0, screen.display.screen().root_depth,
            override_redirect=1, event_mask=x11.ButtonPressMask if clicks else 0, background_pixel=0,
        )
        self._paint(window, image)
        if not clicks:
            window.shape_rectangles(self._shape.SO.Set, self._shape.SK.Input, x11.Unsorted, 0, 0, [])
        window.map()
        return window

    def _paint(self, window, image: Image.Image) -> None:
        screen = self._screen
        picture = window.create_pixmap(image.width, image.height, screen.display.screen().root_depth)
        picture.put_pil_image(picture.create_gc(), 0, 0, image.convert("RGB"))
        mask = window.create_pixmap(image.width, image.height, 1)
        mask.put_pil_image(mask.create_gc(foreground=1, background=0), 0, 0, image.getchannel("A").point(lambda a: 255 if a > 127 else 0).convert("1"))
        window.shape_mask(self._shape.SO.Set, self._shape.SK.Bounding, 0, 0, mask)
        window.change_attributes(background_pixmap=picture)
        mask.free()
        picture.free()

    def _drop(self, agent_id: str) -> None:
        for window in ((self._cursors.pop(agent_id, None) or {}).get("window"), self._outlines.pop(agent_id, None)):
            if window:
                window.destroy()
        self._screen.display.flush()

    def _leave(self, agent_id: str, cheer: bool) -> None:
        cursor = self._cursors.get(agent_id)
        if not cheer or not cursor or not cursor["seen"]:
            return self._drop(agent_id)
        cursor["is"].leave(time.monotonic())

    def _move(self, look: bool) -> None:
        now = time.monotonic()
        for agent_id in [name for name, c in self._cursors.items() if c["is"].gone(now)]:
            self._drop(agent_id)
        for cursor in self._cursors.values():
            its, window = cursor["is"], cursor["window"]
            if look:
                cursor["seen"] = self._stays(cursor, now)
            place = its.place(now) if cursor["seen"] else (-9000, -9000)
            if place != cursor["shown"]:
                window.configure(x=place[0], y=place[1])
                cursor["shown"] = place
            if cursor["seen"] and (frame := its.frame(now)) != cursor["frame"]:
                cursor["frame"] = frame
                self._paint(window, its.picture(now))
                window.clear_area()
            if look:
                window.configure(stack_mode=self._screen.X.Above)
        if look and self._card:
            self._card.configure(stack_mode=self._screen.X.Above)
        self._screen.display.sync()

    def _stays(self, cursor: dict, now: float) -> bool:
        from .desktop import DesktopError

        window = cursor["behind"]
        try:
            box = self._screen.box(window) if window and not self._screen.minimized(window) else None
        except DesktopError:  # closed
            box = None
        return cursor["is"].stay_with(box, lambda point: self._can_be_seen(window, point), now)

    def _can_be_seen(self, window: int, point: tuple[int, int]) -> bool:
        from .desktop import DesktopError

        try:
            return not window or self._screen.at(*point) == window
        except DesktopError:
            return False

    def _place(self, agent_id: str, look: tuple[str, str, str, str], goal: tuple[int, int], doing: str, word: str, outline: tuple | None, window: int) -> None:
        now, cursor = time.monotonic(), self._cursors.get(agent_id)
        if cursor and cursor["is"].look != look:
            self._drop(agent_id)
            cursor = None
        if cursor is None:
            its = cursors.Cursor(*look, card.scale_for(self._screen.display.screen().height_in_pixels), goal, now)
            cursor = self._cursors[agent_id] = {"is": its, "window": self._window(its.picture(now), -9000, -9000), "shown": None, "frame": None}
        cursor["is"].go(goal, doing, word, now)
        cursor["behind"] = window
        cursor["seen"] = self._stays(cursor, now)
        old = self._outlines.pop(agent_id, None)
        if old:
            old.destroy()
        if outline:
            left, top, right, bottom = outline
            image = Image.new("RGBA", (right - left + 8, bottom - top + 8))
            ImageDraw.Draw(image).rectangle((0, 0, image.width - 1, image.height - 1), outline=look[1], width=4)
            self._outlines[agent_id] = self._window(image, left - 4, top - 4)


def try_out() -> None:  # python -m panechorus.overlay_x11
    overlay = X11Overlay()
    overlay.show("a", "Qwen", "#4f46e5", (500, 280, 1100, 690))
    overlay.show("b", "Llama", "#be123c", (75, 539, 137, 583), outline=True, style="hand", doing="click")
    time.sleep(3)
    overlay.close()


if __name__ == "__main__":
    try_out()
