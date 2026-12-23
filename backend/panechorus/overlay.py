"""Labelled cursors drawn on top of the real desktop, one per working agent.

They are click-through windows that never take focus. They show where an agent
is acting; the user's own pointer is separate and stays theirs.
"""

from __future__ import annotations

import functools
import os
import queue
import sys
import threading
import time
from typing import Callable

from . import card, companion, cursors


@functools.cache
def _user32():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")  # an own copy, so these types do not affect other modules
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user32.MonitorFromPoint.argtypes, user32.MonitorFromPoint.restype = [wintypes.POINT, wintypes.DWORD], wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    return user32


def _work_area(x: int, y: int) -> tuple[int, int, int, int]:
    """The screen at this point, without the taskbar."""
    import ctypes
    from ctypes import wintypes

    info = (wintypes.DWORD * 10)(40)  # MONITORINFO: its size, the whole screen, the free part, flags
    _user32().GetMonitorInfoW(_user32().MonitorFromPoint(wintypes.POINT(x, y), 2), info)
    return tuple(ctypes.c_int32(value).value for value in info[5:9])


class NullOverlay:
    asks = False  # whether it shows questions on the screen

    def show(self, *_args, **_kwargs) -> float:
        return 0.0

    def hide(self, *_args, **_kwargs) -> None: ...
    def menu(self, *_args, **_kwargs) -> None: ...
    def close_menu(self, *_args, **_kwargs) -> None: ...
    def easel(self, *_args, **_kwargs) -> None: ...
    def ask(self, *_args, **_kwargs) -> None: ...
    def close(self) -> None: ...


def has_x11() -> bool:
    return sys.platform.startswith("linux") and bool(os.environ.get("DISPLAY")) and os.environ.get("XDG_SESSION_TYPE") != "wayland"


def create_overlay():
    if sys.platform == "win32":
        return Overlay()
    if has_x11():
        from .overlay_x11 import X11Overlay

        return X11Overlay()
    if sys.platform == "darwin":
        from .overlay_mac import MacOverlay

        return MacOverlay()
    return NullOverlay()


KEY = "#010203"  # drawn as transparent


def _solid(picture):
    """Windows shows one exact color as transparent, so there can be nothing half transparent."""
    from PIL import Image

    whole = Image.new("RGB", picture.size, KEY)
    whole.paste(picture.convert("RGB"), mask=picture.getchannel("A").point(lambda a: 255 if a > 127 else 0))
    return whole


def photo_class(tk, old: list[str]):
    """Pictures that only leave their name in ``old`` when nobody needs them any more, and the thread of the overlay deletes them.

    Python clears away such leftovers on whichever thread is running. The pictures of tkinter then wait for the overlay, a second each once
    it has closed, and if that thread was the one that gives the user the keyboard back, nobody did that in the meantime."""

    class Photo(tk.PhotoImage):
        def __del__(self) -> None:
            if name := getattr(self, "name", None):
                old.append(name)

    return Photo


