"""Real desktop tests on a Mac: TextEdit, Calculator, Finder and a user who works in a window of their own.

The program that runs them must be allowed to use other apps and to record the screen, as it is on the Macs of GitHub.
"""

import asyncio
import io
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter

import pytest

if sys.platform != "darwin":
    pytest.skip("needs a real Mac", allow_module_level=True)

import Quartz
from PIL import Image

from fakes import Script, step

from panechorus import card, companion, wallpaper
from panechorus.desktop import DesktopError, NeedsInput, PointerOverride, get_desktop
from panechorus.desktop import mac as mac_module
from panechorus.desktop import mac_system as mac
from panechorus.desktop.mac_keys import keys as held_keys
from panechorus.engine import Engine
from panechorus.overlay import create_overlay
from panechorus.overlay_mac import LEVEL
from panechorus.store import Store

if not (found := get_desktop()).available:
    assert not os.environ.get("PANECHORUS_MUST_HAVE_DESKTOP"), found.note
    pytest.skip(found.note, allow_module_level=True)

USER_APP = """
import os, sys, AppKit
path, title = sys.argv[1:3]
app = AppKit.NSApplication.sharedApplication(); app.setActivationPolicy_(0)
window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((560, 30), (420, 200)), 15, 2, False)
window.setTitle_(title)
field = AppKit.NSTextView.alloc().initWithFrame_(((0, 0), (420, 200)))
field.setAutomaticSpellingCorrectionEnabled_(False); field.setAutomaticTextReplacementEnabled_(False)
window.setContentView_(field); window.makeKeyAndOrderFront_(None); window.makeFirstResponder_(field); app.activateIgnoringOtherApps_(True)
def save(_timer):
    with open(path + "~", "w") as new: new.write(field.string())
    os.replace(path + "~", path)  # in one go, or whoever reads it just now finds it empty
AppKit.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.05, True, save); app.run()
"""


def wait_for(condition, seconds=8.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.03)
    return False


def quit_app(name):
    subprocess.run(["pkill", "-9", "-x", name], capture_output=True)
    wait_for(lambda: subprocess.run(["pgrep", "-x", name], capture_output=True).returncode)


@pytest.fixture(scope="session", autouse=True)
def plain_apps():
    """No question about iCloud, and no documents of the last time."""
    for words in (("com.apple.TextEdit", "NSShowAppCentricOpenPanelInsteadOfUntitledFile", "-bool", "false"), ("com.apple.TextEdit", "NSQuitAlwaysKeepsWindows", "-bool", "false"),
                  ("com.apple.TextEdit", "ApplePersistenceIgnoreState", "-bool", "true")):
        subprocess.run(["defaults", "write", *words], check=True)


@pytest.fixture
def desktop():
    yield get_desktop()
    for name in ("TextEdit", "Calculator"):
        quit_app(name)


@pytest.fixture
def notepad(desktop):
    return desktop.open_app("notepad")


def own_window(path, title="Letter by the user"):
    quiet = ("-ApplePersistenceIgnoreState", "YES")  # or macOS first asks about the last time, when it was killed
    return subprocess.Popen([sys.executable, "-c", USER_APP, str(path), title, *quiet])


def what_it_does(pid):
    """Where a program hangs."""
    return subprocess.run(["sample", str(pid), "1", "-mayDie"], capture_output=True, text=True, timeout=30).stdout[:5000]


@pytest.fixture
def user(desktop, tmp_path):
    """The user's own window, in front and with the keyboard."""
    path = tmp_path / "letter.txt"
    app = own_window(path)
    try:
        ready = wait_for(lambda: mac.front_app() == app.pid and path.exists(), 15)
        assert ready, (mac.front_app(), app.pid, path.exists(), desktop.windows(), what_it_does(app.pid))
        assert wait_for(lambda: any(w.title == "Letter by the user" for w in desktop.windows()))
        yield next(w for w in desktop.windows() if w.title == "Letter by the user"), path
    finally:
        app.kill()
        app.wait()


