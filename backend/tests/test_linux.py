"""Real desktop tests on Linux with X11: a real text editor, calculator and window manager.

They need mousepad (or another editor), gnome-calculator, a window manager and at-spi2-core, see .github/workflows/ci.yml.
"""

import asyncio
import glob
import io
import os
import signal
import subprocess
import sys
import threading
import time
from collections import Counter

import pytest

if not sys.platform.startswith("linux"):
    pytest.skip("needs a real Linux desktop", allow_module_level=True)

from PIL import Image

from fakes import Script, step
from Xlib.ext import xtest

from panechorus.desktop import DesktopError, NeedsInput, PointerOverride, UnavailableDesktop, get_desktop
from panechorus import desktop as desktop_module
from panechorus.desktop import linux as linux_module
from panechorus.desktop.linux import _Screen
from panechorus.engine import Engine
from panechorus import card
from panechorus.overlay import NullOverlay, create_overlay
from panechorus.store import Store

if isinstance(found := get_desktop(), UnavailableDesktop) or found.note:
    assert not os.environ.get("PANECHORUS_MUST_HAVE_DESKTOP"), found.note
    pytest.skip(found.note, allow_module_level=True)

WITH_TK = next(
    p for p in (sys.executable, "/usr/bin/python3", *sorted(glob.glob("/usr/bin/python3.??")))
    if os.path.exists(p) and not subprocess.run([p, "-c", "import tkinter"], capture_output=True).returncode
)
USER_APP = """
import os, tkinter
root = tkinter.Tk(); root.title("Letter by the user"); root.geometry("420x260+1150+80")
box = tkinter.Text(root); box.pack(); box.focus_force()
def changed(_=None):
    with open({path!r} + "~", "w") as new: new.write(box.get("1.0", "end-1c"))
    os.replace({path!r} + "~", {path!r})  # in one go, or whoever reads it just now finds it empty
box.bind("<KeyRelease>", changed); changed(); root.mainloop()
"""


@pytest.fixture
def desktop():
    desktop = get_desktop()
    before = {w.handle for w in desktop.windows()}
    yield desktop
    for window in desktop.windows():
        if window.handle not in before:
            close(desktop, window)


def test_an_accessibility_service_that_is_still_starting(monkeypatch):
    """On a busy PC it took longer than three seconds, and all agents were without a desktop until the app was started again."""
    send, slow = linux_module._Bus._send, [TimeoutError(), TimeoutError()]

    def busy(connection, message):
        if slow:
            raise slow.pop()
        return send(connection, message)
    monkeypatch.setattr(linux_module._Bus, "_send", staticmethod(busy))
    assert get_desktop().available and not slow

    monkeypatch.setattr(desktop_module, "PATIENCE", 0)
    slow.append(TimeoutError())
    missing = get_desktop()
    assert not missing.available and "(it did not answer in time)" in missing.note
    assert missing.again().available


def test_a_window_manager_that_starts_after_the_app(monkeypatch):
    number = _Screen.number
    monkeypatch.setattr(_Screen, "number", lambda self, name: 0)
    desktop = get_desktop()
    assert desktop.available and desktop.rooms is None
    monkeypatch.setattr(_Screen, "number", number)
    assert desktop.rooms and desktop.rooms is desktop.rooms


def close(desktop, window):
    if pid := desktop._screen.pid(window.handle):  # 0 when it is closed already, which would mean ourselves
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    wait_for(lambda: window.handle not in desktop._screen.stack())


def wait_for(condition, seconds=8.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.03)
    return False


@pytest.fixture
def notepad(desktop):
    return desktop.open_app("notepad")


@pytest.fixture
def user(desktop, tmp_path):
    """The user's own window, in front and with the keyboard."""
    path = tmp_path / "letter.txt"
    app = subprocess.Popen([WITH_TK, "-c", USER_APP.format(path=str(path))])
    assert wait_for(lambda: any(w.title == "Letter by the user" for w in desktop.windows()) and path.exists())
    window = next(w for w in desktop.windows() if w.title == "Letter by the user")
    desktop._screen.activate(window.handle)
    assert wait_for(lambda: desktop._screen.front() == window.handle)
    yield window, path
    app.kill()
    app.wait()


