"""While the keyboard of a Mac is at the wrong window for a moment, what the user types waits, and then goes on in the same order.

macOS gives the keyboard to an app that opens, and giving it back takes up to a quarter of a second, or more than a whole one on a computer
that has far too much to do. Nothing waits longer than ``MOST``, and nothing is looked at or kept.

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
from collections import deque
from typing import Any

MOST = 2.5  # letters that come late are better than letters in the window of an agent
QUIET = 1.0  # macOS can lose a key that is on its way just when nobody listens any more, so that waits for a pause
LOST = 2.0  # a key that waited and did not come by here again after this long never will. A busy Mac needs some of it
TRIES = 125  # at least 15 ms apart, so they take most of that time
BETWEEN = 0.3  # and a key that macOS did not hand to an app after this long was for macOS itself, like a shortcut
OURS = 0x50414E45  # a mark on what has waited already
AGENTS = OURS + 1  # and on the keys that an agent gives to one app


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

    def guard(self, number: int, users: int, taken: bool, agents: int, wait: bool = False) -> None:
        """``users``: the process of the user's window. ``agents``: that of the agent's, if it is known. ``taken``: an agent's window of the same app has the keyboard right now."""
        self.start()
        self._ready.clear()
        self._say(f"{number} {users} {int(taken)} {agents}")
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

        self._q, self._mac = Quartz, mac_system
        self._taps: list[Any] = []
        self._guards: dict[str, tuple[int, bool, int]] = {}
        self._said: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        self._held: list[Any] = []
        self._astray: list[Any] = []  # went by here in time, but would have reached the wrong app. All of them are older than those held
        self._between: deque[float] = deque()  # when the keys went by here that no app has got yet
        self._since = self._off_until = self._sent = 0.0
        self._tries, self._caught = 0, 0.0  # how often in a row the oldest key would have gone elsewhere, and when that was the last time
        self._passing = 0  # how many keys that waited are on their way now
        self._on, self._last = False, 0.0  # whether keys come by here, and when the last one did

    def _listen(self) -> None:
        for line in sys.stdin:
            self._said.put(line)
        self._said.put(None)  # the service has ended

    def run(self) -> None:
        threading.Thread(target=self._listen, daemon=True).start()
        while True:
            busy = self._guards or self._waiting() or self._on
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
                self._q.CFRunLoopRunInMode(self._q.kCFRunLoopDefaultMode, 0.003 if self._guards or self._waiting() else 0.02, True)
                self._turn()
                self._rest()

    def _waiting(self) -> bool:
        return bool(self._held or self._astray)

    def _turn(self) -> None:
        now = time.monotonic()
        while self._between and now > self._between[0] + BETWEEN:
            self._between.popleft()
        if not self._waiting():
            return
        if self._astray and now < self._caught + MOST / TRIES * 0.75:
            return  # macOS needs a moment
        if not (wrong := self._wrong()):
            self._since = now  # what counts is how long the keyboard is away, and not that of the queue
        if not self._between and not self._overtakes() and (now > self._since + MOST or now < self._off_until or not wrong):
            self._go_on()

    def _rest(self) -> None:
        """Stop listening when no agent needs it, and the user does not type just then."""
        if self._on and not (self._guards or self._waiting()) and time.monotonic() > self._last + QUIET:
            self._listen_to_keys(False)
            self._on = False

    def _listen_to_keys(self, on: bool) -> None:
        for tap in self._taps:
            self._q.CGEventTapEnable(tap, on)

    def _hear(self, words: list[str]) -> None:
        if len(words) == 1:
            self._guards.pop(words[0], None)
            return
        number, users, taken, agents = words
        self._guards[number] = int(users), taken == "1", int(agents)
        if not self._on:
            q = self._q
            if not self._taps and (first := self._new_tap(q.kCGSessionEventTap, self._typed)):  # not before the user has allowed it
                self._taps = [first, *filter(None, [self._new_tap(q.kCGAnnotatedSessionEventTap, self._goes_to)])]
            if self._taps:
                self._listen_to_keys(True)
                self._on, self._last = True, time.monotonic()
        print("ready", flush=True)

    def _new_tap(self, place: int, called: Any) -> Any:
        q = self._q
        kinds = sum(q.CGEventMaskBit(kind) for kind in (q.kCGEventKeyDown, q.kCGEventKeyUp, q.kCGEventFlagsChanged))
        tap = q.CGEventTapCreate(place, q.kCGHeadInsertEventTap, q.kCGEventTapOptionDefault, kinds, called, None)
        if tap:
            q.CFRunLoopAddSource(q.CFRunLoopGetCurrent(), q.CFMachPortCreateRunLoopSource(None, tap, 0), q.kCFRunLoopDefaultMode)
        return tap

    def _wrong(self) -> bool:
        if not self._guards:
            return False
        front = self._mac.front_app()
        return any(taken or front != users for users, taken, _ in self._guards.values())

    def _typed(self, _proxy: Any, kind: int, event: Any, _more: Any) -> Any:
        """Called for every key. None means that nobody gets it now."""
        q = self._q
        if self._was_stopped(kind):
            return event
        self._last = now = time.monotonic()
        mark = q.CGEventGetIntegerValueField(event, q.kCGEventSourceUserData)
        if mark == AGENTS:
            return event
        if mark == OURS:
            self._passing, self._sent = self._passing - 1, now  # as long as they come, none is lost
        if mark == OURS or (not self._waiting() and not self._overtakes() and (now < self._off_until or not self._wrong())):
            if len(self._taps) > 1:
                self._between.append(now)
            return event
        if not self._waiting():
            self._since = now
        self._held.append(q.CGEventCreateCopy(event))
        return None

    def _was_stopped(self, kind: int) -> bool:
        """macOS says that it no longer waits for this program, which was too slow once."""
        if kind not in (self._q.kCGEventTapDisabledByTimeout, self._q.kCGEventTapDisabledByUserInput):
            return False
        if self._on:
            self._listen_to_keys(True)
        return True

    def _goes_to(self, _proxy: Any, kind: int, event: Any, _more: Any) -> Any:
        """Called when macOS has chosen the app that gets a key. The keyboard may have gone to an agent's window since the key went by ``_typed``."""
        q = self._q
        if self._was_stopped(kind):
            return event
        mark = q.CGEventGetIntegerValueField(event, q.kCGEventSourceUserData)
        if mark == AGENTS:
            return event
        if self._between:
            self._between.popleft()
        app, now = q.CGEventGetIntegerValueField(event, q.kCGEventTargetUnixProcessID), time.monotonic()
        right = not app or all(app == users and not taken for users, taken, _ in self._guards.values())
        others = mark == OURS and not self._wrong() and all(app != agents for _, _, agents in self._guards.values())  # Spotlight is never the app in front
        if right and not self._wrong():
            self._off_until = 0.0  # it is back
        if right or others:
            self._tries = 0
        elif not self._astray:
            self._tries += 1
            if self._tries > TRIES:
                self._tries, self._off_until = 0, now + 2
        if not self._astray and (right or others or now < self._off_until):
            return event
        if not self._waiting():
            self._since = now
        self._caught = now
        self._astray.append(q.CGEventCreateCopy(event))
        return None

    def _overtakes(self) -> bool:
        """Whether a key that goes on now would arrive before those that have waited, which come by here once more."""
        return self._passing > 0 and time.monotonic() < self._sent + LOST

    def _go_on(self) -> None:
        now = time.monotonic()
        if now > self._since + MOST and self._wrong():
            self._off_until = now + 2  # it did not come back, so do not make the user wait again
        held, self._held, self._astray = self._astray + self._held, [], []
        self._passing, self._sent = len(held), now
        for event in held:
            self._q.CGEventSetIntegerValueField(event, self._q.kCGEventSourceUserData, OURS)
            self._q.CGEventPost(self._q.kCGSessionEventTap, event)