def editor(desktop, window, owner="t"):
    elements = desktop.snapshot(window.handle, owner).elements
    return next((e for e in elements if e.type == "Edit" and e.name == "Text Editor"), None) or pytest.fail(str(elements))


def element(desktop, window, name, owner="t"):
    elements = desktop.snapshot(window.handle, owner).elements
    return next((e for e in elements if e.name == name), None) or pytest.fail(f"No {name!r} in {[(e.type, e.name) for e in elements]}")


class Typing:
    """The user types with the real keyboard all the time. ``fronts`` counts who had the keyboard."""

    def __init__(self, pause=0.03):
        self.typed, self.on, self.pause, self.fronts = "", True, pause, Counter()
        self.hands = threading.Thread(target=self._work, daemon=True)
        self.hands.start()

    def _work(self):
        while self.on:
            for char in "my own words ":
                mac.type_text(char)
                self.typed += char
                self.fronts[mac.front_app()] += 1
                time.sleep(self.pause)

    def stop(self):
        self.on = False
        self.hands.join()
        time.sleep(0.5)
        return self.typed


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
    mac.move(5, 400)
    time.sleep(0.2)
    for name in ("7", "Multiply", "8", "Equals"):
        assert "not used" in desktop.click("t", element(desktop, calculator, name).index, False, 28)
    assert wait_for(lambda: any("56" == e.name for e in desktop.snapshot(calculator.handle, "t").elements)), desktop.snapshot(calculator.handle, "t").elements
    assert mac.pointer() == (5, 400) and desktop.user_window() in (0, user[0].handle) and mac_module._focus()[1] == user[0].handle


def test_entries_of_menus_work_without_opening_them(desktop, notepad, user):
    desktop.write_text("t", editor(desktop, notepad).index, "one line")
    before = {w.handle for w in desktop.windows()}
    desktop.click("t", element(desktop, notepad, "File > New").index, False, 28)
    assert wait_for(lambda: {w.handle for w in desktop.windows()} - before)
    time.sleep(0.5)
    assert mac_module._focus()[1] == user[0].handle


def test_user_can_take_the_mouse_back(desktop, notepad):
    time.sleep(1)
    mac.move(5, 400)
    index, over = editor(desktop, notepad).index, threading.Event()

    def push():
        wait_for(lambda: mac.pointer() != (5, 400), 20)
        while not over.wait(0.1):  # more than once, as a busy computer may be late
            x, y = mac.pointer()
            mac.move(x + 150, y + 120)

    thread = threading.Thread(target=push)
    thread.start()
    try:
        with pytest.raises(PointerOverride):
            desktop.click("t", index, True, 28)
    finally:
        over.set()
        thread.join()
    time.sleep(1)
    assert "real mouse" in desktop.click("t", index, True, 28)  # works again once the mouse is let go


def test_keys_reach_the_right_window_and_the_user_gets_the_focus_back(desktop, notepad, user):
    desktop.write_text("t", editor(desktop, notepad).index, "remove me")
    with pytest.raises(NeedsInput):
        desktop.press_keys(notepad.handle, "cmd+a")  # not without the user's permission
    time.sleep(1)
    desktop.press_keys(notepad.handle, "ctrl+a", borrow=True)  # as on other computers, which models like to say
    time.sleep(1)
    desktop.press_keys(notepad.handle, "backspace", borrow=True)
    assert wait_for(lambda: editor(desktop, notepad).value == "")
    assert wait_for(lambda: mac_module._focus()[1] == user[0].handle)


def test_the_real_keyboard_can_type_any_text(desktop, notepad):
    desktop._bring_to_front(notepad.handle)
    mac.put(desktop._control("t", editor(desktop, notepad).index)[1], "AXFocused", True)
    mac.type_text("Añb ✓\nC, 100%!")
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


