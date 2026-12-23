"""Real desktop tests: real Notepad, real UI Automation, real PowerShell. Windows only."""

import asyncio
import gc
import io
import os
import subprocess
import sys
import threading
import time

import pytest

if sys.platform != "win32":
    pytest.skip("needs a real Windows desktop", allow_module_level=True)

import ctypes
from ctypes import wintypes

from PIL import Image

from fakes import Script, step
from panechorus.desktop import DesktopError, NeedsInput, NotAnswering, PointerOverride
from panechorus.desktop import windows as windows_module
from panechorus.desktop.windows import WindowsDesktop
from panechorus.engine import Engine
from panechorus import card
from panechorus.overlay import Overlay
from panechorus.store import Store


@pytest.fixture
def desktop():
    return WindowsDesktop()


@pytest.fixture
def notepad(desktop):
    window = desktop.open_app("notepad")
    yield window
    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(window.handle), ctypes.byref(pid))
    subprocess.run(["taskkill", "/F", "/PID", str(pid.value)], capture_output=True, check=False)


def editor(desktop, window, owner="t"):
    shot = desktop.snapshot(window.handle, owner)
    found = next((e for e in shot.elements if e.type in ("Edit", "Document")), None)
    assert found, f"No text field. PaneChorus sees {[(e.type, e.name) for e in shot.elements]}. Windows has {tree(window.handle)}"
    return found


def tree(handle):
    """What Windows tells about a window, for when a test fails."""
    from panechorus.desktop import windows

    lines, stack = [f"cloaked {windows._cloaked(handle)}"], [windows.auto.ControlFromHandle(handle)]
    while stack and len(lines) < 40:
        control = stack.pop()
        try:
            lines.append(f"{control.ControlTypeName} {control.ClassName} {control.Name!r} off screen: {control.IsOffscreen}")
            stack.extend(control.GetChildren())
        except Exception as exc:
            lines.append(repr(exc))
    return lines


def test_writes_into_real_notepad_and_reads_it_back(desktop, notepad):
    text = "Hello from PaneChorus\nSecond line: ünïcode {braces} 100%"
    result = desktop.write_text("t", editor(desktop, notepad).index, text)
    assert "read them back" in result
    assert editor(desktop, notepad).value.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n") == text


def test_two_notepads_stay_separate(desktop, notepad):
    other = desktop.open_app("notepad")
    assert other.handle != notepad.handle
    desktop.write_text("a", editor(desktop, notepad, "a").index, "first")
    desktop.write_text("b", editor(desktop, other, "b").index, "second")
    assert editor(desktop, notepad).value.strip() == "first"
    assert editor(desktop, other).value.strip() == "second"
    subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True, check=False)


def test_background_writing_leaves_the_mouse_alone(desktop, notepad):
    ctypes.windll.user32.SetCursorPos(5, 5)
    desktop.write_text("t", editor(desktop, notepad).index, "quiet")
    point = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    assert (point.x, point.y) == (5, 5)


def test_user_can_take_the_mouse_back(desktop, notepad):
    user32 = ctypes.windll.user32
    user32.SetCursorPos(5, 5)
    pushed, over = [], threading.Event()

    def push():
        point = wintypes.POINT(5, 5)
        deadline = time.monotonic() + 20
        while (point.x, point.y) == (5, 5) and time.monotonic() < deadline:
            time.sleep(0.01)
            user32.GetCursorPos(ctypes.byref(point))
        while not over.wait(0.1) and time.monotonic() < deadline:  # more than once, as a busy PC may be late
            user32.mouse_event(0x0001, 150, 120, 0, 0)
            pushed.append(True)

    thread = threading.Thread(target=push)
    thread.start()
    index = editor(desktop, notepad).index
    try:
        with pytest.raises(PointerOverride):
            desktop.click("t", index, True, 28)
    finally:
        over.set()
        thread.join()
    assert pushed
    assert "real mouse" in desktop.click("t", index, True, 28)  # works again once the mouse is let go


def test_keys_reach_the_right_window(desktop, notepad):
    desktop.write_text("t", editor(desktop, notepad).index, "remove me")
    with pytest.raises(NeedsInput):
        desktop.press_keys(notepad.handle, "ctrl+a")  # not without the user's permission
    desktop.press_keys(notepad.handle, "ctrl+a", borrow=True)
    desktop.press_keys(notepad.handle, "backspace", borrow=True)
    assert editor(desktop, notepad).value.strip() == ""


