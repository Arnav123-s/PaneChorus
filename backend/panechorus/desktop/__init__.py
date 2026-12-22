"""Desktop access. The engine only knows this interface; ``windows.py``, ``linux.py`` and ``mac.py`` are the real ones."""

from __future__ import annotations

import re
import sys
import threading
import time
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


class DesktopError(RuntimeError):
    """An action that did not work, worded so that the model can try something else."""


class NeedsInput(DesktopError):
    """Only the user's real mouse or keyboard can do this. The user has to agree to lend it."""


class NotAnswering(DesktopError):
    """The window is there, but its app does not say what is in it right now."""


class PointerOverride(RuntimeError):
    """The user moved the mouse while an agent was using it."""


def is_web_address(url: str) -> bool:
    """It goes to the browser as one argument and never through a shell, so "&" and "%" are fine."""
    return bool(re.fullmatch(r"https?://[\w.~-]+(?::\d+)?(?:[/?#][^\s\"<>^|`\\{}]*)?", url, re.I | re.A)) and len(url) <= 2000


class Whereabouts:
    """Where the user is, as all agents know it together.

    A window of one agent can have the keyboard for a few milliseconds just when another agent begins.
    That is not where the user is, so nobody may take it for the user's window, or the user never gets the keyboard back.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._working: dict[object, Callable[..., bool]] = {}
        self.users: Any = None  # the window that the user was in last

    def begin(self, agent: object, front: Any, is_agents: Callable[..., bool], *more: Any) -> Any:
        """An agent starts to work. Says which window the user is in, or None if that is one which this agent works in."""
        with self._lock:
            users = self.users if any(works_in(front, *more) for works_in in self._working.values()) else front
            if not users or is_agents(users, *more):
                return None
            self._working[agent], self.users = is_agents, users
            return users

    def is_agents(self, window: Any, *more: Any) -> bool:
        """Whether any agent works in this window right now."""
        return any(works_in(window, *more) for works_in in list(self._working.values()))

    def end(self, agent: object) -> None:
        with self._lock:
            self._working.pop(agent, None)


whereabouts = Whereabouts()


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
    system: str  # "windows", "linux" or "mac"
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
    again: Callable[[], Desktop] | None = None  # another try, where it may only not have been ready yet
    longest = 60.0  # seconds between two tries at most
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


PATIENCE = 10.0  # seconds for the accessibility service of Linux to start; then the app opens, and Engine.find_desktop goes on


def _linux_desktop(patience: float) -> Desktop:
    """Right after signing in, or on a busy PC, the accessibility service takes a while to start."""
    deadline = time.monotonic() + patience
    while True:
        try:
            from .linux import LinuxDesktop

            return LinuxDesktop()
        except Exception as exc:  # no desktop, or one without the accessibility service
            if isinstance(exc, TimeoutError) and time.monotonic() < deadline:
                continue  # it is there, but does not answer yet
            why = "it did not answer in time" if isinstance(exc, TimeoutError) else str(exc) or type(exc).__name__
            missing = UnavailableDesktop(f"Desktop control needs a Linux desktop with the accessibility service at-spi2-core ({why}).")
            missing.again = lambda: _linux_desktop(0)
            return missing  # type: ignore[return-value]


def _mac_desktop(ask: bool) -> Desktop:
    """``ask``: macOS then tells the user where to allow it."""
    from .mac import MacDesktop, allowed

    if allowed(ask):
        return MacDesktop()
    missing = UnavailableDesktop(
        "Agents may not use this Mac yet. Open System Settings > Privacy & Security > Accessibility and turn on PaneChorus, "
        "or the terminal that you started it from. It works a moment after that."
    )
    missing.again, missing.longest = lambda: _mac_desktop(False), 2.0
    return missing  # type: ignore[return-value]


def get_desktop() -> Desktop:
    if sys.platform == "win32":
        from .windows import WindowsDesktop

        return WindowsDesktop()
    if sys.platform.startswith("linux"):
        return _linux_desktop(PATIENCE)
    if sys.platform == "darwin":
        from .mac_system import learn_keyboard

        learn_keyboard()  # only the main thread can, and it is the one that comes here first
        return _mac_desktop(True)
    return UnavailableDesktop("Desktop control needs Windows 10 or 11, Linux, or a Mac.")  # type: ignore[return-value]