def test_agents_cannot_see_or_use_panechorus(desktop, tmp_path):
    app = own_window(tmp_path / "x", "PaneChorus")
    try:
        assert wait_for(lambda: any(w["kCGWindowOwnerPID"] == app.pid for w in mac.window_list()), 15)
        handle = next(w["kCGWindowNumber"] for w in mac.window_list() if w["kCGWindowOwnerPID"] == app.pid)
        assert wait_for(lambda: desktop.windows() is not None and handle in desktop._frames)
        assert handle not in [w.handle for w in desktop.windows()]
        for use in (lambda: desktop.snapshot(handle, "t"), lambda: desktop.press_keys(handle, "enter", borrow=True), lambda: desktop.screenshot(handle)):
            with pytest.raises(DesktopError, match="not allowed"):
                use()
    finally:
        app.kill()
        app.wait()


def test_an_app_that_starts_slowly_gets_one_window(desktop, user):
    editors = lambda: {w.handle for w in desktop.windows() if w.process == "textedit"}  # noqa: E731
    subprocess.run(["pkill", "-x", "TextEdit"], check=False)
    assert wait_for(lambda: not mac.running(mac_module._bundle(mac_module.APPS["notepad"])) and not editors())

    stopped = []

    def slow_down():
        while not (pid := mac.running(mac_module._bundle(mac_module.APPS["notepad"]))):
            time.sleep(0.01)
        os.kill(pid, signal.SIGSTOP)
        stopped.append(pid)
        time.sleep(2.5)
        os.kill(pid, signal.SIGCONT)

    slow = threading.Thread(target=slow_down, daemon=True)
    slow.start()
    opened = desktop.open_app("notepad")
    slow.join(10)
    time.sleep(3)
    assert stopped and editors() == {opened.handle}


def test_only_listed_apps_and_local_folders_open(desktop):
    for bad in ("bash", "/bin/sh", "notepad; rm x", "Terminal"):
        with pytest.raises(DesktopError, match="allowed app list"):
            desktop.open_app(bad)
    for bad in ("file:///etc/passwd", "https://a.b/ --new"):
        with pytest.raises(DesktopError, match="Only plain"):
            desktop.open_url(bad)


def pixels(wanted, picture=None):
    with_all = Image.open(io.BytesIO(picture or get_desktop().screenshot(None, 4000)))
    return sum(1 for r, g, b in with_all.getdata() if all(abs(a - b) < 40 for a, b in zip((r, g, b), wanted)))


def test_cursor_is_drawn_but_lets_clicks_through(desktop, notepad):
    overlay, pink = create_overlay(), (255, 0, 255)
    try:
        area = editor(desktop, notepad).rect
        desktop._bring_to_front(notepad.handle)
        overlay.show("a", "Tester", "#ff00ff", area, window=notepad.handle)
        assert wait_for(lambda: pixels(pink) > 100)
        assert overlay.area and overlay.area[3] > 500
        front = mac_module._focus()
        time.sleep(1)
        desktop.click("t", editor(desktop, notepad).index, True, 28)
        assert mac_module._focus() == front and front[1] == notepad.handle
        subprocess.run(["osascript", "-e", 'tell application "System Events" to set visible of process "TextEdit" to false'], capture_output=True)
        assert wait_for(lambda: pixels(pink) == 0), "It stays although its window is gone"
    finally:
        overlay.close()