def test_powershell_output_errors_and_stop(desktop):
    assert desktop.run_command("Write-Output 'héllo'", "t") == "héllo"
    with pytest.raises(DesktopError, match="exit code"):
        desktop.run_command("exit 3", "t")
    threading.Timer(1.5, desktop.kill_commands, ["t"]).start()
    started = time.monotonic()
    with pytest.raises(DesktopError):
        desktop.run_command("Start-Sleep 30", "t")
    assert time.monotonic() - started < 15


def test_agents_cannot_see_or_use_panechorus(desktop):
    code = "import tkinter as t; r=t.Tk(); r.title('PaneChorus'); r.geometry('300x200'); r.after(15000,r.destroy); r.mainloop()"
    process = subprocess.Popen([sys.executable, "-c", code])
    try:
        find = ctypes.windll.user32.FindWindowW
        find.restype = wintypes.HWND
        for _ in range(100):
            handle = find(None, "PaneChorus")
            if handle:
                break
            time.sleep(0.1)
        assert handle
        assert all(w.handle != handle for w in desktop.windows())
        with pytest.raises(DesktopError, match="not allowed"):
            desktop.snapshot(handle, "t")
        with pytest.raises(DesktopError, match="not allowed"):
            desktop.press_keys(handle, "enter")
    finally:
        process.kill()


def test_only_listed_apps_and_local_folders_open(desktop, tmp_path):
    with pytest.raises(DesktopError, match="allowed app list"):
        desktop.open_app("cmd")
    with pytest.raises(DesktopError, match="not a local folder"):
        desktop.open_app("explorer", r"\\server\share")
    with pytest.raises(DesktopError):
        desktop.open_url("file:///C:/Windows/system32/calc.exe")
    assert desktop.windows() is not None


def test_cursor_is_drawn_but_lets_clicks_through(desktop):
    overlay = Overlay()
    try:
        overlay.show("a", "Tester", "#BE123C", (400, 400, 420, 420))
        time.sleep(1.5)
        image = Image.open(io.BytesIO(desktop.screenshot(max_width=10_000))).convert("RGB")
        area = image.crop((390, 390, 520, 500))
        red = sum(1 for r, g, b in zip(*[iter(area.tobytes())] * 3) if r > 150 and g < 70 and b < 110)
        assert red > 200, "the labelled cursor is not visible"
        under = ctypes.windll.user32.WindowFromPoint(wintypes.POINT(445, 445))
        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(under), ctypes.byref(pid))
        assert pid.value != os.getpid(), "the cursor blocks clicks"
    finally:
        overlay.close()


def wait_for(condition, seconds=8.0):
    end = time.monotonic() + seconds
    while not (found := condition()) and time.monotonic() < end:
        time.sleep(0.05)
    return found