def editor(desktop, window, owner="t"):
    return next(e for e in desktop.snapshot(window.handle, owner).elements if e.type in ("Edit", "Document"))


def element(desktop, window, name, owner="t"):
    return next(e for e in desktop.snapshot(window.handle, owner).elements if e.name == name)


def test_writes_into_a_real_editor_and_reads_it_back(desktop, notepad):
    text = "Hello from PaneChorus\nSecond line: ünïcode ✓ {braces} 100%"
    assert "read them back" in desktop.write_text("t", editor(desktop, notepad).index, text)
    assert editor(desktop, notepad).value == text


def test_two_editor_windows_stay_separate(desktop, notepad):
    other = desktop.open_app("notepad")
    assert other.handle != notepad.handle
    desktop.write_text("a", editor(desktop, notepad, "a").index, "first")
    desktop.write_text("b", editor(desktop, other, "b").index, "second")
    assert (editor(desktop, notepad).value, editor(desktop, other).value) == ("first", "second")


def test_an_agent_calculates_without_touching_mouse_or_focus(desktop, user):
    calculator = desktop.open_app("calculator")
    desktop._screen.move(5, 5)
    for name in ("7", "×", "8", "="):
        assert "not used" in desktop.click("t", element(desktop, calculator, name).index, False, 28)
    assert wait_for(lambda: any("56" in e.value + e.name for e in desktop.snapshot(calculator.handle, "t").elements))
    assert desktop._screen.pointer() == (5, 5) and desktop._screen.front() == user[0].handle


SLOW_APP = """
import time, tkinter
time.sleep(3)
root = tkinter.Tk(); root.title("Slow app"); root.geometry("300x200+300+300"); box = tkinter.Entry(root); box.pack(); box.focus_force(); root.after(5000, root.destroy); root.mainloop()
"""


def test_a_window_that_comes_too_late_does_not_get_the_keyboard(desktop, user, monkeypatch):
    monkeypatch.setitem(linux_module.APPS, "paint", [[WITH_TK, "-c", SLOW_APP]])
    monkeypatch.setattr(linux_module, "PATIENCE", (1, 1))
    with pytest.raises(DesktopError, match="in time"):
        desktop.open_app("paint")
    fronts, seen, deadline = Counter(), 0.0, time.monotonic() + 12
    while time.monotonic() < deadline and not (seen and time.monotonic() > seen + 1.5):
        if not seen and any(w.title == "Slow app" for w in desktop.windows()):
            seen = time.monotonic()
        fronts[desktop._screen.front() == user[0].handle] += 1
        time.sleep(0.02)
    assert seen and desktop._screen.front() == user[0].handle and fronts[False] <= 5, (seen, fronts)
    assert wait_for(lambda: not any(t.name == "late window" for t in threading.enumerate()))
    assert wait_for(lambda: not any(w.title == "Slow app" for w in desktop.windows()))


def test_entries_of_closed_menus_work_without_opening_them(desktop, notepad, user):
    if "mousepad" not in notepad.process:
        pytest.skip("this editor has no menu bar")
    desktop.write_text("t", editor(desktop, notepad).index, "one line")
    before = {w.handle for w in desktop.windows()}
    desktop.click("t", element(desktop, notepad, "File > New Window").index, False, 28)
    assert wait_for(lambda: {w.handle for w in desktop.windows()} - before)
    time.sleep(0.5)
    assert desktop._screen.front() == user[0].handle


def test_user_can_take_the_mouse_back(desktop, notepad):
    time.sleep(1)
    desktop._screen.move(5, 5)
    index, over = editor(desktop, notepad).index, threading.Event()

    def push():
        screen = _Screen()
        wait_for(lambda: screen.pointer() != (5, 5), 20)
        while not over.wait(0.1):  # more than once, as a busy computer may be late
            x, y = screen.pointer()
            screen.move(x + 150, y + 120)

    thread = threading.Thread(target=push)
    thread.start()
    try:
        with pytest.raises(PointerOverride):
            desktop.click("t", index, True, 28)
    finally:
        over.set()
        thread.join()
    assert "real mouse" in desktop.click("t", index, True, 28)  # works again once the mouse is let go


