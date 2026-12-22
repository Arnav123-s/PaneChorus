"""Desktops of their own for agents, where Windows has virtual desktops and Linux has workspaces.

``Rooms`` remembers which one belongs to whom. How to make one and move windows there is different on every system, see ``Switcher``.
"""

from __future__ import annotations

import threading
from typing import Any, Protocol

from . import DesktopError

SHARED = "team"  # the one that agents share, next to those of single agents, which go by the agent's id


class Switcher(Protocol):
    def here(self) -> Any: ...  # which desktop is the user looking at?
    def exists(self, desktop: Any) -> bool: ...
    def add(self, name: str) -> Any: ...
    def remove(self, desktop: Any) -> None: ...
    def go(self, desktop: Any) -> None: ...
    def of(self, handle: int) -> Any: ...  # None if it is on all of them, or closed
    def move(self, handle: int, desktop: Any) -> None: ...
    def everywhere(self, on: bool) -> None: ...  # shows the PaneChorus window on every desktop, so the way back is always there
    def used(self, desktop: Any) -> bool: ...  # is any window there?


class Rooms:
    def __init__(self, switcher: Switcher) -> None:
        self._switcher = switcher
        self._lock = threading.RLock()
        self._made: dict[str, Any] = {}
        self._inside: dict[int, str] = {}  # window to room
        self.names: dict[str, str] = {}
        self.visiting = ""

    def put(self, handle: int, key: str, name: str) -> None:
        """Move an agent's window to its desktop, which is made when it is first needed. The user stays where they are."""
        with self._lock:
            if key not in self._made or not self._switcher.exists(self._made[key]):
                self._made[key] = self._switcher.add(name)
                self._switcher.everywhere(True)
            self._switcher.move(handle, self._made[key])
            self._inside[handle] = key
            self.names[key] = name

    def has(self, handle: int) -> str:
        """The room that this window is in, unless the user moved it."""
        key = self._inside.get(handle, "")
        with self._lock:
            return key if key in self._made and self._switcher.of(handle) == self._made[key] else ""

    def bring(self, handle: int) -> None:
        """To the desktop that the user is looking at."""
        with self._lock:
            self._switcher.move(handle, self._switcher.here())

    def visit(self, key: str) -> None:
        """Take the user there, or back to their own desktop."""
        with self._lock:
            here = self._switcher.here()
            if here not in self._made.values():
                self._home = here
            if key and (key not in self._made or not self._switcher.exists(self._made[key])):
                raise DesktopError("That desktop is no longer there.")
            self._switcher.go(self._made[key] if key else self._home)
            self.visiting = key
            if not key:
                self.tidy()

    def tidy(self) -> None:
        """Remove desktops that are empty by now. One with a window on it stays: it may hold somebody's work."""
        with self._lock:
            here = self._switcher.here()
            for key, desktop in reversed(list(self._made.items())):
                if desktop != here and (not self._switcher.exists(desktop) or not self._switcher.used(desktop)):
                    if self._switcher.exists(desktop):
                        self._switcher.remove(desktop)
                    del self._made[key]
                    self.names.pop(key, None)
            if not self._made:
                self._switcher.everywhere(False)

    def keys(self) -> list[str]:
        return list(self._made)
