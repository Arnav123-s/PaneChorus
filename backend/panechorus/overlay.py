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

from . import card


@functools.cache
def _user32():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")  # an own copy, so these types do not affect other modules
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    return user32


class NullOverlay:
    def show(self, *_args, **_kwargs) -> None: ...
    def hide(self, *_args, **_kwargs) -> None: ...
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
    return NullOverlay()


KEY = "#010203"  # drawn as transparent


class Overlay:
    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="overlay", daemon=True)
        self._thread.start()

    def show(self, agent_id: str, label: str, color: str, rect: tuple[int, int, int, int], outline: bool = False, window: int = 0) -> None:
        """``window``: only draw while that window can be seen there, so agents behind the user's windows stay out of the way."""
        self._queue.put(("show", agent_id, label, color, rect, outline, window))

    def hide(self, agent_id: str) -> None:
        self._queue.put(("hide", agent_id))

    def ask(self, request: dict | None, answer: Callable[[str, str], None]) -> None:
        """Show this request as a small card, or none. ``answer`` gets its id and "no", "yes" or "always", on the overlay thread."""
        self._queue.put(("ask", request, answer))

    def close(self) -> None:
        self._queue.put(("close",))
        self._thread.join(timeout=2)

    # Everything below runs on the overlay thread.
    def _run(self) -> None:
        import tkinter as tk

        self._tk = tk
        self._root = tk.Tk()
        self._root.withdraw()
        self._root.title("PaneChorus overlay")
        self._cursors: dict[str, dict] = {}
        self._outlines: dict[str, object] = {}
        self._card, self._asked = None, None
        self._ticks = 0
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

    def _show_card(self, request: dict | None, answer: Callable[[str, str], None]) -> None:
        if request == self._asked:
            return
        if self._card:
            self._card.destroy()
        self._card, self._asked = None, request
        if not request:
            return
        import base64
        import io

        screen = self._root.winfo_screenwidth(), self._root.winfo_screenheight()
        scale = card.scale_for(screen[1])
        image, places = card.draw(request, scale)
        png = io.BytesIO()
        image.save(png, "PNG")
        window = self._card = self._tk.Toplevel(self._root)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        picture = self._tk.PhotoImage(master=window, data=base64.b64encode(png.getvalue()))
        label = self._tk.Label(window, image=picture, bd=0, highlightthickness=0, takefocus=0)
        label.picture = picture  # Tk does not keep it alive itself
        label.pack()
        window.geometry(f"{image.width}x{image.height}+{screen[0] - image.width - 16}+{screen[1] - image.height - round(64 * scale)}")
        self._never_active(window, click_through=False)
        window.deiconify()
        shown = time.monotonic()

        def clicked(event) -> None:
            chosen = card.answer_at(places, event.x, event.y)
            if chosen and time.monotonic() - shown >= card.READY_AFTER:
                answer(request["id"], chosen)

        label.bind("<Button-1>", clicked)

    def _make_cursor(self, label: str, color: str) -> dict:
        window = self._window()
        canvas = self._tk.Canvas(window, bg=KEY, highlightthickness=0, bd=0)
        text = canvas.create_text(33, 33, text=label, anchor="nw", fill="white", font=("Segoe UI", 10, "bold"))
        left, top, right, bottom = canvas.bbox(text)
        pill = canvas.create_rectangle(left - 8, top - 4, right + 8, bottom + 4, fill=color, outline="white", width=2)
        canvas.tag_lower(pill)
        canvas.create_polygon(2, 2, 2, 28, 9, 22, 14, 32, 19, 30, 14, 20, 23, 20, fill=color, outline="white", width=2)
        canvas.configure(width=right + 12, height=bottom + 8)
        canvas.pack()
        self._never_active(window)
        return {"window": window, "label": label, "color": color, "x": None, "y": None, "to": (0, 0), "behind": 0, "seen": True}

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
                    self._drop(command[1])
                elif command[0] == "ask":
                    self._show_card(*command[1:])
                else:
                    self._place(*command[1:])
        except queue.Empty:
            pass
        for cursor in self._cursors.values():
            goal_x, goal_y = cursor["to"]
            if cursor["x"] is None:
                cursor["x"], cursor["y"] = goal_x, goal_y
            else:
                cursor["x"] += (goal_x - cursor["x"]) * 0.18
                cursor["y"] += (goal_y - cursor["y"]) * 0.18
            if self._ticks % 10 == 0:
                cursor["seen"] = self._can_be_seen(cursor["behind"], cursor["to"])
            x, y = (round(cursor["x"]), round(cursor["y"])) if cursor["seen"] else (-9000, -9000)
            cursor["window"].geometry(f"+{x}+{y}")
        self._ticks += 1
        self._root.after(15, self._tick)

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

    def _place(self, agent_id: str, label: str, color: str, rect: tuple[int, int, int, int], outline: bool, window: int) -> None:
        cursor = self._cursors.get(agent_id)
        if cursor and (cursor["label"], cursor["color"]) != (label, color):
            self._drop(agent_id)
            cursor = None
        if cursor is None:
            cursor = self._cursors[agent_id] = self._make_cursor(label, color)
        left, top, right, bottom = rect
        # Large areas such as a document: point near the top left, where text starts.
        cursor["to"] = (min((left + right) // 2, left + 160), min((top + bottom) // 2, top + 70))
        cursor["behind"] = window
        cursor["seen"] = self._can_be_seen(window, cursor["to"])
        cursor["window"].lift()

        old = self._outlines.pop(agent_id, None)
        if old:
            old.destroy()
        if outline and right > left and bottom > top:
            frame = self._window()
            width, height = right - left + 8, bottom - top + 8
            canvas = self._tk.Canvas(frame, width=width, height=height, bg=KEY, highlightthickness=0)
            canvas.create_rectangle(2, 2, width - 3, height - 3, outline=color, width=4)
            canvas.pack()
            frame.geometry(f"{width}x{height}+{left - 4}+{top - 4}")
            self._never_active(frame)
            self._outlines[agent_id] = frame