def pink_at(desktop):
    """The middle of what is pink on the screen."""
    picture = Image.open(io.BytesIO(desktop.screenshot(max_width=10_000))).convert("RGB")
    found = [(n % picture.width, n // picture.width) for n, (r, g, b) in enumerate(zip(*[iter(picture.tobytes())] * 3)) if r > 200 and g < 80 and b > 200]
    return tuple(sum(p[n] for p in found) / len(found) for n in (0, 1)) if len(found) > 100 else None


def move_window(desktop, handle, x, y):
    from ApplicationServices import AXValueCreate, kAXValueCGPointType

    assert mac.put(desktop._frames[handle][1], "AXPosition", AXValueCreate(kAXValueCGPointType, (x, y)))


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


@pytest.fixture
def press_as_the_user():
    """With the mouse of the test, which is another program than the service for the overlay only if it says so. It runs already, so a click comes at once."""
    source = "import Quartz as q, sys, time\nprint('ready', flush=True)\n" \
             "for line in sys.stdin:\n" \
             "    for kind in (q.kCGEventMouseMoved, q.kCGEventLeftMouseDown, q.kCGEventLeftMouseUp):\n" \
             "        q.CGEventPost(q.kCGHIDEventTap, q.CGEventCreateMouseEvent(None, kind, tuple(map(float, line.split())), 0)); time.sleep(0.05)\n" \
             "    print('done', flush=True)"
    hand = subprocess.Popen([sys.executable, "-c", source], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    assert hand.stdout.readline() == "ready\n"

    def press(x, y):
        hand.stdin.write(f"{x} {y}\n")
        assert hand.stdout.readline() == "done\n"
        time.sleep(0.3)

    yield press
    hand.stdin.close()
    hand.wait(5)


def covered(x, y, layer):
    """Whether a window of this layer is on the screen there."""
    windows = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)
    return any(w["kCGWindowLayer"] == layer and (box := mac.box_of(w))[0] <= x < box[2] and box[1] <= y < box[3] for w in windows)


def test_card_is_answered_without_taking_the_focus(desktop, notepad, press_as_the_user):
    overlay, answers = create_overlay(), []
    try:
        desktop._bring_to_front(notepad.handle)
        front = mac_module._focus()
        assert wait_for(lambda: overlay.area)
        overlay.ask(REQUEST, lambda *answer: answers.append(answer))
        _, _, right, bottom, scale = overlay.area
        fine = overlay.fine
        image, places = card.draw(REQUEST, scale * fine)
        left, top = right - image.width // fine - 16, bottom - image.height // fine - 16

        def spot(answer):
            box = places[answer]
            return left + (box[0] + box[2]) // 2 // fine, top + (box[1] + box[3]) // 2 // fine

        assert wait_for(lambda: covered(*spot("yes"), LEVEL + 1))  # else the click goes to the desktop, which brings the Finder to the front
        press_as_the_user(*spot("yes"))
        assert answers == []  # it appeared under the mouse just now
        time.sleep(1)
        assert desktop._at(*spot("yes")) == 0  # what an agent checks before it clicks
        mac.press_mouse(*spot("yes"))
        time.sleep(0.3)
        assert answers == []  # an agent cannot say yes to itself
        for answer in ("yes", "always", "no"):
            press_as_the_user(*spot(answer))
        assert answers == [("ok-1", "yes"), ("ok-1", "always"), ("ok-1", "no")]
        assert mac_module._focus() == front
        overlay.ask(None, print)
        time.sleep(0.3)
        press_as_the_user(*spot("yes"))
        assert len(answers) == 3
    finally:
        overlay.close()


def test_pet_follows_the_mouse_and_opens_its_card(desktop):
    overlay, answers = create_overlay(), []
    try:
        assert wait_for(lambda: overlay.area)
        mac.move(200, 200)
        overlay.ask({**REQUEST, "style": "pet"}, lambda *answer: answers.append(answer))
        time.sleep(0.5)
        mac.move(500, 400)
        time.sleep(1.5)
        scale = overlay.area[4]
        size = companion.draw("pet", "Tester", "#BE123C", scale, 0).size
        gap = round(34 * scale)
        mac.move(500 + gap + size[0] // 2, 400 + gap + size[1] // 2)
        ours = lambda: [w for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) if w["kCGWindowOwnerPID"] == overlay._program.pid]  # noqa: E731
        assert wait_for(lambda: len(ours()) == 2, 3), ours()  # the pet and its card
        mac.move(100, 700)
        assert wait_for(lambda: len(ours()) == 1, 5)
    finally:
        overlay.close()


def test_keys_that_waited_arrive_in_the_right_order(desktop, user):
    began = time.monotonic()
    done = threading.Event()

    def guard():
        held_keys.guard(1, mac.front_app(), False, 0, wait=True)
        while not done.wait(0.025):  # the keyboard is at the wrong window every now and then
            held_keys.guard(1, mac.front_app(), (time.monotonic() - began) % 0.05 < 0.025, 0)
        held_keys.done(1)

    threading.Thread(target=guard, daemon=True).start()
    time.sleep(1)
    typed = "the quick brown fox jumps over the lazy dog " * 8
    try:
        for letter in typed:
            mac.type_text(letter)  # one every 4 ms, so some come just when others go on
    finally:
        done.set()
    assert wait_for(lambda: user[1].read_text() == typed), user[1].read_text()


def test_the_stop_keys_work_everywhere(desktop, user):
    overlay, stopped = create_overlay(), []
    try:
        overlay.do = stopped.append
        assert wait_for(lambda: overlay.area)
        time.sleep(0.5)
        mac.keys(["control", "alt", "esc"])
        assert wait_for(lambda: stopped)
    finally:
        overlay.close()


def test_the_menu_at_the_top_of_the_screen(desktop):
    overlay, chosen = create_overlay(), []
    try:
        overlay.do = chosen.append
        overlay.state("Mochi has a question for you", True, True)
        assert wait_for(lambda: overlay.area)
        extras = lambda: mac.ask(mac.app(overlay._program.pid), "AXExtrasMenuBar")  # noqa: E731
        assert wait_for(extras)
        item = mac.children(extras())[0]
        mac.do(item, "AXPress")
        entries = lambda: {mac.ask(e, "AXTitle"): e for part in mac.children(item) for e in mac.children(part)}  # noqa: E731
        assert wait_for(lambda: "Stop all agents" in entries()), entries()
        assert {"Mochi has a question for you", "Resume all agents"} <= entries().keys()
        mac.do(entries()["Stop all agents"], "AXPress")
        assert wait_for(lambda: chosen == ["stop"]), chosen
    finally:
        overlay.close()


def test_agents_keep_working_behind_other_windows_and_minimized(desktop, notepad, user):
    mac.put(desktop._frames[notepad.handle][1], "AXMinimized", True)
    time.sleep(1.5)
    assert notepad.handle in [w.handle for w in desktop.windows()]
    desktop.write_text("t", editor(desktop, notepad).index, "written while minimized")
    assert editor(desktop, notepad).value == "written while minimized"
    assert mac.ask(desktop._frames[notepad.handle][1], "AXMinimized") and mac_module._focus()[1] == user[0].handle


def test_an_app_that_is_updated_while_it_runs_is_still_known(tmp_path):
    """Chrome does that by itself. Without this, no window of it was found any more until it was started again."""
    program = tmp_path / "Clock.app/Contents/MacOS/Clock"
    program.parent.mkdir(parents=True)
    shutil.copy("/bin/sleep", program)
    app = subprocess.Popen([str(program), "20"])
    try:
        assert wait_for(lambda: mac.running(str(tmp_path / "Clock.app")) == app.pid)
        for copy in ("Clock.bundle", "copy-of-Clock.app"):  # as Chrome does it
            (tmp_path / copy).mkdir()
            os.link(program, tmp_path / copy / "Clock")
            (tmp_path / copy / "Clock").read_bytes()
            assert mac.running(str(tmp_path / "Clock.app")) == app.pid
        program.unlink()
        shutil.copy("/bin/sleep", program)
        assert mac.running(str(tmp_path / "Clock.app")) == app.pid and mac.program(app.pid).endswith("/Clock.app/Contents/MacOS/Clock")
    finally:
        app.kill()
        app.wait()
    assert not mac.program(app.pid)


def test_the_user_works_in_another_window_of_the_same_app(desktop, notepad):
    """Both are TextEdit, which has only one keyboard for all its windows."""
    mine = desktop.open_app("notepad")
    desktop._bring_to_front(mine.handle)
    mac.put(desktop._control("u", editor(desktop, mine, "u").index)[1], "AXFocused", True)
    typing = Typing()
    try:
        for n in range(6):
            desktop.write_text("t", editor(desktop, notepad).index, f"line {n} by the agent")
            time.sleep(0.2)
        with pytest.raises(NeedsInput):
            desktop.press_keys(notepad.handle, "enter")
        assert not [e.name for e in desktop.snapshot(notepad.handle, "t").elements if e.type == "MenuItem"]  # they would work on the user's window
    finally:
        typed = typing.stop()
    # TextEdit makes the first letter a capital by itself.
    assert editor(desktop, mine).value.lower() == typed and editor(desktop, notepad).value == "line 5 by the agent"
    assert mac_module._focus()[1] == mine.handle


def test_no_letter_is_lost_while_apps_open(desktop, user):
    window, letter = user
    typing = Typing(0.01)
    try:
        for app in ("notepad", "calculator", "notepad", "explorer", "settings"):
            desktop.open_app(app)
    finally:
        typed = typing.stop()
    assert len(typed) > 60 and wait_for(lambda: letter.read_text() == typed), (letter.read_text(), typed, typing.fronts)
    assert mac_module._focus()[1] == window.handle


def test_the_finder_shows_a_folder(desktop, user, tmp_path):
    (tmp_path / "things").mkdir()
    (tmp_path / "things" / "cake.txt").write_text("x")
    window = desktop.open_app("explorer", str(tmp_path / "things"))
    assert window.process == "finder" and window.title == "things"
    assert wait_for(lambda: any("cake.txt" in e.name for e in desktop.snapshot(window.handle, "t").elements)), desktop.snapshot(window.handle, "t").elements
    assert mac_module._focus()[1] == user[0].handle


def agents(engine, *names):
    base = engine.store.agents[0]
    engine.store.data["agents"] = [{**base, "id": f"agent-{n}", "name": n, "shortTag": n, "lastStatus": "ready"} for n in names]


def test_the_user_and_two_agents_work_at_the_same_time(desktop, user, tmp_path):
    window, letter = user
    mac.move(700, 100)
    overlay = create_overlay()
    engine = Engine(Store(tmp_path / "home"), desktop, overlay)
    engine.ask = Script(
        agent_a=[step("open_app", "notepad"), step("write_text", element=1, text="written by a"), step("finish")],
        agent_b=[step("open_app", "calculator"), step("wait"), step("finish")],
    )
    agents(engine, "a", "b")

    async def work():
        tasks = [engine.start_task("agent-a", "Write in the editor", "co_work"), engine.start_task("agent-b", "Open the calculator", "co_work")]
        for _ in range(900):
            if not engine.running():
                break
            await asyncio.sleep(0.05)
        await engine.close()
        return tasks

    typing = Typing()
    try:
        first, second = asyncio.run(work())
    finally:
        typed = typing.stop()
        overlay.close()
    detail = [(t.status, t.summary, [(s["title"], s["result"]) for s in t.steps]) for t in (first, second)]
    assert first.status == second.status == "completed", detail
    assert editor(desktop, first.window).value == "written by a"
    assert wait_for(lambda: letter.read_text() == typed), (letter.read_text(), typed, typing.fronts)
    assert mac_module._focus()[1] == window.handle and mac.pointer() == (700, 100)


def test_the_wallpaper_changes_and_comes_back(tmp_path):
    before, new = wallpaper.current(), tmp_path / "green.png"
    Image.new("RGB", (640, 480), "#22aa44").save(new)
    try:
        wallpaper.change(new)
        assert wait_for(lambda: wallpaper.current() == str(new)), wallpaper.current()
    finally:
        if before and os.path.isfile(before):
            wallpaper.change(type(new)(before))


def test_memory_check_answers(desktop):
    assert desktop.low_memory() is False