class Overlay(cursors.Pointers):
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
        import tkinter as tk

        self._tk, self._old_photos = tk, []
        self._photo_class = photo_class(tk, self._old_photos)
        self._root = tk.Tk()
        self._root.withdraw()
        self._root.title("PaneChorus overlay")
        self._cursors: dict[str, dict] = {}
        self._outlines: dict[str, object] = {}
        self._card, self._asked, self._answer = None, None, None
        self._friend, self._follower, self._frame = None, None, -1
        self._looked = 0.0
        self._open_menus: dict[str, object] = {}
        self.area = (*_work_area(0, 0), card.scale_for(self._root.winfo_screenheight()))
        self._root.after(15, self._tick)
        self._root.mainloop()

    def _never_active(self, window, click_through: bool = True) -> None:
        import ctypes

        window.update_idletasks()
        user32 = ctypes.windll.user32
        user32.GetParent.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(user32.GetParent(ctypes.c_void_p(window.winfo_id())))
        # TOOLWINDOW | NOACTIVATE, and LAYERED | TRANSPARENT to let clicks through
        style = user32.GetWindowLongW(handle, -20) | 0x80 | 0x08000000 | (0x80000 | 0x20 if click_through else 0)
        user32.SetWindowLongW(handle, -20, style)

    def _window(self):
        window = self._tk.Toplevel(self._root)
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        window.attributes("-transparentcolor", KEY)
        window.configure(bg=KEY)
        return window

    def _show_menu(self, agent_id: str, image, x: int, y: int) -> None:
        window = self._open_menus.pop(agent_id, None)
        if image is None:
            if window:
                window.destroy()
            return
        if not window:
            window = self._window()
            window.label = self._tk.Label(window, bd=0, highlightthickness=0, takefocus=0)
            window.label.pack()
            window.geometry(f"+{x}+{y}")
            self._never_active(window)
        window.picture = self._photo(window, image)
        window.label.configure(image=window.picture)
        for cursor in self._cursors.values():
            cursor["window"].lift()
        self._open_menus[agent_id] = window

    def _show_card(self, request: dict | None, answer: Callable[[str, str], None]) -> None:
        if request == self._asked:
            return
        for window in (self._card, self._friend):
            if window:
                window.destroy()
        self._card, self._friend, self._asked, self._answer = None, None, request, answer
        if not request:
            return
        width, height = self._root.winfo_screenwidth(), self._root.winfo_screenheight()
        scale = card.scale_for(height)
        if request.get("style") in ("pet", "pointer"):
            left, top, wide, high = (_user32().GetSystemMetrics(number) for number in (76, 77, 78, 79))  # all screens together
            image = self._companion(0, ("wave", 0, 0))
            self._follower = companion.Follower(image.size, (left, top, left + wide, top + high), self._root.winfo_pointerxy(), scale, _work_area)
            window = self._friend = self._window()
            window.picture = self._photo(window, image)
            window.label = self._tk.Label(window, image=window.picture, bg=KEY, bd=0, highlightthickness=0, takefocus=0)
            window.label.pack()
            window.geometry("+%d+%d" % self._follower.box[:2])
            self._never_active(window)
            return
        self._open_card(lambda size: (width - size[0] - 16, height - size[1] - round(64 * scale)))

    def _photo(self, window, image):
        import base64
        import io

        png = io.BytesIO()
        image.save(png, "PNG")
        return self._photo_class(master=window, data=base64.b64encode(png.getvalue()))

    def _companion(self, frame: int, pose: tuple[str, int, int]):
        scale = card.scale_for(self._root.winfo_screenheight())
        return _solid(companion.draw(self._asked["style"], self._asked["agentName"], self._asked["color"], scale, frame, pose, self._asked.get("pet", "cat")))

    def _follow(self) -> None:
        """The pet or pointer goes after the mouse, and its card opens and closes."""
        if not self._friend:
            return
        now, before, mouse = time.monotonic(), self._follower.box, self._root.winfo_pointerxy()
        opened = self._follower.step(mouse, now)
        if opened and not self._card:
            self._open_card(self._follower.open)
        elif self._card and not opened:
            self._card.destroy()
            self._card = None
        if self._follower.box != before:
            self._friend.geometry("+%d+%d" % self._follower.box[:2])
        if (frame := (int(now / companion.FRAME), self._follower.pose(mouse))) != self._frame:
            self._frame = frame
            self._friend.picture = self._photo(self._friend, self._companion(*frame))
            self._friend.label.configure(image=self._friend.picture)

    def _open_card(self, place: Callable[[tuple[int, int]], tuple[int, int]]) -> None:
        request, answer = self._asked, self._answer
        image, places = card.draw(request, card.scale_for(self._root.winfo_screenheight()))
        window = self._card = self._tk.Toplevel(self._root)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        picture = self._photo(window, image)
        label = self._tk.Label(window, image=picture, bd=0, highlightthickness=0, takefocus=0)
        label.picture = picture  # Tk does not keep it alive itself
        label.pack()
        window.geometry("%dx%d+%d+%d" % (*image.size, *place(image.size)))
        self._never_active(window, click_through=False)
        window.deiconify()
        shown = time.monotonic()

        def clicked(event) -> None:
            chosen = card.answer_at(places, event.x, event.y)
            if chosen and time.monotonic() - shown >= card.READY_AFTER:
                answer(request["id"], chosen)

        label.bind("<Button-1>", clicked)

    def _make_cursor(self, its: cursors.Cursor) -> dict:
        window = self._window()
        window.label = self._tk.Label(window, bg=KEY, bd=0, highlightthickness=0, takefocus=0)
        window.label.pack()
        window.geometry("+-9000+-9000")
        self._never_active(window)
        return {"is": its, "window": window, "shown": None, "frame": None, "photos": {}, "behind": 0, "seen": True}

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
            its = cursor["is"]
            if look:
                cursor["seen"] = self._stays(cursor, now)
            place = its.place(now) if cursor["seen"] else (-9000, -9000)
            if place != cursor["shown"]:
                cursor["window"].geometry("+%d+%d" % place)
                cursor["shown"] = place
            if cursor["seen"] and (frame := its.frame(now)) != cursor["frame"]:
                cursor["frame"] = frame
                if frame not in cursor["photos"]:
                    cursor["photos"][frame] = self._photo(cursor["window"], _solid(its.picture(now)))
                cursor["window"].label.configure(image=cursor["photos"][frame])

    def _drop(self, agent_id: str) -> None:
        cursor = self._cursors.pop(agent_id, None)
        if cursor:
            cursor["window"].destroy()
        outline = self._outlines.pop(agent_id, None)
        if outline:
            outline.destroy()

    def _tick(self) -> None:
        try:
            while True:
                command = self._queue.get_nowait()
                if command[0] == "close":
                    self._root.quit()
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
        while self._old_photos:
            self._root.tk.call("image", "delete", self._old_photos.pop())
        self._follow()
        now = time.monotonic()
        look = now - self._looked > 0.15
        self._move(look)
        self._looked = now if look else self._looked
        # Fast only while something moves.
        self._root.after(15 if self._friend or any(c["is"].moves(now) for c in self._cursors.values()) else 40, self._tick)

    def _stays(self, cursor: dict, now: float) -> bool:
        import ctypes
        from ctypes import wintypes

        window, user32, box = cursor["behind"], _user32(), wintypes.RECT()
        there = window and not user32.IsIconic(wintypes.HWND(window)) and user32.GetWindowRect(wintypes.HWND(window), ctypes.byref(box))
        return cursor["is"].stay_with((box.left, box.top, box.right, box.bottom) if there else None, lambda point: self._can_be_seen(window, point), now)

    @staticmethod
    def _can_be_seen(window: int, point: tuple[int, int]) -> bool:
        if not window:
            return True
        from ctypes import wintypes

        user32 = _user32()
        if user32.IsIconic(wintypes.HWND(window)):
            return False
        there = user32.WindowFromPoint(wintypes.POINT(*(round(v) for v in point)))
        return bool(there) and int(user32.GetAncestor(there, 3) or 0) == window  # the window itself or one of its dialogs

    def _place(self, agent_id: str, look: tuple[str, str, str, str], goal: tuple[int, int], doing: str, word: str, outline: tuple | None, window: int) -> None:
        now, cursor = time.monotonic(), self._cursors.get(agent_id)
        if cursor and cursor["is"].look != look:
            self._drop(agent_id)
            cursor = None
        if cursor is None:
            cursor = self._cursors[agent_id] = self._make_cursor(cursors.Cursor(*look, card.scale_for(self._root.winfo_screenheight()), goal, now))
        cursor["is"].go(goal, doing, word, now)
        cursor["behind"] = window
        cursor["seen"] = self._stays(cursor, now)
        cursor["window"].lift()

        old = self._outlines.pop(agent_id, None)
        if old:
            old.destroy()
        if outline:
            left, top, right, bottom = outline
            frame = self._window()
            width, height = right - left + 8, bottom - top + 8
            canvas = self._tk.Canvas(frame, width=width, height=height, bg=KEY, highlightthickness=0)
            canvas.create_rectangle(2, 2, width - 3, height - 3, outline=look[1], width=4)
            canvas.pack()
            frame.geometry(f"{width}x{height}+{left - 4}+{top - 4}")
            self._never_active(frame)
            self._outlines[agent_id] = frame
