"""The scenes of ``linux_demo.py`` on a real Mac.

Here the user's part is played with events of the keyboard and mouse, and what
TextEdit contains is read by a small program of its own through macOS, not
through PaneChorus. Run it as in .github/workflows/mac-demo.yml.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import Quartz
from ApplicationServices import (
    AXUIElementCopyAttributeValue,
    AXUIElementCreateApplication,
    AXUIElementSetAttributeValue,
    AXValueCreate,
    kAXValueCGPointType,
    kAXValueCGSizeType,
)

import linux_demo
from linux_demo import wait_for

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
KEYS = {"a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "o": 31, "u": 32,
        "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46, ".": 47, " ": 49}

WINDOW = """
import os, sys, AppKit
app = AppKit.NSApplication.sharedApplication()
def window(title, box, style, level, background, size):
    made = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(box, style, 2, False)
    made.setTitle_(title); made.setLevel_(level); made.setBackgroundColor_(background)
    text = AppKit.NSTextView.alloc().initWithFrame_(((0, 0), box[1])); text.setFont_(AppKit.NSFont.boldSystemFontOfSize_(size) if style == 0 else AppKit.NSFont.systemFontOfSize_(size))
    text.setTextContainerInset_((20, 14)); text.setBackgroundColor_(background); made.setContentView_(text)
    return made, text
wide, high = AppKit.NSScreen.screens()[0].frame().size
def every(seconds, work): AppKit.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(seconds, True, lambda _timer: work())
"""
CAPTION = WINDOW + """
app.setActivationPolicy_(1)
made, text = window("PaneChorus demo caption", ((0, 0), (wide, int(sys.argv[2]))), 0, 27, AppKit.NSColor.colorWithRed_green_blue_alpha_(0.06, 0.09, 0.16, 1), 20 if wide > 1400 else 14)
made.setIgnoresMouseEvents_(True); text.setTextColor_(AppKit.NSColor.whiteColor()); made.orderFrontRegardless()
every(0.15, lambda: text.setString_(open(sys.argv[1]).read())); app.run()
"""
MY_WINDOW = WINDOW + """
app.setActivationPolicy_(0)
made, text = window("My own work", ((30, 90), (wide * 0.54, 210)), 1, 3, AppKit.NSColor.whiteColor(), 18)
text.setAutomaticSpellingCorrectionEnabled_(False); text.setAutomaticTextReplacementEnabled_(False)
made.makeKeyAndOrderFront_(None); made.makeFirstResponder_(text); app.activateIgnoringOtherApps_(True)
def save():
    with open(sys.argv[1] + "~", "w") as new: new.write(text.string())
    os.replace(sys.argv[1] + "~", sys.argv[1])  # in one go, or whoever reads it just now finds it empty
save(); every(0.1, save); app.run()
"""
READ = """
import json, subprocess
from ApplicationServices import AXUIElementCreateApplication, AXUIElementCopyAttributeValue
def get(what, name): return AXUIElementCopyAttributeValue(what, name, None)[1]
def look(what, title):
    if get(what, "AXRole") == "AXTextArea": found.append([title, str(get(what, "AXValue") or "")])
    for child in get(what, "AXChildren") or (): look(child, title)
found = []
for pid in subprocess.run(["pgrep", "-x", "TextEdit"], capture_output=True, text=True).stdout.split():
    for number, window in enumerate(get(AXUIElementCreateApplication(int(pid)), "AXWindows") or ()): look(window, f"{number}: {get(window, 'AXTitle')}")
