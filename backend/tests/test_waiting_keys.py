"""The program that lets the keys of the user wait on a Mac, with a stand-in for the system, so this runs everywhere."""
import sys
import time
from types import SimpleNamespace

import pytest

import panechorus.desktop
from panechorus.desktop import mac_keys


class System:
    """Hands every posted key back to the listener, as macOS does, but only when ``deliver`` is called."""

    kCGEventSourceUserData = kCGSessionEventTap = 0
    kCGEventTapDisabledByTimeout, kCGEventTapDisabledByUserInput = -1, -2

    def __init__(self):
        self.front, self.posted, self.arrived = 1, [], []

    def CGEventGetIntegerValueField(self, event, _field):
        return event["mark"]

    def CGEventSetIntegerValueField(self, event, _field, mark):
        event["mark"] = mark

    def CGEventCreateCopy(self, event):
        return dict(event)

    def CGEventPost(self, _place, event):
        self.posted.append(event)

    def type(self, holder, letter):
        self.arrive(holder, {"key": letter, "mark": 0})

    def arrive(self, holder, event):
        if passed := holder._typed(None, 10, event, None):
            self.arrived.append(passed["key"])

    def deliver(self, holder):
        posted, self.posted = self.posted, []
        for event in posted:
            self.arrive(holder, event)


@pytest.mark.parametrize("seconds", [0.0, 0.35, 0.7])
def test_no_key_overtakes_those_that_have_waited(monkeypatch, seconds):
    """A busy Mac needs a while to hand them on."""
    system, clock = System(), [100.0]
    monkeypatch.setitem(sys.modules, "Quartz", system)
    monkeypatch.setattr(panechorus.desktop, "mac_system", SimpleNamespace(front_app=lambda: system.front), raising=False)
    monkeypatch.setattr(mac_keys, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=time.sleep))
    holder = mac_keys._Holder()
    holder._guards["1"] = (1, False)
    system.type(holder, "a")
    system.front = 2  # the window of an agent
    system.type(holder, "b")
    system.type(holder, "c")
    system.front = 1
    holder._turn()
    clock[0] += seconds
    system.type(holder, "d")
    system.deliver(holder)
    holder._turn()
    system.deliver(holder)
    system.type(holder, "e")
    assert "".join(system.arrived) == "abcde"


def test_the_user_is_not_kept_waiting_if_a_key_gets_lost(monkeypatch):
    system, clock = System(), [100.0]
    monkeypatch.setitem(sys.modules, "Quartz", system)
    monkeypatch.setattr(panechorus.desktop, "mac_system", SimpleNamespace(front_app=lambda: system.front), raising=False)
    monkeypatch.setattr(mac_keys, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=time.sleep))
    holder = mac_keys._Holder()
    holder._guards["1"] = (1, False)
    system.front = 2
    system.type(holder, "a")
    system.front = 1
    holder._turn()
    system.posted.clear()  # it never comes
    clock[0] += 0.3
    system.type(holder, "b")
    clock[0] += 1.0
    holder._turn()
    system.deliver(holder)
    system.type(holder, "c")
    assert "".join(system.arrived) == "bc"
