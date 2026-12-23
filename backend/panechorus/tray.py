"""The small icon next to the clock, and messages of the system. Each system has its own way, but all of them can:

``state`` show in a few words what goes on, ``notify`` send a message, ``forget`` take it back, and ``close``. What the user chooses in the
menu goes to ``do`` as "open", "pause", "resume", "stop" or "quit", on a thread of the icon. On a Mac the overlay has the menu, see overlay_mac.py.
"""

from __future__ import annotations

import sys
from typing import Any, Callable

from PIL import Image, ImageDraw

from . import companion

NAME = "PaneChorus"
ATTENTION = "#f59e0b"


def menu(line: str, paused: bool) -> list[tuple[str, str]]:
    """What it says and what it does. Without the second one it cannot be chosen, and without both it is a line."""
    return [(line, ""), ("", ""), ("Open PaneChorus", "open"), ("Resume all agents", "resume") if paused else ("Pause all agents", "pause"),
            ("Stop all agents", "stop"), ("", ""), ("Quit PaneChorus", "quit")]


def _fit(picture: Image.Image, size: int) -> Image.Image:
    picture = picture.crop(picture.getbbox())
    square = Image.new("RGBA", (max(picture.size),) * 2)
    square.alpha_composite(picture, ((square.width - picture.width) // 2, (square.height - picture.height) // 2))
    return square.resize((size, size), Image.Resampling.BOX if size < square.width else Image.Resampling.NEAREST)


def picture(size: int, asks: bool = False, paused: bool = False) -> Image.Image:
    """The cat. With a dot when somebody waits for an answer, and pale while all agents are paused."""
    image = _fit(companion.icon(512, ""), size)
    if paused:
        image.putalpha(image.getchannel("A").point(lambda a: a // 2))
    if asks:
        big = Image.new("RGBA", (size * 4, size * 4))
        ImageDraw.Draw(big).ellipse((size * 2.1, size * 2.1, size * 3.95, size * 3.95), fill=ATTENTION, outline="white", width=max(size // 4, 2))
        image.alpha_composite(big.resize((size, size), Image.Resampling.LANCZOS))
    return image


def portrait(agent: dict, size: int) -> Image.Image:
    """The pet of the agent that has something to say."""
    return _fit(companion.portrait(agent["pet"], agent["cursorColor"]), size) if agent.get("pet") else picture(size)


class NullTray:
    there = False

    def state(self, *_args) -> None: ...
    def notify(self, *_args) -> None: ...
    def forget(self, *_args) -> None: ...
    def close(self) -> None: ...


def create_tray(overlay: Any, do: Callable[[str], None]) -> Any:
    try:
        if sys.platform == "win32":
            from .tray_windows import WindowsTray

            return WindowsTray(do)
        if sys.platform == "darwin":
            overlay.do = do
            return overlay
        from .tray_linux import LinuxTray

        return LinuxTray(do)
    except Exception as exc:  # such as no desktop at all. PaneChorus works without it
        print(f"Note: there is no icon next to the clock: {exc}", flush=True)
        return NullTray()


def show_window() -> bool:
    """Bring the open PaneChorus window to the front. Only for when the user asked for it."""
    try:
        if sys.platform == "win32":
            from .tray_windows import raise_window

            return raise_window()
        from .overlay import has_x11

        if has_x11():
            from .tray_linux import raise_window as raise_x11

            return raise_x11()
    except Exception:
        pass
    return False