def pink_at(desktop):
    """The middle of what is pink on the screen."""
    picture = Image.open(io.BytesIO(desktop.screenshot(max_width=10_000))).convert("RGB")
    found = [(n % picture.width, n // picture.width) for n, (r, g, b) in enumerate(zip(*[iter(picture.tobytes())] * 3)) if r > 200 and g < 80 and b > 200]
    return tuple(sum(p[n] for p in found) / len(found) for n in (0, 1)) if len(found) > 100 else None


def move_window(desktop, handle, x, y):
    ctypes.windll.user32.SetWindowPos(wintypes.HWND(handle), 0, x, y, 0, 0, 0x0015)  # neither its size nor its order


def test_a_pointer_goes_along_when_its_window_is_moved(desktop, notepad):
    """People move windows while an agent thinks, and an app can open somewhere else than it first says."""
    overlay = Overlay()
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


def test_card_is_answered_without_taking_the_focus():
    user32 = ctypes.windll.user32
    overlay, answers = Overlay(), []
    try:
        front = user32.GetForegroundWindow()
        overlay.ask(REQUEST, lambda *answer: answers.append(answer))
        width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        scale = card.scale_for(height)
        image, places = card.draw(REQUEST, scale)
        left, top = width - image.width - 16, height - image.height - round(64 * scale)

        def press(answer):
            box = places[answer]
            user32.SetCursorPos(left + (box[0] + box[2]) // 2, top + (box[1] + box[3]) // 2)
            time.sleep(0.05)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.3)

        time.sleep(0.4)
        press("yes")
        assert answers == []  # it appeared under the mouse just now
        time.sleep(1.2)
        for answer in ("yes", "always", "no"):
            press(answer)
        assert answers == [("ok-1", "yes"), ("ok-1", "always"), ("ok-1", "no")]
        assert user32.GetForegroundWindow() == front
    finally:
        overlay.close()


@pytest.mark.parametrize("style", ["pet", "pointer"])
def test_pet_follows_the_mouse_lets_clicks_through_and_opens_its_card(style):
    user32 = ctypes.windll.user32
    overlay, answers = Overlay(), []

    def wait_for(condition, seconds):
        end = time.monotonic() + seconds
        while not condition() and time.monotonic() < end:
            time.sleep(0.05)
        return condition()

    try:
        front = user32.GetForegroundWindow()
        user32.SetCursorPos(200, 200)
        overlay.ask({**REQUEST, "style": style}, lambda *answer: answers.append(answer))
        time.sleep(0.8)
        user32.SetCursorPos(500, 350)
        time.sleep(1.5)
        friend = overlay._follower
        assert 500 < friend.box[0] < 600 and 350 < friend.box[1] < 450
        x, y = (friend.box[0] + friend.box[2]) // 2, (friend.box[1] + friend.box[3]) // 2
        user32.SetCursorPos(x, y)
        parent = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)
        title = ctypes.create_unicode_buffer(80)
        user32.GetWindowTextW(parent, title, 80)
        assert "PaneChorus" not in title.value and "tk" != title.value  # a click goes to what is behind it
        assert wait_for(lambda: overlay._card and friend.card, 3)
        place = card.draw(REQUEST, friend.scale)[1]["yes"]
        time.sleep(1.3)
        user32.SetCursorPos(friend.card[0] + (place[0] + place[2]) // 2, friend.card[1] + (place[1] + place[3]) // 2)
        time.sleep(0.05)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        assert wait_for(lambda: answers == [("ok-1", "yes")], 2)
        user32.SetCursorPos(30, 700)
        assert wait_for(lambda: not overlay._card, 4)  # it closes again and comes along
        assert wait_for(lambda: friend.box[0] < 200, 3)
        assert user32.GetForegroundWindow() == front
    finally:
        overlay.close()


USERS_WINDOW = """
import os, sys, tkinter as tk
root = tk.Tk(); root.title("My own work"); root.geometry("500x300+20+420")
root.attributes("-topmost", True); root.after(4000, lambda: root.attributes("-topmost", False))  # not behind a console
box = tk.Text(root); box.pack(); box.focus_force()
def save():
    root.after(50, save)
    with open(sys.argv[1] + "~", "w") as new: new.write(box.get("1.0", "end-1c"))
    try: os.replace(sys.argv[1] + "~", sys.argv[1])  # in one go, or whoever reads it just now finds it empty
    except PermissionError: pass  # somebody reads it, so next time
save(); root.mainloop()
"""


@pytest.mark.parametrize("wait", [0, 0.15, 0.4])
def test_the_user_starts_a_task_and_goes_on_in_another_window(desktop, tmp_path, wait):
    """Start is pressed in PaneChorus, and while the app of the agent still opens, the user clicks into their own window and types."""
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = user32.FindWindowW.restype = wintypes.HWND
    saved = tmp_path / "typed.txt"
    own_app = 'import tkinter as tk; r = tk.Tk(); r.title("PaneChorus test"); r.geometry("300x150+900+20"); r.attributes("-topmost", True); r.focus_force(); r.mainloop()'
    mine = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(saved)])
    apps = [mine]

    def click(x, y):
        user32.SetCursorPos(x, y)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(0x0004, 0, 0, 0, 0)

    def front_is(title, seconds=8.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if int(user32.GetForegroundWindow() or 0) == int(user32.FindWindowW(None, title) or -1):
                return True
            time.sleep(0.02)
        return False

    try:
        for _ in range(100):
            if saved.exists():
                break
            time.sleep(0.1)
        apps.append(subprocess.Popen([sys.executable, "-c", own_app]))
        for _ in range(100):
            if user32.FindWindowW(None, "PaneChorus test"):
                break
            time.sleep(0.1)
        time.sleep(0.5)
        click(1000, 100)
        assert front_is("PaneChorus test")
        opening = threading.Thread(target=desktop.open_app, args=("notepad",))
        opening.start()
        time.sleep(wait)
        click(200, 600)
        assert front_is("My own work")
        typed = "my words stay mine while the app opens "
        for letter in typed:
            key = 0x20 if letter == " " else ord(letter.upper())
            user32.keybd_event(key, 0, 0, 0)
            user32.keybd_event(key, 0, 2, 0)
            time.sleep(0.04)
        opening.join()
        time.sleep(0.5)
        assert front_is("My own work", 0.1)
        assert len(saved.read_text()) >= len(typed) - 2, saved.read_text()
    finally:
        for app in apps:
            app.kill()


def test_the_user_and_two_agents_work_at_the_same_time(desktop, tmp_path):
    """Real keys and mouse moves from a "user", while two agents open and fill their own windows."""
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    saved = tmp_path / "typed.txt"
    process = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(saved)])
    engine = Engine(Store(tmp_path / "home"), desktop, Overlay(), Script(
        agent_a=[*[step("open_app", "notepad"), step("open_app", "paint")] * 2, step("open_app", "notepad"), step("write_text", element=1, text="from agent A"), step("write_text", element=1, text="from agent A again")],
        agent_b=[*[step("open_app", "calculator"), step("open_app", "notepad")] * 2, step("open_app", "notepad"), step("write_text", element=1, text="from agent B"), step("write_text", element=1, text="from agent B again")],
    ))
    engine.shortcuts = False  # every step is scripted here
    base = engine.store.agents[0]
    engine.store.data["agents"] = [{**base, "id": f"agent-{x}", "name": x, "shortTag": x, "lastStatus": "ready"} for x in "ab"]
    typed, moved, stolen, running = [], [], [], threading.Event()
    running.set()

    def user():
        mine = int(user32.GetForegroundWindow() or 0)
        at = before = (200, 600)
        user32.SetCursorPos(*at)
        for number in range(2000):
            if not running.is_set():
                return
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            if (point.x, point.y) != at:
                time.sleep(0.005)
                again = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(again))
                # Not just an old reading: a busy Windows can still be at the user's own last step.
                if (again.x, again.y) not in (at, before):
                    moved.append((number, at, (point.x, point.y), (again.x, again.y)))
            front = int(user32.GetForegroundWindow() or 0)
            if front != mine:
                title, kind = ctypes.create_unicode_buffer(80), ctypes.create_unicode_buffer(80)
                user32.GetWindowTextW(wintypes.HWND(front), title, 80)
                user32.GetClassNameW(wintypes.HWND(front), kind, 80)
                stolen.append((number, title.value, kind.value))
            to = (200 + number % 40, 600 + number % 25)
            if user32.SetCursorPos(*to):  # Windows can refuse; then the pointer rightly stays where it was
                at, before = to, at
            letter = "the user keeps typing "[number % 22]
            key = 0x20 if letter == " " else ord(letter.upper())
            user32.keybd_event(key, 0, 0, 0)
            user32.keybd_event(key, 0, 2, 0)
            typed.append(letter)
            time.sleep(0.03)

    async def work():
        tasks = [engine.start_task(f"agent-{x}", "Write", "co_work") for x in "ab"]
        both = False
        for _ in range(1200):
            both |= len(engine.running()) == 2
            if not engine.running():
                break
            await asyncio.sleep(0.05)
        texts = [editor(desktop, t.window, t.id).value.strip() for t in tasks]
        await engine.close()
        return tasks, both, texts

    try:
        for _ in range(100):
            if saved.exists():
                break
            time.sleep(0.1)
        time.sleep(1)
        user32.SetCursorPos(200, 600)  # the user clicks into their own window
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.5)
        hands = threading.Thread(target=user)
        hands.start()
        time.sleep(0.5)
        try:
            tasks, both, texts = asyncio.run(work())
            time.sleep(0.5)
        finally:
            running.clear()
            hands.join()
        time.sleep(0.5)
        assert [t.status for t in tasks] == ["completed"] * 2, [t.steps for t in tasks]
        assert both and texts == ["from agent A again", "from agent B again"]
        assert not moved, f"the mouse was moved: {moved[:3]}"
        assert not stolen, f"another window was in front {len(stolen)} times: {stolen[:6]}"
        assert saved.read_text() == "".join(typed)
    finally:
        process.kill()
        for app in ("notepad.exe", "mspaint.exe", "win32calc.exe", "CalculatorApp.exe"):
            subprocess.run(["taskkill", "/F", "/IM", app], capture_output=True, check=False)


