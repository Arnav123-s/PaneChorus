"""The keys that wait on a Mac, with a stand-in for macOS: one queue that every key goes through, and one on the way to the app that gets it."""

import queue
import random
from collections import deque

import pytest

from panechorus.desktop import mac_keys


class Computer:
    """Keys come in at one end. The holder sees each first. What it lets go on gets to an app, which is chosen only then, and the holder sees that too."""

    kCGEventTapDisabledByTimeout, kCGEventTapDisabledByUserInput, kCGSessionEventTap = -1, -2, 1
    kCGEventSourceUserData, kCGEventTargetUnixProcessID = "mark", "app"

    def __init__(self):
        self.line, self.way, self.arrived, self.lost, self.app = deque(), deque(), [], [], 7

    CGEventGetIntegerValueField = staticmethod(lambda event, field: event[field])
    CGEventSetIntegerValueField = staticmethod(lambda event, field, value: event.update({field: value}))
    CGEventCreateCopy = staticmethod(dict)

    def CGEventTapEnable(self, tap, on):
        tap["on"] = on

    def CGEventPost(self, _place, event):
        self.line.append(event)

    def go(self, holder):
        event = self.line.popleft()
        if holder._typed(None, 10, event, None) is not None:
            self.way.append(event)

    def hand_on(self, holder):
        event = self.way.popleft()
        event["app"] = self.app
        if holder._goes_to(None, 10, event, None) is not None:
            (self.arrived if event["app"] == 7 else self.lost).append(event["key"])

    def settle(self, holder):
        for _ in range(100):
            holder.clock[0] += 0.001
            while self.line:
                self.go(holder)
            while self.way:
                self.hand_on(holder)
            holder._turn()


