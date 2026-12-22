"""Desktop access. The engine only knows this interface; ``windows.py`` is the real one."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Protocol


class DesktopError(RuntimeError):
    """An action that did not work, worded so that the model can try something else."""


class NeedsInput(DesktopError):
    """Only the user's real mouse or keyboard can do this. The user has to agree to lend it."""


class PointerOverride(RuntimeError):
    """The user moved the mouse while an agent was using it."""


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


class Desktop(Protocol):
    available: bool

    def windows(self) -> list[Window]: ...
    def user_window(self) -> int: ...
    def low_memory(self) -> bool: ...
    def snapshot(self, handle: int, owner: str) -> Snapshot: ...
    def open_app(self, name: str, folder: str = "", agents: frozenset[int] = frozenset()) -> Window: ...
    def open_url(self, url: str, agents: frozenset[int] = frozenset()) -> Window: ...
    def click(self, owner: str, index: int, real_mouse: bool, override_px: int, borrow: bool = False) -> str: ...
    def write_text(self, owner: str, index: int, text: str, borrow: bool = False) -> str: ...
    def press_keys(self, handle: int, keys: str, borrow: bool = False) -> str: ...
    def run_powershell(self, command: str, owner: str) -> str: ...
    def screenshot(self, handle: int | None = None, max_width: int = 1280) -> bytes: ...
    def kill_commands(self, owner: str | None = None) -> None: ...


class UnavailableDesktop:
    """Used off Windows: chat and settings work, desktop control says plainly that it cannot."""

    available = False

    def __getattr__(self, name: str):
        def unavailable(*_args, **_kwargs):
            raise DesktopError("Desktop control needs Windows 10 or 11.")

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
    return UnavailableDesktop()  # type: ignore[return-value]