def test_writing_does_not_activate_the_field_and_counts_as_a_change(desktop, notepad):
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    front, seen, done = user32.GetForegroundWindow(), [], threading.Event()

    def watch():
        while not done.is_set():
            seen.append(user32.GetForegroundWindow())
            time.sleep(0.001)

    watcher = threading.Thread(target=watch)
    field = editor(desktop, notepad)
    watcher.start()
    desktop.write_text("t", field.index, "one\ntwo")
    done.set()
    watcher.join()
    assert set(seen) == {front}
    assert editor(desktop, notepad).value.strip().splitlines() == ["one", "two"]
    changed = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def child(inner, _):
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(inner), name, 64)
        if "edit" in name.value.lower():
            changed.append(user32.SendMessageW(wintypes.HWND(inner), 0x00B8, 0, 0))  # EM_GETMODIFY
        return True

    user32.EnumChildWindows(wintypes.HWND(notepad.handle), child, 0)
    assert any(changed)  # so Notepad asks before closing


def test_a_closed_overlay_holds_nobody_up():
    overlay = Overlay()
    overlay.show("a", "Tester", "#BE123C", (400, 400, 420, 420))
    time.sleep(1)
    assert len(overlay._cursors["a"]["photos"]) > 2
    overlay.hide("a")
    assert wait_for(lambda: not overlay._cursors, 5)
    overlay.close()
    began = time.monotonic()
    gc.collect()  # Python does this by itself, on any thread, also on the one that gives the user the keyboard back
    assert time.monotonic() - began < 0.9


