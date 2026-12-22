"""Desktop access. The engine only knows this interface; ``windows.py`` is the real one."""

from __future__ import annotations

import re
import sys
import time
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


class DesktopError(RuntimeError):
    """An action that did not work, worded so that the model can try something else."""


class NeedsInput(DesktopError):
    """Only the user's real mouse or keyboard can do this. The user has to agree to lend it."""


class PointerOverride(RuntimeError):
    """The user moved the mouse while an agent was using it."""


def is_web_address(url: str) -> bool:
    """It goes to the browser as one argument and never through a shell, so "&" and "%" are fine."""
    return bool(re.fullmatch(r"https?://[\w.~-]+(?::\d+)?(?:[/?#][^\s\"<>^|`\\{}]*)?", url, re.I | re.A)) and len(url) <= 2000


def keep_guard(guard: AbstractContextManager[None], came: Callable[[], bool], seconds: float = 60.0) -> None:
    """An app was too slow, so its agent has gone on. The user keeps the keyboard all the same when its window comes up."""
    try:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not came():
            time.sleep(0.2)
        time.sleep(2)
    finally:
        guard.__exit__(None, None, None)


@dataclass
class Window:
    handle: int
    title: str
    process: str
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass
class Element:
    index: int
    type: str
    name: str
    value: str = ""
    enabled: bool = True
    rect: tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass
class Snapshot:
    window: Window
    elements: list[Element] = field(default_factory=list)
    truncated: bool = False
    above: bool = False  # a page goes on there, see Desktop.scroll
    below: bool = False


class Desktop(Protocol):
    available: bool
    system: str  # "windows" or "linux"
    note: str  # what does not work on this computer, in words for the user
    aliases: dict[str, str]  # other names of the apps that open_app knows
    rooms: Any  # desktops of their own for agents, see rooms.py, or None where the system has none

    def windows(self) -> list[Window]: ...
    def user_window(self) -> int: ...
    def low_memory(self) -> bool: ...
    def idle_ms(self) -> int: ...  # since the user last touched the mouse or keyboard
    def snapshot(self, handle: int, owner: str) -> Snapshot: ...
    def open_app(self, name: str, folder: str = "", agents: frozenset[int] = frozenset()) -> Window: ...
    def open_url(self, url: str, agents: frozenset[int] = frozenset(), window: int = 0) -> Window: ...
    def scroll(self, handle: int, where: str, words: str = "") -> str: ...
    def types_quietly(self, handle: int) -> bool: ...  # it takes keys without the user's keyboard
    def click(self, owner: str, index: int, real_mouse: bool, override_px: int, borrow: bool = False) -> str: ...
    def write_text(self, owner: str, index: int, text: str, borrow: bool = False) -> str: ...
    def press_keys(self, handle: int, keys: str, borrow: bool = False) -> str: ...
    def run_command(self, command: str, owner: str) -> str: ...
    def screenshot(self, handle: int | None = None, max_width: int = 1280) -> bytes: ...
    def kill_commands(self, owner: str | None = None) -> None: ...


class UnavailableDesktop:
    """Used where agents cannot act: chat and settings work, desktop control says plainly that it cannot."""

    available = False
    rooms = None
    aliases: dict[str, str] = {}
    system = {"win32": "windows", "darwin": "mac"}.get(sys.platform, "linux")

    def __init__(self, note: str) -> None:
        self.note = note

    def __getattr__(self, name: str):
        def unavailable(*_args, **_kwargs):
            raise DesktopError(self.note)

        return unavailable

    def windows(self) -> list[Window]:
        return []

    def user_window(self) -> int:
        return 0

    def low_memory(self) -> bool:
        return False

    def kill_commands(self, owner: str | None = None) -> None:
        return None


def get_desktop() -> Desktop:
    if sys.platform == "win32":
        from .windows import WindowsDesktop

        return WindowsDesktop()
    if sys.platform.startswith("linux"):
        try:
            from .linux import LinuxDesktop

            return LinuxDesktop()
        except Exception as exc:  # no desktop, or one without the accessibility service
            return UnavailableDesktop(f"Desktop control needs a Linux desktop with the accessibility service at-spi2-core ({exc or type(exc).__name__}).")  # type: ignore[return-value]
    return UnavailableDesktop("Desktop control needs Windows 10 or 11, or Linux.")  # type: ignore[return-value]