@pytest.fixture
def holder(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(mac_keys.time, "monotonic", lambda: clock[0])
    held = object.__new__(mac_keys._Holder)
    held._q, held._taps, held._guards, held._held, held._astray, held._passing = Computer(), [{}, {}], {"1": (7, False, 8)}, [], [], 0
    held._between = deque()
    held._tries = 0
    held._since = held._off_until = held._caught = held._sent = held._last = 0.0
    held._on = True
    held._said, held.clock, held.at_wrong_window = queue.SimpleQueue(), clock, False
    held._wrong = lambda: held.at_wrong_window
    return held


@pytest.mark.parametrize("behind", [0, 25])
@pytest.mark.parametrize("slow", [0.6, 0.02])
@pytest.mark.parametrize("seed", range(40))
def test_no_key_is_lost_or_overtakes_another(holder, seed, slow, behind):
    """``behind``: for so long, keys still go to the last app when macOS already names another one."""
    chance, typed, was = random.Random(seed), [], deque([7] * behind)
    computer = holder._q
    for step in range(40):
        holder.clock[0] += 0.001
        if chance.random() < 0.05:
            holder.at_wrong_window = not holder.at_wrong_window
        was.append(8 if holder.at_wrong_window else 7)
        computer.app = was.popleft()
        if chance.random() < min(0.2, slow / 3):
            typed.append(step)
            computer.line.append({"key": step, "mark": 0})
        if computer.line and chance.random() < slow:
            computer.go(holder)
        if computer.way and chance.random() < 0.8:
            computer.hand_on(holder)
        holder._turn()
    holder.at_wrong_window, computer.app = False, 7
    computer.settle(holder)
    assert (computer.arrived, computer.lost) == (typed, [])


@pytest.mark.parametrize("named", [True, False])
def test_letters_wait_for_a_computer_that_has_far_too_much_to_do(holder, named):
    """As seen on one: a new browser window kept the keyboard for a second and more, and a key took that long to come by again.

    ``named``: whether macOS says that the browser is in front, or only gives it the keys."""
    computer, typed = holder._q, "typing"
    holder.at_wrong_window, computer.app = named, 8
    for step in range(1500):
        holder.clock[0] += 0.001
        if step % 100 == 0 and step // 100 < len(typed):
            computer.line.append({"key": typed[step // 100], "mark": 0})
        if step % 10 == 0:
            while computer.line:
                computer.go(holder)
            while computer.way:
                computer.hand_on(holder)
        holder._turn()
    holder.at_wrong_window, computer.app = False, 7
    holder.clock[0] += 0.1
    holder._turn()
    holder.clock[0] += 1.2
    computer.line.append({"key": "!", "mark": 0})
    computer.line.rotate(1)  # the new key comes by before those that waited
    computer.settle(holder)
    assert ("".join(computer.arrived), computer.lost) == ("typing!", [])


def test_a_shortcut_that_macos_keeps_for_itself_holds_up_the_next_key_only_for_a_moment(holder):
    computer = holder._q
    computer.line.append({"key": "cmd+space", "mark": 0})
    computer.go(holder)
    computer.way.clear()
    holder.at_wrong_window = True
    computer.line.append({"key": "a", "mark": 0})
    computer.go(holder)
    holder.at_wrong_window = False
    holder.clock[0] += mac_keys.BETWEEN + 0.01
    computer.settle(holder)
    assert computer.arrived == ["a"]


def test_what_an_agent_types_goes_to_its_own_window(holder):
    event = {"key": "x", "mark": mac_keys.AGENTS, "app": 8}
    assert holder._goes_to(None, 10, event, None) is event and not holder._waiting()


def test_spotlight_gets_its_keys(holder):
    """It takes them without being the app in front."""
    holder._q.app = 9
    holder._q.line.extend({"key": key, "mark": 0} for key in "abc")
    holder._q.settle(holder)
    assert holder._q.lost == ["a", "b", "c"] and not holder._waiting()  # lost for the user's window, which is where it does not belong


def test_keys_wait_again_once_the_keyboard_has_been_back(holder):
    """On a real Mac, an agent needed the keyboard for 0.7 seconds, and a second later for 0.3. Letters of that second time were lost."""
    computer, holder.at_wrong_window = holder._q, True
    computer.app = 8
    computer.line.append({"key": "a", "mark": 0})
    computer.go(holder)
    holder.clock[0] += mac_keys.MOST + 0.01
    computer.settle(holder)
    assert computer.lost == ["a"]  # it has waited long enough
    holder.at_wrong_window, computer.app = False, 7
    computer.line.append({"key": "b", "mark": 0})
    computer.settle(holder)
    holder.at_wrong_window, computer.app = True, 8
    computer.line.append({"key": "c", "mark": 0})
    computer.settle(holder)
    holder.at_wrong_window, computer.app = False, 7
    computer.settle(holder)
    assert (computer.arrived, computer.lost) == (["b", "c"], ["a"])


def test_keys_that_only_ever_go_to_an_agent_do_not_wait_for_good(holder):
    computer = holder._q
    computer.app = 8  # while the app of the user is the one in front
    computer.line.append({"key": "a", "mark": 0})
    computer.settle(holder)
    assert computer.lost == []
    for _ in range(round(mac_keys.MOST / 0.1) + 5):
        computer.settle(holder)
    assert computer.lost == ["a"] and not holder._waiting()


def test_the_user_is_not_kept_waiting_if_a_key_gets_lost(holder):
    computer, holder.at_wrong_window = holder._q, True
    computer.line.append({"key": "a", "mark": 0})
    computer.go(holder)
    holder.at_wrong_window = False
    holder._turn()
    computer.line.clear()  # it never comes back
    computer.line.append({"key": "b", "mark": 0})
    holder.clock[0] += mac_keys.LOST + 0.01
    computer.settle(holder)
    assert computer.arrived == ["b"]


def test_it_listens_until_the_user_makes_a_pause(holder):
    """On a real Mac, a letter was lost when the listening ended just as it came."""
    holder._taps, holder._guards = [{"on": True}, {}], {}
    for _ in range(50):
        holder.clock[0] += 0.08
        holder._q.line.append({"key": "a", "mark": 0})
        holder._q.go(holder)
        holder._q.hand_on(holder)
        holder._rest()
        assert holder._taps[0]["on"]
    holder.clock[0] += mac_keys.QUIET + 0.01
    holder._guards = {"1": (7, False, 8)}
    holder._rest()
    assert holder._taps[0]["on"]
    holder._guards = {}
    holder._rest()
    assert not holder._taps[0]["on"] and len(holder._q.arrived) == 50


def test_a_key_waits_only_for_a_moment(holder):
    computer, holder.at_wrong_window = holder._q, True
    computer.app = 8
    computer.line.append({"key": "a", "mark": 0})
    computer.settle(holder)
    assert computer.lost == [] and len(holder._held) == 1
    holder.clock[0] = mac_keys.MOST + 0.01
    computer.settle(holder)
    computer.line.append({"key": "b", "mark": 0})
    computer.go(holder)  # the keyboard is still not back, so this one does not wait at all
    computer.hand_on(holder)
    assert computer.lost == ["a", "b"]
