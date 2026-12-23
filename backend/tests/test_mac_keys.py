"""The keys that wait on a Mac, with a stand-in for macOS: one queue that every key goes through, as there."""

import queue
import random
from collections import deque

import pytest

from panechorus.desktop import mac_keys


class Computer:
    """Keys come in at one end. The holder sees each first, and what it lets go on arrives in a window."""

    kCGEventTapDisabledByTimeout, kCGEventTapDisabledByUserInput, kCGEventSourceUserData, kCGSessionEventTap = -1, -2, 42, 1

    def __init__(self):
        self.line, self.arrived = deque(), []

    CGEventGetIntegerValueField = staticmethod(lambda event, _field: event["mark"])
    CGEventSetIntegerValueField = staticmethod(lambda event, _field, value: event.update(mark=value))
    CGEventCreateCopy = staticmethod(dict)

    def CGEventTapEnable(self, tap, on):
        tap["on"] = on

    def CGEventPost(self, _place, event):
        self.line.append(event)

    def go(self, holder):
        event = self.line.popleft()
        if holder._typed(None, 10, event, None) is not None:
            self.arrived.append(event["key"])


@pytest.fixture
def holder(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(mac_keys.time, "monotonic", lambda: clock[0])
    held = object.__new__(mac_keys._Holder)
    held._q, held._tap, held._guards, held._held, held._passing = Computer(), None, {"1": (7, False)}, [], 0
    held._since = held._off_until = held._sent = held._last = 0.0
    held._on = True
    held._said, held.clock, held.at_wrong_window = queue.SimpleQueue(), clock, False
    held._wrong = lambda: held.at_wrong_window
    return held


@pytest.mark.parametrize("seed", range(40))
def test_no_key_is_lost_or_overtakes_another(holder, seed):
    chance, typed = random.Random(seed), []
    computer = holder._q
    for step in range(3000):
        holder.clock[0] += 0.001
        if chance.random() < 0.05:
            holder.at_wrong_window = not holder.at_wrong_window
        if chance.random() < 0.2:
            typed.append(step)
            computer.line.append({"key": step, "mark": 0})
        if computer.line and chance.random() < 0.6:
            computer.go(holder)
        if holder._held and not holder._overtakes() and (holder.clock[0] > holder._since + mac_keys.MOST or not holder._wrong()):
            holder._go_on()
    holder.at_wrong_window = False
    while computer.line or holder._held:
        holder.clock[0] += 0.001
        if computer.line:
            computer.go(holder)
        elif not holder._overtakes():
            holder._go_on()
    assert computer.arrived == typed


def test_it_listens_until_the_user_makes_a_pause(holder):
    """On a real Mac, a letter was lost when the listening ended just as it came."""
    holder._tap, holder._guards = {"on": True}, {}
    for _ in range(50):
        holder.clock[0] += 0.08
        holder._q.line.append({"key": "a", "mark": 0})
        holder._q.go(holder)
        holder._rest()
        assert holder._tap["on"]
    holder.clock[0] += mac_keys.QUIET + 0.01
    holder._guards = {"1": (7, False)}
    holder._rest()
    assert holder._tap["on"]
    holder._guards = {}
    holder._rest()
    assert not holder._tap["on"] and len(holder._q.arrived) == 50


def test_a_key_waits_only_for_a_moment(holder):
    holder.at_wrong_window = True
    holder._q.line.append({"key": "a", "mark": 0})
    holder._q.go(holder)
    assert holder._q.arrived == [] and len(holder._held) == 1
    holder.clock[0] = mac_keys.MOST + 0.01
    holder._go_on()
    holder._q.go(holder)
    holder._q.line.append({"key": "b", "mark": 0})
    holder._q.go(holder)  # the keyboard is still not back, so this one does not wait at all
    assert holder._q.arrived == ["a", "b"]