def test_agents_keep_working_behind_other_windows_and_minimized(desktop, notepad):
    user32 = ctypes.windll.user32
    user32.ShowWindow(wintypes.HWND(notepad.handle), 7)  # minimized, without changing what is in front
    time.sleep(0.5)
    assert user32.IsIconic(wintypes.HWND(notepad.handle))
    desktop.write_text("t", editor(desktop, notepad).index, "written while minimized")
    assert editor(desktop, notepad).value.strip() == "written while minimized"
    assert user32.IsIconic(wintypes.HWND(notepad.handle))  # and it did not pop up


def test_cursor_stays_away_from_windows_in_front_of_its_own(desktop, notepad):
    user32 = ctypes.windll.user32
    user32.SetWindowPos(wintypes.HWND(notepad.handle), 0, 300, 300, 500, 400, 0x0010)
    time.sleep(0.3)
    assert Overlay._can_be_seen(notepad.handle, (500, 500))
    front = desktop.open_app("paint")
    try:
        user32.SetWindowPos(wintypes.HWND(front.handle), 0, 250, 250, 700, 600, 0)
        time.sleep(0.5)
        assert not Overlay._can_be_seen(notepad.handle, (500, 500))
        user32.ShowWindow(wintypes.HWND(front.handle), 7)
        user32.ShowWindow(wintypes.HWND(notepad.handle), 7)
        assert not Overlay._can_be_seen(notepad.handle, (500, 500))
    finally:
        subprocess.run(["taskkill", "/F", "/IM", "mspaint.exe"], capture_output=True, check=False)


def shown_by_windows(title):
    """Is there a window with this title that Windows really displays? Returns (shown, everything found with that title)."""
    user32, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        text, kind, cloaked = ctypes.create_unicode_buffer(60), ctypes.create_unicode_buffer(60), wintypes.DWORD()
        user32.GetWindowTextW(wintypes.HWND(handle), text, 60)
        if text.value == title:
            user32.GetClassNameW(wintypes.HWND(handle), kind, 60)
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), 14, ctypes.byref(cloaked), 4)
            found.append((kind.value, cloaked.value, user32.IsWindowVisible(wintypes.HWND(handle))))
        return True

    user32.EnumWindows(visit, 0)
    return any(kind == "ApplicationFrameWindow" and not cloaked and visible for kind, cloaked, visible in found), found


def close_settings():
    subprocess.run(["taskkill", "/F", "/IM", "SystemSettings.exe"], capture_output=True, check=False)
    time.sleep(1)