print(json.dumps(found))
"""


def get(what, name: str):
    return AXUIElementCopyAttributeValue(what, name, None)[1]


def windows_of(program: str) -> list:
    found = subprocess.run(["pgrep", "-f", program], capture_output=True, text=True, check=False).stdout.split()
    return [w for pid in found for w in get(AXUIElementCreateApplication(int(pid)), "AXWindows") or ()]


def post(event) -> None:
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


class Mac:
    name, color_error = "Mac", 20  # a Mac fits colors to its screen
    patience = 2.5  # the Macs of GitHub have three processors and nothing that speeds up models

    def __init__(self) -> None:
        display = Quartz.CGMainDisplayID()
        modes = {(Quartz.CGDisplayModeGetWidth(m), Quartz.CGDisplayModeGetHeight(m)): m for m in Quartz.CGDisplayCopyAllDisplayModes(display, None)}
        print("Sizes of this screen:", sorted(modes), flush=True)
        fits = [size for size in modes if size[0] <= 1920 and size[1] <= 1200]
        Quartz.CGDisplaySetDisplayMode(display, modes[max(fits, key=lambda size: size[0] * size[1])], None)
        time.sleep(3)
        self.size = (Quartz.CGDisplayPixelsWide(display), Quartz.CGDisplayPixelsHigh(display))
        # The caption takes the place of the Dock, which windows and the cards of agents leave free.
        for words in ("autohide", "-bool", "false"), ("orientation", "bottom"), ("tilesize", "-int", "48"):
            subprocess.run(["defaults", "write", "com.apple.dock", *words], check=True)
        subprocess.run(["killall", "Dock"], check=False)
        time.sleep(5)
        free = subprocess.run([sys.executable, "-c", "import AppKit; print(round(AppKit.NSScreen.screens()[0].visibleFrame().origin.y))"], capture_output=True, text=True, check=True)
        self.caption = int(free.stdout)
        print("Height of the Dock:", self.caption, flush=True)
        self.ui = (0, 32, round(self.size[0] * 0.583), self.size[1] - 32 - self.caption)
        print("Used:", self.size, flush=True)
        self.mine: subprocess.Popen | None = None

    def mouse(self) -> tuple[int, int]:
        at = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
        return round(at.x), round(at.y)

    def move(self, x: int, y: int) -> None:
        post(Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, (x, y), 0))

    def press(self) -> None:
        for kind in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
            post(Quartz.CGEventCreateMouseEvent(None, kind, self.mouse(), 0))
            time.sleep(0.05)

    def key(self, letter: str) -> None:
        for down in (True, False):
            post(Quartz.CGEventCreateKeyboardEvent(None, KEYS[letter], down))

    def my_window(self, saved: Path) -> subprocess.Popen:
        self.mine = subprocess.Popen([sys.executable, "-c", MY_WINDOW, str(saved)])
        return self.mine

    def go_to_my_window(self) -> bool:
        app = AXUIElementCreateApplication(self.mine.pid)
        return bool(wait_for(lambda: get(app, "AXFrontmost") or AXUIElementSetAttributeValue(app, "AXFrontmost", True) and None, 10))

    def picture(self, file: Path, box: tuple[int, int, int, int]):
        from PIL import Image

        wanted = (box[2] - box[0], box[3] - box[1])
        subprocess.run(["screencapture", "-x", "-R", f"{box[0]},{box[1]},{wanted[0]},{wanted[1]}", str(file)], check=True)
        image = Image.open(file).convert("RGB")
        return image if image.size == wanted else image.resize(wanted, Image.NEAREST)

    def open_document(self, file: Path) -> None:
        subprocess.run(["open", "-g", "-a", "TextEdit", str(file)], check=True)

    def minimize_editor(self):
        window = (windows_of("/TextEdit$") or [None])[0]
        if window:
            AXUIElementSetAttributeValue(window, "AXMinimized", True)
        return window

    def is_minimized(self, window) -> bool:
        return bool(window and get(window, "AXMinimized"))

    def bring_back(self, window) -> None:
        AXUIElementSetAttributeValue(window, "AXMinimized", False)
        subprocess.run(["open", "-a", "TextEdit"], check=False)

    def close_editors(self) -> None:
        subprocess.run(["pkill", "-9", "-x", "TextEdit"], check=False)  # this Mac belongs to the demo alone

    def close_browsers(self) -> None:
        for window in windows_of(CHROME):
            if not str(get(window, "AXTitle")).startswith("PaneChorus") and (button := get(window, "AXCloseButton")):
                from ApplicationServices import AXUIElementPerformAction

                AXUIElementPerformAction(button, "AXPress")

    def texts(self) -> dict[str, str]:
        done = subprocess.run([sys.executable, "-c", READ], capture_output=True, text=True, timeout=30, check=False)
        return dict(json.loads(done.stdout)) if done.returncode == 0 else {"could not read": done.stderr[-300:]}

    def about_pointers(self) -> str:
        """Where the windows of PaneChorus and the editors are, front to back, and whether the program with the pointers runs."""
        runs = subprocess.run(["pgrep", "-fl", "--", "--overlay"], capture_output=True, text=True, check=False).stdout.strip()
        there = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0) or ()
        return f"Pointer program: {runs or 'gone'}. Windows: " + str([
            (w.get("kCGWindowOwnerName"), w.get("kCGWindowLayer"), *(round(w["kCGWindowBounds"][k]) for k in ("X", "Y", "Width", "Height")))
            for w in there if w.get("kCGWindowOwnerName") in ("PaneChorus", "TextEdit", "Python")])

    def wallpaper(self) -> str:
        """In a new program, as one that runs already may not hear of a change."""
        return subprocess.run([sys.executable, "-c", "import AppKit; print(AppKit.NSWorkspace.sharedWorkspace().desktopImageURLForScreen_(AppKit.NSScreen.screens()[0]).path())"],
                              capture_output=True, text=True, check=False).stdout.strip()

    def arrange_windows(self, stop: threading.Event) -> None:
        """Move each newly opened window to a free place on the right of the app."""
        seen, slot = [], 0
        left, room = self.ui[2] + 20, self.size[1] - self.caption - 40
        while not stop.is_set():
            for program, title in ("/TextEdit$", ""), ("/Calculator$", ""), (CHROME, "Kite Shop"):
                for window in windows_of(program):
                    if window not in seen and title in str(get(window, "AXTitle")):
                        seen.append(window)
                        size = (self.size[0] - left - 20, room // 2 - 20)
                        AXUIElementSetAttributeValue(window, "AXPosition", AXValueCreate(kAXValueCGPointType, (left, 34 + (room // 2) * (slot % 2))))
                        AXUIElementSetAttributeValue(window, "AXSize", AXValueCreate(kAXValueCGSizeType, size))
                        slot += 1
            time.sleep(0.25)

    def prepare(self) -> None:
        for words in (("com.apple.TextEdit", "NSShowAppCentricOpenPanelInsteadOfUntitledFile", "-bool", "false"),
                      ("com.apple.TextEdit", "ApplePersistenceIgnoreState", "-bool", "true")):
            subprocess.run(["defaults", "write", *words], check=True)

    def show_caption(self, file: Path) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-c", CAPTION, str(file), str(self.caption)])

    def recorder(self) -> list[str]:
        return ["-f", "avfoundation", "-framerate", "30", "-pixel_format", "uyvy422", "-capture_cursor", "1", "-i", "Capture screen 0:none", "-r", "12"]

    def browser(self) -> dict:
        return {"executable_path": os.environ.get("CHROME", CHROME)}


if __name__ == "__main__":
    linux_demo.COMPUTER = Mac()
    linux_demo.main()