def test_keys_reach_the_right_window_and_the_user_gets_the_focus_back(desktop, notepad, user):
    desktop.write_text("t", editor(desktop, notepad).index, "remove me")
    with pytest.raises(NeedsInput):
        desktop.press_keys(notepad.handle, "ctrl+a")  # not without the user's permission
    desktop.press_keys(notepad.handle, "ctrl+a", borrow=True)
    desktop.press_keys(notepad.handle, "backspace", borrow=True)
    assert editor(desktop, notepad).value == ""
    assert wait_for(lambda: desktop._screen.front() == user[0].handle)


def test_the_real_keyboard_can_type_any_text(desktop, notepad):
    desktop._bring_to_front(notepad.handle)
    desktop._bus.call(desktop._control("t", editor(desktop, notepad).index)[1], "org.a11y.atspi.Component", "GrabFocus")
    desktop._screen.type("Añb ✓\nC, 100%!")
    assert wait_for(lambda: editor(desktop, notepad).value == "Añb ✓\nC, 100%!"), editor(desktop, notepad).value


def test_command_output_errors_and_stop(desktop):
    assert desktop.run_command("echo héllo", "t") == "héllo"
    with pytest.raises(DesktopError, match="exit code 3"):
        desktop.run_command("exit 3", "t")
    timer = threading.Timer(1, desktop.kill_commands, ["t"])
    timer.start()
    started = time.monotonic()
    with pytest.raises(DesktopError):
        desktop.run_command("sleep 30 | cat", "t")
    assert time.monotonic() - started < 10


def test_agents_cannot_see_or_use_panechorus(desktop):
    code = "import tkinter; r = tkinter.Tk(); r.title('PaneChorus'); r.geometry('300x200+20+20'); r.mainloop()"
    app = subprocess.Popen([WITH_TK, "-c", code])
    try:
        screen = desktop._screen
        assert wait_for(lambda: any(screen.title(h) == "PaneChorus" for h in screen.stack()))
        handle = next(h for h in screen.stack() if screen.title(h) == "PaneChorus")
        assert handle not in [w.handle for w in desktop.windows()]
        for use in (lambda: desktop.snapshot(handle, "t"), lambda: desktop.press_keys(handle, "enter", borrow=True), lambda: desktop.screenshot(handle)):
            with pytest.raises(DesktopError, match="not allowed"):
                use()
    finally:
        app.kill()
        app.wait()


def test_only_listed_apps_and_local_folders_open(desktop):
    for bad in ("bash", "/bin/sh", "notepad; rm x"):
        with pytest.raises(DesktopError, match="allowed app list"):
            desktop.open_app(bad)
    for bad in ("file:///etc/passwd", "https://a.b/ --new"):
        with pytest.raises(DesktopError, match="Only plain"):
            desktop.open_url(bad)