def test_settings_opens_and_the_user_gets_the_focus_back(desktop, tmp_path):
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND

    def front():
        title = ctypes.create_unicode_buffer(80)
        user32.GetWindowTextW(wintypes.HWND(user32.GetForegroundWindow()), title, 80)
        return title.value

    process = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(tmp_path / "typed.txt")])
    try:
        deadline = time.monotonic() + 15
        while front() != "My own work" and time.monotonic() < deadline:
            user32.SetCursorPos(200, 600)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.5)
        assert front() == "My own work"
        assert desktop.open_app("settings").process == "systemsettings.exe"
        time.sleep(1)
        assert shown_by_windows("Settings")[0], shown_by_windows("Settings")
        assert front() == "My own work"
    finally:
        process.kill()
        close_settings()


ONE_WINDOW_APP = "import tkinter as tk; root = tk.Tk(); root.title('One window only'); root.geometry('300x200+700+100'); root.mainloop()"


def test_a_window_that_comes_too_late_does_not_get_the_keyboard(desktop, tmp_path, monkeypatch):
    mine = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(tmp_path / "typed.txt")])
    slow = "import time, tkinter as tk; time.sleep(4); root = tk.Tk(); root.title('Slow app'); root.geometry('300x200+700+100'); root.after(9000, root.destroy); root.focus_force(); root.mainloop()"
    monkeypatch.setitem(windows_module.APPS, "paint", ([sys.executable, "-c", slow], {os.path.basename(sys.executable).lower()}))
    monkeypatch.setattr(windows_module, "PATIENCE", (1, 1))
    monkeypatch.setattr(desktop, "_already_open", lambda processes, agents: None)  # the user's window is a Python one as well
    user32 = ctypes.windll.user32
    user32.FindWindowW.restype = wintypes.HWND
    try:
        until = time.monotonic() + 15
        while windows_module._front() != int(user32.FindWindowW(None, "My own work") or -1) and time.monotonic() < until:
            time.sleep(0.05)
        time.sleep(0.5)
        users = windows_module._front()
        assert users == int(user32.FindWindowW(None, "My own work") or -1)
        with pytest.raises(DesktopError, match="in time"):
            desktop.open_app("paint")
        fronts, seen, until = [], 0.0, time.monotonic() + 15
        while time.monotonic() < until and not (seen and time.monotonic() > seen + 1.5):
            if not seen and user32.FindWindowW(None, "Slow app"):
                seen = time.monotonic()
            fronts.append(windows_module._front() == users)
            time.sleep(0.02)
        assert seen and all(fronts[-20:]) and fronts.count(False) <= 10, (seen, fronts.count(False), len(fronts))
    finally:
        mine.kill()
        until = time.monotonic() + 15
        while time.monotonic() < until and (user32.FindWindowW(None, "Slow app") or user32.FindWindowW(None, "My own work") or any(t.name == "late window" for t in threading.enumerate())):
            if left := user32.FindWindowW(None, "Slow app"):
                user32.PostMessageW(wintypes.HWND(left), 0x0010, 0, 0)  # close it, the next test takes a window of the same program
            time.sleep(0.1)


def test_two_agents_take_turns_with_an_app_that_has_one_window(desktop, tmp_path, monkeypatch):
    host = os.path.basename(sys.executable).lower()
    monkeypatch.setitem(windows_module.APPS, "settings", ([sys.executable, "-c", ONE_WINDOW_APP], {host}))
    engine = Engine(Store(tmp_path / "home"), desktop, Overlay(), Script(
        agent_a=[step("open_app", "settings"), *[step("run_command", f"Get-Date -Day {n}") for n in range(1, 8)]],
        agent_b=[step("open_app", "settings")],
    ))
    engine.shortcuts = False  # every step is scripted here
    engine.store.data["settings"]["byHand"] = False  # or the first agent is done before the second one asks for the window
    base = engine.store.agents[0]
    engine.store.data["agents"] = [{**base, "id": f"agent-{x}", "name": x, "shortTag": x, "lastStatus": "ready"} for x in "ab"]

    async def work():
        first = engine.start_task("agent-a", "x")
        while first.window is None and first in engine.running():
            await asyncio.sleep(0.05)
        second = engine.start_task("agent-b", "y")
        waited = False
        for _ in range(1200):
            waited |= second.status == "waiting"
            if not engine.running():
                break
            await asyncio.sleep(0.05)
        said = [(m["senderName"], m["to"]) for m in engine.store.data["messages"]]
        await engine.close()
        return first, second, waited, said

    first, second, waited, said = asyncio.run(work())
    detail = [(t.status, t.window, [(s["title"], s["result"]) for s in t.steps]) for t in (first, second)]
    try:
        assert waited and first.status == second.status == "completed", detail
        assert first.window.title == "One window only" and first.window.handle == second.window.handle, detail
        assert said == [("b", "a"), ("a", "b")]
    finally:
        pid = wintypes.DWORD()
        if first.window:
            ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(first.window.handle), ctypes.byref(pid))
            subprocess.run(["taskkill", "/F", "/PID", str(pid.value)], capture_output=True, check=False)


