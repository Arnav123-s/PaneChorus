"""While the keyboard of a Mac is at the wrong window for a moment, what the user types waits, and then goes on in the same order.

macOS gives the keyboard to an app that opens, and giving it back takes up to a quarter of a second. Nothing waits longer than ``MOST``,
and nothing is looked at or kept.

While this listens, every key and every move of the mouse goes by here first. So it is a program of its own that does nothing else: the
service has a low priority and much to do, and the mouse would stand still until it finds the time. It ends with the service, and macOS
just goes on without it.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
from typing import Any

MOST = 0.6
QUIET = 1.0  # macOS can lose a key that is on its way just when nobody listens any more, so that waits for a pause
LOST = 1.0  # a key that waited and did not come by here again after this long never will. A busy Mac needs some of it
OURS = 0x50414E45  # a mark on what has waited already


class Keys:
    """The side of the service. Every focus guard says who has the keyboard, under a number of its own."""

    def __init__(self) -> None:
        self._lock, self._program, self._ready = threading.Lock(), None, threading.Event()

    def start(self) -> None:
        with self._lock:
            if self._program and self._program.poll() is None:
                return
            command = [sys.executable, "--keys"] if getattr(sys, "frozen", False) else [sys.executable, "-m", "panechorus", "--keys"]
            folder = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            self._program = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=folder, text=True, bufsize=1)
            threading.Thread(target=self._listen, args=(self._program,), name="held keys", daemon=True).start()

    def _listen(self, program: subprocess.Popen) -> None:
        for _ in program.stdout:
            self._ready.set()
        program.wait()

    def guard(self, number: int, users: int, taken: bool, wait: bool = False) -> None:
        """``users``: the process of the user's window. ``taken``: an agent's window of the same app has the keyboard right now."""
        self.start()
        self._ready.clear()
        self._say(f"{number} {users} {int(taken)}")
        if wait:
            self._ready.wait(1)

    def done(self, number: int) -> None:
        self._say(f"{number}")

    def _say(self, line: str) -> None:
        try:
            with self._lock:
                self._program.stdin.write(line + "\n")
        except (OSError, ValueError, AttributeError):
            pass  # it is gone, so nothing waits any more, and the next guard starts it again


keys = Keys()


def serve() -> None:
    _Holder().run()


class _Holder:
    """The program that every key goes by."""

    def __init__(self) -> None:
        import Quartz

        from . import mac_system

        self._q, self._mac, self._tap = Quartz, mac_system, None
        self._guards: dict[str, tuple[int, bool]] = {}
        self._said: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        self._held: list[Any] = []
        self._since = self._off_until = self._sent = 0.0
        self._passing = 0  # how many keys that waited are on their way now
        self._on, self._last = False, 0.0  # whether keys come by here, and when the last one did

    def _listen(self) -> None:
        for line in sys.stdin:
            self._said.put(line)
        self._said.put(None)  # the service has ended

    def run(self) -> None:
        threading.Thread(target=self._listen, daemon=True).start()
        while True:
            busy = self._guards or self._held or self._on
            try:
                while True:
                    line = self._said.get(block=not busy)
                    if line is None:
                        return
                    with self._mac.pool():
                        self._hear(line.split())
                    busy = True
            except queue.Empty:
                pass
            with self._mac.pool():
                self._q.CFRunLoopRunInMode(self._q.kCFRunLoopDefaultMode, 0.003 if self._guards or self._held else 0.02, True)
                self._turn()
                self._rest()

    def _turn(self) -> None:
        if self._held and not self._overtakes() and (time.monotonic() > self._since + MOST or not self._wrong()):
            self._go_on()

    def _rest(self) -> None:
        """Stop listening when no agent needs it, and the user does not type just then."""
        if self._on and not (self._guards or self._held) and time.monotonic() > self._last + QUIET:
            self._q.CGEventTapEnable(self._tap, False)
            self._on = False

    def _hear(self, words: list[str]) -> None:
        if len(words) == 1:
            self._guards.pop(words[0], None)
            return
        number, users, taken = words
        self._guards[number] = int(users), taken == "1"
        if not self._on:
            self._tap = self._tap or self._new_tap()  # not before the user has allowed it
            if self._tap:
                self._q.CGEventTapEnable(self._tap, True)
                self._on, self._last = True, time.monotonic()
        print("ready", flush=True)

    def _new_tap(self) -> Any:
        q = self._q
        kinds = sum(q.CGEventMaskBit(kind) for kind in (q.kCGEventKeyDown, q.kCGEventKeyUp, q.kCGEventFlagsChanged))
        tap = q.CGEventTapCreate(q.kCGSessionEventTap, q.kCGHeadInsertEventTap, q.kCGEventTapOptionDefault, kinds, self._typed, None)
        if tap:
            q.CFRunLoopAddSource(q.CFRunLoopGetCurrent(), q.CFMachPortCreateRunLoopSource(None, tap, 0), q.kCFRunLoopDefaultMode)
        return tap

    def _wrong(self) -> bool:
        if not self._guards:
            return False
        front = self._mac.front_app()
        return any(taken or front != users for users, taken in self._guards.values())

    def _typed(self, _proxy: Any, kind: int, event: Any, _more: Any) -> Any:
        """Called for every key. None means that nobody gets it now."""
        q = self._q
        if kind in (q.kCGEventTapDisabledByTimeout, q.kCGEventTapDisabledByUserInput):
            if self._on:
                q.CGEventTapEnable(self._tap, True)
            return event
        self._last = time.monotonic()
        if q.CGEventGetIntegerValueField(event, q.kCGEventSourceUserData) == OURS:
            self._passing -= 1
            return event
        now = time.monotonic()
        if not self._held and not self._overtakes() and (now < self._off_until or not self._wrong()):
            return event
        if not self._held:
            self._since = now
        self._held.append(q.CGEventCreateCopy(event))
        return None

    def _overtakes(self) -> bool:
        """Whether a key that goes on now would arrive before those that have waited, which come by here once more."""
        return self._passing > 0 and time.monotonic() < self._sent + LOST

    def _go_on(self) -> None:
        now = time.monotonic()
        if now > self._since + MOST and self._wrong():
            self._off_until = now + 2  # it did not come back, so do not make the user wait again
        held, self._held = self._held, []
        self._passing, self._sent = len(held), now
        for event in held:
            self._q.CGEventSetIntegerValueField(event, self._q.kCGEventSourceUserData, OURS)
            self._q.CGEventPost(self._q.kCGSessionEventTap, event)