def test_cursor_is_drawn_but_lets_clicks_through(desktop, notepad):
    overlay = create_overlay()
    try:
        area = editor(desktop, notepad).rect
        desktop._bring_to_front(notepad.handle)
        overlay.show("a", "Tester", "#ff00ff", area, window=notepad.handle)

        def drawn():
            picture = Image.open(io.BytesIO(desktop.screenshot(notepad.handle, 4000)))
            return sum(1 for r, g, b in picture.getdata() if r > 220 and g < 60 and b > 220) > 100

        assert wait_for(drawn)
        front = desktop._screen.front()
        desktop.click("t", editor(desktop, notepad).index, True, 28)
        assert desktop._screen.front() == front == notepad.handle
        cover = desktop.open_app("notepad")
        desktop._bring_to_front(cover.handle)
        # Mousepad puts the second window next to or over the first one, so ask what the user sees at the cursor.
        seen = desktop._screen.at(min((area[0] + area[2]) // 2, area[0] + 160), min((area[1] + area[3]) // 2, area[1] + 70)) == notepad.handle
        time.sleep(0.4)
        assert drawn() == seen
    finally:
        overlay.close()


def pink_at(desktop):
    """The middle of what is pink on the screen."""
    picture = Image.open(io.BytesIO(desktop.screenshot(max_width=10_000))).convert("RGB")
    found = [(n % picture.width, n // picture.width) for n, (r, g, b) in enumerate(zip(*[iter(picture.tobytes())] * 3)) if r > 200 and g < 80 and b > 200]
    return tuple(sum(p[n] for p in found) / len(found) for n in (0, 1)) if len(found) > 100 else None


def move_window(desktop, handle, x, y):
    desktop._screen.window(handle).configure(x=x, y=y)
    desktop._screen.display.sync()


def test_a_pointer_goes_along_when_its_window_is_moved(desktop, notepad):
    """People move windows while an agent thinks, and an app can open somewhere else than it first says."""
    overlay = create_overlay()
    try:
        desktop._bring_to_front(notepad.handle)
        area = editor(desktop, notepad).rect
        overlay.show("a", "Tester", "#ff00ff", area, window=notepad.handle)
        assert wait_for(lambda: pink_at(desktop))
        time.sleep(0.5)
        before = pink_at(desktop)
        left, top, *_ = desktop._window(notepad.handle).rect
        move_window(desktop, notepad.handle, left + 90, top + 60)
        assert wait_for(lambda: (now := pink_at(desktop)) and abs(now[0] - before[0] - 90) < 25 and abs(now[1] - before[1] - 60) < 25), (before, pink_at(desktop))
        overlay.hide("a")
        assert wait_for(lambda: not pink_at(desktop))
        overlay.show("a", "Tester", "#ff00ff", (area[0] - 5000, area[1], area[0] - 4000, area[3]), window=notepad.handle)  # where it was before
        assert wait_for(lambda: pink_at(desktop)), "The pointer does not find its window"
    finally:
        overlay.close()


REQUEST = {
    "id": "ok-1", "agentName": "Tester", "color": "#BE123C", "kind": "borrow", "title": 'Click button "Save"', "exact": "",
    "window": "Notes", "reason": "", "canRemember": True, "review": None,
}


def test_card_is_answered_without_taking_the_focus(desktop, notepad):
    overlay, answers, screen = create_overlay(), [], desktop._screen
    try:
        desktop._bring_to_front(notepad.handle)
        front = screen.front()
        overlay.ask(REQUEST, lambda *answer: answers.append(answer))
        whole = screen.display.screen()
        image, places = card.draw(REQUEST, card.scale_for(whole.height_in_pixels))
        work = (screen._get(screen.root, "_NET_WORKAREA") or (0, 0, whole.width_in_pixels, whole.height_in_pixels))[:4]
        left, top = work[0] + work[2] - image.width - 16, work[1] + work[3] - image.height - 16

        def press(answer):
            box = places[answer]
            subprocess.run(["xdotool", "mousemove", str(left + (box[0] + box[2]) // 2), str(top + (box[1] + box[3]) // 2), "click", "1"], check=True)
            time.sleep(0.3)

        time.sleep(0.3)
        press("yes")
        assert answers == []  # it appeared under the mouse just now
        time.sleep(1)
        assert screen.under_pointer() == 0  # what an agent checks before it clicks
        for answer in ("yes", "always", "no"):
            press(answer)
        assert answers == [("ok-1", "yes"), ("ok-1", "always"), ("ok-1", "no")]
        assert screen.front() == front
        overlay.ask(None, print)
        time.sleep(0.3)
        press("yes")
        assert len(answers) == 3
    finally:
        overlay.close()


@pytest.mark.parametrize("style", ["pet", "pointer"])
def test_pet_follows_the_mouse_lets_clicks_through_and_opens_its_card(desktop, notepad, style):
    overlay, answers, screen = create_overlay(), [], desktop._screen

    def go(x, y, *more):
        subprocess.run(["xdotool", "mousemove", str(x), str(y), *more], check=True)

    try:
        desktop._bring_to_front(notepad.handle)
        front = screen.front()
        go(300, 300)
        overlay.ask({**REQUEST, "style": style}, lambda *answer: answers.append(answer))
        time.sleep(0.5)
        go(900, 500)
        time.sleep(1.5)
        friend = overlay._follower
        assert 900 < friend.box[0] < 1000 and 500 < friend.box[1] < 600
        x, y = (friend.box[0] + friend.box[2]) // 2, (friend.box[1] + friend.box[3]) // 2
        go(x, y)
        assert screen.root.query_pointer().child.id != overlay._friend.id  # a click goes to what is behind it
        assert wait_for(lambda: overlay._card and friend.card, 2)
        place = card.draw(REQUEST, friend.scale)[1]["yes"]
        time.sleep(1.2)
        go(friend.card[0] + (place[0] + place[2]) // 2, friend.card[1] + (place[1] + place[3]) // 2, "click", "1")
        assert wait_for(lambda: answers == [("ok-1", "yes")], 2)
        go(100, 1000)
        assert wait_for(lambda: not overlay._card, 4)  # it closes again and comes along
        assert wait_for(lambda: friend.box[0] < 250, 3)
        assert screen.front() == front
    finally:
        overlay.close()


def test_agents_keep_working_behind_other_windows_and_minimized(desktop, notepad, user):
    subprocess.run(["xdotool", "windowminimize", str(notepad.handle)], check=True)
    assert wait_for(lambda: desktop._screen.minimized(notepad.handle))
    desktop.write_text("t", editor(desktop, notepad).index, "written while minimized")
    assert editor(desktop, notepad).value == "written while minimized"
    assert desktop._screen.minimized(notepad.handle) and desktop._screen.front() == user[0].handle


def agents(engine, *names):
    base = engine.store.agents[0]
    engine.store.data["agents"] = [{**base, "id": f"agent-{n}", "name": n, "shortTag": n, "lastStatus": "ready"} for n in names]


OWN_APP = """
import tkinter
root = tkinter.Tk(); root.title("PaneChorus"); root.geometry("300x200+20+20"); tkinter.Entry(root).pack(); root.focus_force(); root.mainloop()
"""


@pytest.mark.parametrize("wait", [0, 0.15, 0.4])
def test_the_user_starts_a_task_and_goes_on_in_another_window(desktop, user, wait):
    """Start is pressed in PaneChorus, and while the app of the agent still opens, the user is in their own window again and types."""
    window, letter = user
    screen = _Screen()
    process = subprocess.Popen([WITH_TK, "-c", OWN_APP])
    try:
        assert wait_for(lambda: any(screen.title(h) == "PaneChorus" for h in screen.stack()))
        own = next(h for h in screen.stack() if screen.title(h) == "PaneChorus")
        screen.activate(own)
        assert wait_for(lambda: screen.front() == own)
        opening = threading.Thread(target=desktop.open_app, args=("notepad",))
        opening.start()
        time.sleep(wait)
        screen.move(1300, 200)  # a click into the own window, as people do it
        for kind in (screen.X.ButtonPress, screen.X.ButtonRelease):
            xtest.fake_input(screen.display, kind, 1)
            screen.display.sync()
            time.sleep(0.05)
        assert wait_for(lambda: screen.front() == window.handle), f"In front: {screen.title(screen.front())}. Under the mouse: {screen.title(screen.under_pointer())}"
        typed = "back in my letter while the app of the agent opens and my words stay mine "
        for char in typed:
            screen.type(char)
            time.sleep(0.03)
        opening.join()
        time.sleep(0.5)
        assert screen.front() == window.handle, screen.title(screen.front())
        assert len(letter.read_text()) >= len(typed) - 2, letter.read_text()  # at worst a letter while the window appears
    finally:
        process.kill()


def test_the_user_and_two_agents_work_at_the_same_time(desktop, user, tmp_path):
    window, letter = user
    screen, typed, fronts = _Screen(), "the user keeps writing this letter while two agents work on the same screen ", Counter()
    screen.move(1300, 200)
    index = editor(desktop, desktop.open_app("notepad")).index
    screen.activate(window.handle)
    assert wait_for(lambda: screen.front() == window.handle)
    engine = Engine(Store(tmp_path / "home"), desktop, create_overlay(), Script(
        agent_a=[step("open_app", "notepad"), step("write_text", element=index, text="Agent A was here"), step("finish", text="ok")],
        agent_b=[step("open_app", "calculator"), step("wait"), step("finish", text="ok")],
    ))
    engine.shortcuts = False  # every step is scripted here
    agents(engine, "a", "b")
    done = threading.Event()

    def type_letter():
        own = _Screen()
        while not done.is_set():
            for char in typed:
                own.type(char)
                fronts[own.front()] += 1
                time.sleep(0.03)

    writer = threading.Thread(target=type_letter)
    writer.start()

    async def work():
        tasks = [engine.start_task("agent-a", "x", "co_work"), engine.start_task("agent-b", "y", "co_work")]
        for _ in range(1500):
            if not engine.running():
                break
            await asyncio.sleep(0.02)
        await engine.close()
        return tasks

    tasks = asyncio.run(work())
    done.set()
    writer.join()
    time.sleep(0.3)
    assert [t.status for t in tasks] == ["completed", "completed"], [(t.summary, [(s["title"], s["result"]) for s in t.steps]) for t in tasks]
    # The window manager decides about the focus. The guard hands it back within milliseconds, so at worst a letter per opened window gets lost.
    got, wanted, lost = letter.read_text(), typed * 50, 0
    for place, char in enumerate(got):
        while wanted[place + lost] != char:
            lost += 1
            assert lost <= 2, got
    assert len(got) > 60 and sum(fronts.values()) - fronts[window.handle] <= 4, (got, fronts)
    for w in desktop.windows():
        if w.handle != window.handle:  # and none of it ended up in a window of an agent
            strays = [e.value for e in desktop.snapshot(w.handle, "check").elements if e.type in ("Edit", "Document") and e.value not in ("", "Agent A was here")]
            assert not strays, w
    assert screen.pointer() == (1300, 200)


def test_two_agents_write_in_the_same_document_together(desktop, notepad, tmp_path):
    engine = Engine(Store(tmp_path / "home"), desktop, NullOverlay(), Script())
    desktop.windows = lambda: [desktop._window(notepad.handle)]  # so that its number is known
    desktop.user_window = lambda: 0
    index = editor(desktop, notepad).index
    engine.ask = Script(
        agent_a=[step("focus_window", "w1"), step("write_text", element=index, text="from a"), *[step("run_command", f"date +%{n}d") for n in range(1, 6)]],
        agent_b=[step("focus_window", "w1"), step("write_text", element=index, text="from b")],
    )
    agents(engine, "a", "b")

    async def work():
        first = engine.start_task("agent-a", "x", "co_work")
        while not (first.window and first.snapshot) and first in engine.running():
            await asyncio.sleep(0.01)
        second, together = engine.start_task("agent-b", "y", "co_work"), False
        for _ in range(1200):
            together |= first in engine.running() and bool(second.window)
            if not engine.running():
                break
            await asyncio.sleep(0.01)
        await engine.close()
        return first, second, together

    first, second, together = asyncio.run(work())
    detail = [(t.status, t.summary, t.window, [(s["title"], s["result"]) for s in t.steps]) for t in (first, second)]
    assert together and first.status == second.status == "completed", detail
    assert sorted(editor(desktop, notepad).value.split()) == ["a", "b", "from", "from"], detail


def test_memory_check_answers(desktop):
    assert desktop.low_memory() is False


def test_agents_work_on_a_desktop_of_their_own_while_the_user_stays(desktop, user, tmp_path):
    screen, window, letter = desktop._screen, *user
    home, count = screen.number("_NET_CURRENT_DESKTOP"), screen.number("_NET_NUMBER_OF_DESKTOPS")
    engine = Engine(Store(tmp_path / "home"), desktop, NullOverlay(), Script(
        agent_a=[step("open_app", "notepad"), step("write_text", element="Text Editor", text="from another desktop"), step("finish", text="Done.")],
    ))
    engine.shortcuts = False  # every step is scripted here
    agents(engine, "a")
    agent = engine.store.agent("agent-a")
    agent["desktop"] = "own"
    indexes = {}
    look = desktop.snapshot

    def snapshot(handle, owner):  # the script names the element, its number is only known then
        shot = look(handle, owner)
        indexes.update({e.name or e.type: e.index for e in shot.elements if e.type in ("Edit", "Document")})
        for queue in engine.ask.answers.values():
            for answer in queue:
                if answer.get("action") == "write_text" and indexes:
                    answer["element"] = next(iter(indexes.values()))
        return shot

    desktop.snapshot = snapshot

    async def work():
        task = engine.start_task("agent-a", "x", "co_work")
        for _ in range(1500):
            if not engine.running():
                break
            await asyncio.sleep(0.02)
        assert task.status == "completed", (task.summary, [(s["title"], s["result"]) for s in task.steps])
        mine = task.window.handle
        assert screen.desktop_of(mine) not in (home, None) and screen.number("_NET_CURRENT_DESKTOP") == home and screen.front() == window.handle
        assert editor(desktop, task.window).value == "from another desktop"
        with pytest.raises(DesktopError, match="not visible"):
            desktop.screenshot(mine)  # else it would be a picture of the user's own window
        assert engine.state()["rooms"] == {"open": [{"key": "agent-a", "name": agent["name"]}], "visiting": ""}
        await engine.visit_room("agent-a")
        assert screen.number("_NET_CURRENT_DESKTOP") == screen.desktop_of(mine)
        await engine.visit_room("")
        assert screen.number("_NET_CURRENT_DESKTOP") == home and desktop.rooms.keys() == ["agent-a"]  # there is still work on it
        close(desktop, task.window)
        assert wait_for(lambda: mine not in screen.stack())
        await engine.close()

    asyncio.run(work())
    assert screen.number("_NET_NUMBER_OF_DESKTOPS") == count


def test_the_window_comes_to_the_user_when_it_needs_the_real_keyboard(desktop, notepad):
    screen, home = desktop._screen, desktop._screen.number("_NET_CURRENT_DESKTOP")
    desktop.rooms.put(notepad.handle, "team", "Agents")
    assert desktop.rooms.has(notepad.handle) == "team" and screen.elsewhere(notepad.handle)
    desktop.rooms.bring(notepad.handle)
    assert not desktop.rooms.has(notepad.handle) and screen.desktop_of(notepad.handle) == home
    desktop.press_keys(notepad.handle, "ctrl+a", borrow=True)
    desktop.rooms.put(notepad.handle, "team", "Agents")
    assert desktop.rooms.has(notepad.handle) == "team"


@pytest.mark.parametrize("wait", [0, 0.1, 0.3])
def test_a_window_that_the_user_opens_meanwhile_keeps_the_keyboard(desktop, user, tmp_path, wait):
    """The app of an agent is still starting, and the user opens something of their own. That is not the window of the agent."""
    screen, path = _Screen(), tmp_path / "second.txt"
    opening = threading.Thread(target=desktop.open_app, args=("notepad",))
    opening.start()
    time.sleep(wait)
    second = subprocess.Popen([WITH_TK, "-c", USER_APP.format(path=str(path)).replace("Letter by the user", "Second letter")])
    try:
        assert wait_for(lambda: any(screen.title(h) == "Second letter" for h in screen.stack()))
        mine = next(h for h in screen.stack() if screen.title(h) == "Second letter")
        screen.activate(mine)
        opening.join()
        time.sleep(0.6)
        assert screen.front() == mine, screen.title(screen.front())
        typed = "my second letter "
        for char in typed:
            screen.type(char)
            time.sleep(0.02)
        assert wait_for(lambda: path.read_text() == typed), path.read_text()
    finally:
        opening.join()
        second.kill()
        second.wait()