def test_a_window_that_does_not_answer_is_not_an_empty_one(desktop, notepad, monkeypatch):
    real, looks = windows_module.auto.ControlFromHandle, []

    class Silent:
        NativeWindowHandle = 0

        @property
        def ControlTypeName(self):
            raise OSError("the server is busy")

    monkeypatch.setattr(windows_module.auto, "ControlFromHandle", lambda handle: looks.append(handle) or (Silent() if len(looks) < 3 else real(handle)))
    assert any(e.type in ("Edit", "Document") for e in desktop.snapshot(notepad.handle, "t").elements)
    monkeypatch.setattr(windows_module.auto, "ControlFromHandle", lambda handle: Silent())
    with pytest.raises(NotAnswering, match="busy"):
        desktop.snapshot(notepad.handle, "t")


def test_two_agents_write_in_the_same_document_together(desktop, notepad, tmp_path):
    engine = Engine(Store(tmp_path / "home"), desktop, Overlay(), Script())
    desktop.windows = lambda: [desktop._window(notepad.handle)]  # so that its number is known
    desktop.user_window = lambda: 0
    engine.ask = Script(
        agent_a=[step("focus_window", "w1"), step("write_text", element=1, text="from a"), *[step("run_command", f"Get-Date -Day {n}") for n in range(1, 6)]],
        agent_b=[step("focus_window", "w1"), step("write_text", element=1, text="from b")],
    )
    base = engine.store.agents[0]
    engine.store.data["agents"] = [{**base, "id": f"agent-{x}", "name": x, "shortTag": x, "lastStatus": "ready"} for x in "ab"]

    async def work():
        first = engine.start_task("agent-a", "x", "co_work")
        while not (first.window and first.snapshot) and first in engine.running():
            await asyncio.sleep(0.02)
        second, together = engine.start_task("agent-b", "y", "co_work"), False
        for _ in range(1200):
            together |= first in engine.running() and bool(second.window)
            if not engine.running():
                break
            await asyncio.sleep(0.02)
        await engine.close()
        return first, second, together

    first, second, together = asyncio.run(work())
    detail = [(t.status, t.summary, t.window, [(s["title"], s["result"]) for s in t.steps]) for t in (first, second)]
    assert together and first.status == second.status == "completed", detail
    text = next(e.value for e in desktop.snapshot(notepad.handle, "check").elements if e.type in ("Edit", "Document"))
    assert sorted(text.split()) == ["a", "b", "from", "from"], (text, detail)


def test_memory_check_answers(desktop):
    assert desktop.low_memory() is False


def test_an_agents_window_works_on_a_desktop_of_its_own(desktop, notepad):
    rooms = desktop.rooms
    if not rooms:
        shell = subprocess.run(["tasklist", "/FI", "IMAGENAME eq explorer.exe"], capture_output=True, text=True).stdout
        pytest.fail(f"No desktops: {desktop.no_rooms}. Explorer: {shell}")
    switcher, front = rooms._switcher, desktop.user_window()
    home, there = switcher.here(), notepad.handle
    try:
        rooms.put(there, "agent-a", "Mochi")
        assert switcher.here() == home and rooms.has(there) == "agent-a"
        assert there in [w.handle for w in desktop.windows()]  # its agent still finds it
        desktop.write_text("t", editor(desktop, notepad).index, "from another desktop")
        assert editor(desktop, notepad).value.strip() == "from another desktop" and switcher.here() == home
        with pytest.raises(DesktopError, match="not visible"):
            desktop.screenshot(there)
        rooms.visit("agent-a")
        assert switcher.here() == switcher.of(there)
        rooms.visit("")
        assert switcher.here() == home and rooms.keys() == ["agent-a"]
    finally:
        rooms.bring(there)
        rooms.tidy()
    assert not rooms.keys() and not switcher.exists(rooms._made.get("agent-a", "gone")), front
