"""Real desktop tests: real Notepad, real UI Automation, real PowerShell. Windows only."""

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

from panechorus.desktop import DesktopError, PointerOverride
from panechorus.desktop.windows import WindowsDesktop
from panechorus.overlay import Overlay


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
    return next(e for e in shot.elements if e.type in ("Edit", "Document"))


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
    pushed = []

    def push():
        point = wintypes.POINT(5, 5)
        deadline = time.monotonic() + 20
        while (point.x, point.y) == (5, 5) and time.monotonic() < deadline:
            time.sleep(0.01)
            user32.GetCursorPos(ctypes.byref(point))
        time.sleep(0.3)
        user32.mouse_event(0x0001, 150, 120, 0, 0)
        pushed.append(True)

    thread = threading.Thread(target=push)
    thread.start()
    index = editor(desktop, notepad).index
    with pytest.raises(PointerOverride):
        desktop.click("t", index, True, 28)
    thread.join()
    assert pushed
    assert "real mouse" in desktop.click("t", index, True, 28)  # works again once the mouse is let go


def test_keys_reach_the_right_window(desktop, notepad):
    desktop.write_text("t", editor(desktop, notepad).index, "remove me")
    desktop.press_keys(notepad.handle, "ctrl+a")
    desktop.press_keys(notepad.handle, "backspace")
    assert editor(desktop, notepad).value.strip() == ""


def test_powershell_output_errors_and_stop(desktop):
    assert desktop.run_powershell("Write-Output 'héllo'", "t") == "héllo"
    with pytest.raises(DesktopError, match="exit code"):
        desktop.run_powershell("exit 3", "t")
    threading.Timer(1.5, desktop.kill_commands, ["t"]).start()
    started = time.monotonic()
    with pytest.raises(DesktopError):
        desktop.run_powershell("Start-Sleep 30", "t")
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
        area = image.crop((400, 400, 520, 470))
        red = sum(1 for r, g, b in zip(*[iter(area.tobytes())] * 3) if r > 150 and g < 70 and b < 110)
        assert red > 200, "the labelled cursor is not visible"
        under = ctypes.windll.user32.WindowFromPoint(wintypes.POINT(445, 445))
        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(under), ctypes.byref(pid))
        assert pid.value != os.getpid(), "the cursor blocks clicks"
    finally:
        overlay.close()
