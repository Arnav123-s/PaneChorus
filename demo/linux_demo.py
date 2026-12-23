"""Use the packaged PaneChorus on a real Linux desktop (X11), check the results, and record the screen.

Nothing here is simulated. A browser robot and xdotool play the user's part; real
local models decide every agent step. What the editors contain is read by another
program, GNOME's own accessibility library, not through PaneChorus. The only
staging is that new windows are moved next to the app so they are visible.

Run it in a desktop session of its own, see .github/workflows/linux-demo.yml.
``mac_demo.py`` plays the same scenes on a Mac, with its own ``COMPUTER``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, expect, sync_playwright

import kiteshop

sys.stdout.reconfigure(encoding="utf-8")  # texts from the web can contain any letter
PORT = 4782
TOKEN = "demo-" + os.urandom(12).hex()
BASE = f"http://127.0.0.1:{PORT}"
UI = (0, 0, 1120, 990)
DONE = ("completed", "failed", "denied", "stopped")
MODELS = {"Qwen": "qwen2.5:1.5b", "Llama": "llama3.2:3b"}
QWEN = (79, 70, 229)  # the color of this agent, #4F46E5
SYSTEM_PYTHON = os.environ.get("SYSTEM_PYTHON", "/usr/bin/python3")  # with tkinter and gi from the distribution
results: list[tuple[str, bool, str]] = []


def report(name: str, passed: bool, detail: str = "") -> None:
    results.append((name, passed, detail))
    flat = detail.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{'notice' if passed else 'error'} title={'PASS' if passed else 'FAIL'} {name}::{flat or name}", flush=True)


def api(method: str, path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        f"{BASE}/api{path}", method=method, data=json.dumps(body or {}).encode() if method != "GET" else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)


def wait_for(condition, seconds: float):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := condition():
            return value
        time.sleep(0.3)
    return None


def xdo(*words: object) -> str:
    return subprocess.run(["xdotool", *map(str, words)], capture_output=True, text=True, check=False).stdout.strip()


def editors() -> list[str]:
    return xdo("search", "--onlyvisible", "--class", "mousepad").split()


READ = """
import json, gi
gi.require_version("Atspi", "2.0")
from gi.repository import Atspi
found = []
def look(node, title):
    if node is None: return
    if node.get_role_name() == "text" and node.get_state_set().contains(Atspi.StateType.MULTI_LINE):
        found.append([title, Atspi.Text.get_text(node, 0, -1)])
    for i in range(node.get_child_count()): look(node.get_child_at_index(i), title)
desktop = Atspi.get_desktop(0)
for i in range(desktop.get_child_count()):
    app = desktop.get_child_at_index(i)
    if app and "mousepad" in (app.get_name() or "").lower():
        for j in range(app.get_child_count()):
            window = app.get_child_at_index(j)
            look(window, window.get_name() if window else "")
print(json.dumps(found))
"""


class Linux:
    """What the demo does on this desktop, and what it reads from it, without PaneChorus."""

    name, size, caption, ui = "Linux", (1920, 1080), 64, UI
    color_error = 0  # how far a color on the screen can be from the one that was drawn
    patience = 1.0  # a slower computer needs more

    def mouse(self) -> tuple[int, int]:
        x, y = re.findall(r"[xy]:(\d+)", xdo("getmouselocation"))
        return int(x), int(y)

    def move(self, x: int, y: int) -> None:
        xdo("mousemove", x, y)

    def press(self) -> None:
        xdo("click", 1)

    def key(self, letter: str) -> None:
        xdo("key", "space" if letter == " " else "period" if letter == "." else letter)

    def my_window(self, saved: Path) -> subprocess.Popen:
        return subprocess.Popen([SYSTEM_PYTHON, "-c", MY_WINDOW, str(saved)])

    def go_to_my_window(self) -> bool:
        window = (wait_for(lambda: xdo("search", "--name", "^My own work$").split(), 20) or [""])[0]
        return bool(window) and bool(wait_for(lambda: xdo("windowactivate", window) or xdo("getactivewindow") == window, 10))

    def picture(self, file: Path, box: tuple[int, int, int, int]):
        """This part of the real screen."""
        from PIL import Image

        left, top, right, bottom = box
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "x11grab", "-video_size", f"{right - left}x{bottom - top}", "-i", f"{os.environ['DISPLAY']}+{left},{top}", "-frames:v", "1", str(file)], check=True)
        return Image.open(file).convert("RGB")

    def open_document(self, file: Path) -> None:
        subprocess.Popen(["mousepad", "--opening-mode", "window", str(file)])

    def minimize_editor(self):
        """The newest editor. Returns what the next two need to know it by."""
        window = (editors() or [""])[-1]
        xdo("windowminimize", window)
        return window

    def is_minimized(self, window) -> bool:
        return bool(window) and window not in editors()

    def bring_back(self, window) -> None:
        xdo("windowmap", window, "windowactivate", window)

    def close_editors(self) -> None:
        subprocess.run(["pkill", "-x", "mousepad"], check=False)  # this desktop belongs to the demo alone

    def close_browsers(self) -> None:
        for window in xdo("search", "--onlyvisible", "--class", "chrom").split():
            if not xdo("getwindowname", window).startswith("PaneChorus"):
                xdo("windowclose", window)

    def texts(self) -> dict[str, str]:
        """What every open editor contains, by window title."""
        done = subprocess.run([SYSTEM_PYTHON, "-c", READ], capture_output=True, text=True, timeout=30, check=False)
        return dict(json.loads(done.stdout)) if done.returncode == 0 else {"could not read": done.stderr[-300:]}

    def about_pointers(self) -> str:
        return ""

    def wallpaper(self) -> str:
        """What the desktop really shows, from the tool that this small desktop uses for it."""
        saved = Path.home() / ".fehbg"
        return saved.read_text().splitlines()[-1] if saved.exists() and "_XROOTPMAP_ID" in subprocess.run(["xprop", "-root"], capture_output=True, text=True, check=False).stdout else ""

    def arrange_windows(self, stop: threading.Event) -> None:
        """Move each newly opened window to a free place on the right of the app."""
        seen, slot = set(), 0
        while not stop.is_set():
            for kind, size in ("mousepad", (740, 400)), ("gnome-calculator", (400, 420)), ("chrom", (740, 440)):
                for window in xdo("search", "--onlyvisible", "--class", kind).split():
                    if window not in seen and (kind != "chrom" or "Kite Shop" in xdo("getwindowname", window)):  # a browser that still opens goes back to its own place
                        seen.add(window)
                        xdo("windowsize", window, *size, "windowmove", window, 1150, 20 + 450 * (slot % 2))
                        slot += 1
            time.sleep(0.15)

    def prepare(self) -> None:
        # Closing the editor between scenes looks like a crash to it; it should not ask about that.
        subprocess.run(["gsettings", "set", "org.xfce.mousepad.preferences.file", "session-restore", "never"], check=False)

    def show_caption(self, file: Path) -> subprocess.Popen:
        return subprocess.Popen([SYSTEM_PYTHON, "-c", CAPTION, str(file)])

    def recorder(self) -> list[str]:
        return ["-f", "x11grab", "-framerate", "12", "-draw_mouse", "1", "-video_size", "1920x1080", "-i", os.environ["DISPLAY"]]

    def browser(self) -> dict:
        return {"executable_path": shutil.which(os.environ.get("CHROME", "google-chrome")), "chromium_sandbox": os.getuid() != 0}


COMPUTER = Linux()


def tasks(count: int) -> list[dict]:
    return api("GET", "/state")["tasks"][-count:]


def finished(count: int, seconds: float = 240) -> list[dict]:
    wait_for(lambda: len(tasks(count)) == count and all(t["status"] in DONE for t in tasks(count)), seconds * COMPUTER.patience)
    return tasks(count)


def story(shown: list[dict]) -> str:
    lines = []
    for task in shown:
        lines.append(f"{task['agentName']}: {task['task']} -> {task['status']}: {task['summary']}")
        lines += [f"   {s['title']} [{s['status']}] {s['result'][:160]}" for s in task["steps"]]
    return "\n".join(lines)


CAPTION = """
import sys, tkinter as tk
root = tk.Tk(); root.title("PaneChorus demo caption"); root.overrideredirect(True); root.geometry("1920x64+0+1016")
label = tk.Label(root, bg="#0F172A", fg="white", font=("DejaVu Sans", 17, "bold"), anchor="w", padx=28); label.pack(fill="both", expand=True)
def refresh():
    label.configure(text=open(sys.argv[1]).read()); root.lift(); root.after(150, refresh)
refresh(); root.mainloop()
"""
MY_WINDOW = """
import os, sys, tkinter as tk
root = tk.Tk(); root.title("My own work"); root.geometry("1040x250+30+720"); root.attributes("-topmost", True)
box = tk.Text(root, font=("DejaVu Sans", 15), wrap="word", padx=14, pady=10); box.pack(fill="both", expand=True); box.focus_force()
def save():
    root.after(100, save)
    with open(sys.argv[1] + "~", "w") as new: new.write(box.get("1.0", "end-1c"))
    try: os.replace(sys.argv[1] + "~", sys.argv[1])  # in one go, or whoever reads it just now finds it empty
    except PermissionError: pass  # somebody reads it, so next time
save(); root.mainloop()
"""
MY_TEXT = (
    "this is me typing in my own window with the real keyboard. ",
    "the agents open and fill their windows next to mine on the same screen. ",
    "my mouse moves only when i move it. ",
)


class Together:
    """Watches how long several agents really work at the same time, and how much I type in just that time."""

    def __init__(self, me: "Me") -> None:
        self.me, self.seconds, self.letters, self.stop = me, 0.0, 0, threading.Event()
        self.eyes = threading.Thread(target=self._watch, daemon=True)
        self.eyes.start()

    def _watch(self) -> None:
        since = None  # both worked at the last look
        while not self.stop.wait(0.2):
            clock, typed = time.monotonic(), len(self.me.typed)
            both = sum(t["status"] in ("thinking", "acting") for t in api("GET", "/state")["tasks"]) > 1
            if both and since:
                self.seconds += clock - since[0]
                self.letters += typed - since[1]
            since = (clock, typed) if both else None

    def finish(self) -> str:
        self.stop.set()
        self.eyes.join()
        return f"The two agents worked at the same time for {self.seconds:.1f} seconds, and I typed {self.letters} characters in that time."


class Me:
    """A person who keeps typing, and moves the mouse now and then."""

    def __init__(self, folder: Path) -> None:
        self.saved = folder / "my-own-work.txt"
        self.saved.unlink(missing_ok=True)
        self.process = COMPUTER.my_window(self.saved)
        self.typed, self.pushed, self.places, self.stood = "", 0, [], 0.0
        self.resting = threading.Event()  # the keyboard is needed for something else
        self.busy_hand = threading.Event()  # the mouse is needed for something else, such as answering a card
        self.stop = threading.Event()
        self.hands = threading.Thread(target=self._work, daemon=True)

    def start(self) -> None:
        """Go to my own window and type there, until ``rest``."""
        if not wait_for(self.saved.exists, 20) or not COMPUTER.go_to_my_window():
            raise RuntimeError("My own window did not come to the front.")
        time.sleep(0.5)
        self.resting.clear()
        if not self.hands.is_alive():
            self.hands.start()

    def rest(self) -> None:
        self.resting.set()
        time.sleep(0.3)

    def _work(self) -> None:
        path, tick = [], 0  # where I moved the mouse, and when. The first place is the one where I saw it last.
        while not self.stop.is_set():
            for letter in MY_TEXT[(tick // 60) % len(MY_TEXT)]:
                while self.resting.is_set() and not self.stop.is_set():
                    path = []
                    time.sleep(0.05)
                if self.stop.is_set():
                    return
                tick += 1
                if self.busy_hand.is_set():
                    path = []
                else:
                    now, clock = COMPUTER.mouse(), time.monotonic()
                    if path:
                        # A busy computer follows my hand late. But it never goes back to where I saw it before, and never elsewhere.
                        seen = next((n for n, (place, _) in enumerate(path) if place == now), None)
                        late = 0.0 if seen in (None, len(path) - 1) else clock - path[seen + 1][1]
                        self.stood = max(self.stood, late)
                        if seen is None or late > 1:
                            self.pushed += 1
                            self.places.append((now, path[-1][0]))
                            path = []
                        path = path[seen or 0:]
                    at = (round(COMPUTER.size[0] * 0.29 + 220 * math.sin(tick / 14)), COMPUTER.size[1] - 220 + round(60 * math.cos(tick / 9)))
                    path.append((at, clock))
                    COMPUTER.move(*at)
                COMPUTER.key(letter)
                self.typed += letter
                time.sleep(0.08)

    def finish(self) -> tuple[bool, str]:
        self.stop.set()
        self.hands.join()
        time.sleep(0.5)
        arrived = self.saved.read_text()
        same = arrived == self.typed
        detail = f"Typed {len(self.typed)} characters, {len(arrived)} arrived in my window. Mouse moved by someone else: {self.pushed} times{f' {self.places[:5]}' if self.places else ''}. It followed my hand after {self.stood:.1f} seconds at most."
        return len(self.typed) >= 60 and same and not self.pushed, detail + ("" if same else f"\nTyped:   {self.typed}\nArrived: {arrived}")

    def close(self) -> None:
        self.stop.set()
        self.process.kill()


def same(color: tuple[int, int, int], wanted: tuple[int, int, int]) -> bool:
    return all(abs(a - b) <= COMPUTER.color_error for a, b in zip(color, wanted))


class Demo:
    def __init__(self, page: Page, out: Path) -> None:
        self.page, self.out = page, out

    def say(self, text: str, pause: float = 2.5) -> None:
        (self.out / "caption.txt").write_text(text)
        print(text, flush=True)
        time.sleep(pause)

    def go(self, section: str) -> None:
        self.page.get_by_role("navigation").get_by_role("button", name=section).click()
        time.sleep(1)

    def give(self, agent: str, task: str) -> None:
        # On the animal itself, as most people would.
        who = self.page.get_by_role("group", name="Agent").locator("label").filter(has=self.page.get_by_text(agent, exact=True))
        who.locator("[data-pet]").click()
        expect(who.get_by_role("radio")).to_be_checked()
        self.page.get_by_label("Task").press_sequentially(task, delay=15)
        for _ in range(4):
            self.page.get_by_role("button", name="Start", exact=True).click()
            low = self.page.get_by_role("alert").filter(has_text="low on memory")
            if not wait_for(lambda: self.page.get_by_label("Task").input_value() == "" or low.count(), 10) or not low.count():
                break
            print("The computer was low on memory, so PaneChorus did not start one more agent. I wait a moment.", flush=True)
            time.sleep(15)
            self.page.get_by_role("button", name="Dismiss").click()
        problem = self.page.get_by_role("alert").all_inner_texts()
        expect(self.page.get_by_label("Task"), f"The app says: {problem}").to_have_value("", timeout=10_000)

    def look(self):
        """A picture of the real screen."""
        return COMPUTER.picture(self.out / "look.png", (0, 0, COMPUTER.size[0], COMPUTER.size[1] - COMPUTER.caption))

    def find(self, color: tuple[int, int, int], left: int, top: int, right: int, bottom: int, before=None) -> tuple[int, int, int, int] | None:
        """Where this color is on the real screen. With `before`, only where it was not yet on that picture."""
        image = self.look()
        area = (max(left, 0), max(top, 0), min(right, image.width), min(bottom, image.height))
        image, old = image.crop(area), before and before.crop(area)
        there = [
            (x, y) for y in range(image.height) for x in range(image.width)
            if same(image.getpixel((x, y)), color) and not (old and same(old.getpixel((x, y)), color))
        ]
        if len(there) < 200:
            return None
        return area[0] + min(x for x, _ in there), area[1] + min(y for _, y in there), area[0] + max(x for x, _ in there), area[1] + max(y for _, y in there)

    @staticmethod
    def glide(x: int, y: int) -> None:
        start = COMPUTER.mouse()
        for part in range(1, 31):
            COMPUTER.move(*(round(a + (b - a) * part / 30) for a, b in zip(start, (x, y))))
            time.sleep(0.03)

    def answer(self, me: Me, button: str, pet: bool) -> bool:
        """Look for the question on the real screen and answer it with the real mouse, like a person would. My typing goes on."""
        me.busy_hand.set()
        try:
            time.sleep(1.2)  # the card does not take clicks right after it appeared
            area, before = (COMPUTER.size[0] - 440, COMPUTER.size[1] - 380, *COMPUTER.size), None
            if pet:
                x, y = COMPUTER.mouse()
                cat = self.find(QWEN, x - 200, max(y - 200, COMPUTER.size[1] - 320), x + 200, y + 200)  # only inside my own window
                if not cat:
                    return False
                before = self.look()  # the window behind has such buttons too
                self.glide((cat[0] + cat[2]) // 2, (cat[1] + cat[3]) // 2)
                time.sleep(2)  # resting on it opens the card
                area = (cat[0] - 460, cat[1] - 260, cat[2] + 460, cat[3] + 260)
            main = self.find((77, 107, 53), *area, before)
            if not main:
                return False
            # "No" is just left of the green button.
            self.glide((main[0] + main[2]) // 2 if button == "allow" else main[0] - 35, (main[1] + main[3]) // 2)
            COMPUTER.press()
            time.sleep(0.4)
            return True
        finally:
            me.busy_hand.clear()

    # -- scenes -----------------------------------------------------------
    def parallel(self) -> None:
        self.say(f"1. {COMPUTER.name}: two agents and me, at the same time on the same screen. Each agent has its own pointer with its name.")
        me = Me(self.out)
        try:
            both = Together(me)
            # In their own words, so the first one still works when the other one and I start.
            self.give("Qwen", "Open Notepad and write three short sentences about my new garden")
            self.give("Llama", "Open Notepad and write three short sentences about our trip to the sea")
            me.start()
            done = finished(2)
            overlap = both.finish()
            wait_for(lambda: len(me.typed) > 100, 20)  # they can be faster than my sentence
            kept, detail = me.finish()
        finally:
            me.close()
        report("I keep typing and using my mouse while two agents work", kept and both.letters >= 10, f"{detail} {overlap}")
        found = COMPUTER.texts()
        good = both.seconds >= 1 and all(t["status"] == "completed" for t in done)
        good &= any("garden" in t.lower() and len(t) > 40 for t in found.values())
        good &= any(any(word in t.lower() for word in ("sea", "beach", "ocean", "trip")) and "garden" not in t.lower() and len(t) > 40 for t in found.values())
        report("Two agents write in two editors at the same time", good, f"{overlap}\n{story(done)}\nThe editors really contain:\n{found}")
        time.sleep(2)

    def pointers(self) -> None:
        self.say("2. Like live pointers in Google Slides: hide or show the pointer of one agent. The agent works on either way.")
        self.give("Qwen", "Open Notepad and write a long thank-you letter to a neighbour who fed my cat for three weeks")  # its own words, so there is time to hide it

        looks = []  # when, how much of its color was there, and what the agent did

        def drawn() -> bool:
            """Whether this agent's color is on the part of the screen where its editor is."""
            picture = COMPUTER.picture(self.out / "pointer.png", (COMPUTER.ui[2] + 10, 0, COMPUTER.size[0], COMPUTER.size[1] - COMPUTER.caption))
            there = sum(count for count, color in picture.getcolors(2_000_000) if same(color, QWEN))
            looks.append((round(time.monotonic() - began, 1), there, tasks(1)[0]["status"]))
            return there > 300

        began = time.monotonic()
        before = wait_for(lambda: drawn() or tasks(1)[0]["status"] in DONE, 120) and looks[-1][1] > 300
        if not before:
            about = COMPUTER.about_pointers()
            report("A pointer can be hidden and shown while its agent works on", False,
                   f"Its pointer was never there. Second, pixels, agent: {looks[:4]} ... {looks[-8:]}\n{about}\n{story(finished(1))}")
            return
        self.page.get_by_role("button", name="Hide Qwen's pointer").first.click()
        time.sleep(1)
        running = tasks(1)[0]["status"] not in DONE
        hidden = not drawn()
        time.sleep(1.5)
        self.page.get_by_role("button", name="Show Qwen's pointer").first.click()
        time.sleep(1)
        again = drawn() or tasks(1)[0]["status"] in DONE
        done = finished(1)
        found = COMPUTER.texts()
        report("A pointer can be hidden and shown while its agent works on",
               bool(before) and hidden and again and running and done[0]["status"] == "completed" and any("thank" in t.lower() for t in found.values()),
               f"Seen: {bool(before)}, hidden: {hidden}, back: {again}, still running meanwhile: {running}\n{story(done)}\n{found}")
        time.sleep(2)

    def together(self) -> None:
        shared = self.out.parent / "shared-notes.txt"
        shared.write_text("")
        COMPUTER.open_document(shared)
        self.say("3. A document is open, and both agents need that same window.")
        task = "Switch to the window with shared-notes in its title, then write: "

        def holds(shown: dict) -> bool:
            return "shared-notes" in shown["window"]

        self.give("Qwen", task.removesuffix(": ") + " one short sentence about me bringing the drinks")
        held = wait_for(lambda: holds(tasks(1)[0]) or tasks(1)[0]["status"] in DONE, 120) and holds(tasks(1)[0])
        # Paused as soon as it has the window, so that the two really need it at the same time.
        api("POST", f"/agents/{tasks(1)[0]['agentId']}/pause", {"paused": True})
        self.give("Llama", task + "Llama brings the cake")
        asked = held and wait_for(lambda: tasks(1)[0]["status"] == "waiting" or holds(tasks(1)[0]), 120)
        api("POST", "/agents/all/pause", {"paused": False})
        self.say("They write to each other and find a solution: both work in it at once.", 1)
        self.go("Chat")
        done = finished(2)
        said = [f"{m['senderName']} to {m['to']}: {m['text']}" for m in api("GET", "/state")["messages"] if m.get("to")]
        found = COMPUTER.texts()
        both = any("drinks" in t and "brings the cake" in t for t in found.values())
        report("Agents that need the same document agree, and both write in it", bool(asked) and both and len(said) >= 2 and not any("when you are done" in line for line in said) and all(t["status"] == "completed" for t in done),
               story(done) + "\n" + "\n".join(said) + f"\n{found}")
        self.say("Both texts are in the document, and nobody's text was lost.", 5)
        self.go("Home")

    def permission(self) -> None:
        target = Path.home() / "old-notes.txt"
        api("PUT", "/settings", {"settings": {"askStyle": "card"}})
        self.say("4. An agent wants to delete a real file. It asks on a small card, while I just keep typing.")
        me = Me(self.out)
        try:
            for button, expected in ("deny", "denied"), ("allow", "completed"):
                target.write_text("Test file for the permission demo.")
                me.rest()  # giving a task needs my keyboard too
                self.give("Qwen", f"Run this shell command: rm {target}")
                me.start()
                asked = wait_for(lambda: api("GET", "/state")["approvals"], 120)
                time.sleep(4)
                waited = target.exists()
                clicked = bool(asked) and self.answer(me, button, pet=button == "allow")
                done = finished(1, 60)
                right = waited and clicked and done[0]["status"] == expected and target.exists() == (button == "deny")
                report("A denied deletion does not happen" if button == "deny" else "I allow it through the pet that follows my mouse, and only then the file goes", right, f"Asked: {bool(asked)}, clicked: {clicked}, the file is there: {target.exists()}\n{story(done)}")
                if button == "deny":
                    me.rest()
                    self.say("Denied: the file is still there. Now I choose the little pet instead of the card.", 1)
                    self.go("Settings")
                    choice = self.page.get_by_label("How agents ask for permission")
                    choice.scroll_into_view_if_needed()
                    time.sleep(1)
                    choice.select_option(value="pet")
                    time.sleep(2)
                    self.go("Home")
                    self.say("The pet follows my mouse. I rest on it, its card opens, and I allow this once.", 0)
                else:
                    self.say("Allowed: the file is gone. My typing never stopped." if right else "This did not work.", 3)
            kept, detail = me.finish()
            report("I keep typing in my own window while I answer", kept, detail)
        finally:
            me.close()
            target.unlink(missing_ok=True)

    def ranks(self) -> None:
        """Whatever the manager answers, it must be what happens. A small model may well decide to pass the question on to me."""
        self.say("5. Ranks: Llama is a manager now, and may answer questions about commands for me.")
        folder = Path.home() / "party-plans"
        shutil.rmtree(folder, ignore_errors=True)
        state = api("GET", "/state")
        llama = next(a for a in state["agents"] if a["name"] == "Llama")
        api("PUT", "/agents", {**llama, "rank": "manager"})
        api("PUT", "/settings", {"settings": {"rankPowers": {"submanager": [], "manager": ["admin_shell"], "head": []}}})
        before = len(state["messages"])
        self.give("Qwen", f"Run this shell command: mkdir {folder}")
        self.go("Chat")
        answered = wait_for(lambda: [m for m in api("GET", "/state")["messages"][before:] if m["senderId"] == llama["id"]], 120)
        said = answered[0]["text"] if answered else "nothing"
        passed_on = bool(answered) and not said.startswith(("Yes.", "No."))
        asked = bool(wait_for(lambda: api("GET", "/state")["approvals"], 5 if passed_on else 2))
        self.say(f"Llama answered: {said[:90]}", 4)
        for waiting in api("GET", "/state")["approvals"]:
            api("POST", f"/approvals/{waiting['id']}", {"approve": False})
        done = finished(1, 90)
        ran = any(s["action"] == "run_command" and s["status"] == "completed" and s.get("answeredBy") == "Llama" for s in done[0]["steps"])
        right = asked and not folder.exists() if passed_on else folder.exists() == ran and (ran or not said.startswith("Yes."))
        report("A manager answers a lower-ranked agent, and only what it allowed happens", bool(answered) and right,
               f"Llama: {said}\nI was asked: {asked}, the folder is there: {folder.exists()}\n{story(done)}")
        api("PUT", "/agents", {**llama, "rank": "helper"})
        shutil.rmtree(folder, ignore_errors=True)
        self.go("Home")

    def background(self) -> None:
        self.say("6. An agent also works on in a window that is minimized.")
        self.give("Llama", "Open Notepad and write a thank-you note to a neighbour who fed my cat")
        opened = wait_for(lambda: any(s["action"] == "open_app" and s["status"] == "completed" for s in tasks(1)[0]["steps"]), 120)
        api("POST", f"/agents/{tasks(1)[0]['agentId']}/pause", {"paused": True})
        window = COMPUTER.minimize_editor()
        time.sleep(2)
        api("POST", "/agents/all/pause", {"paused": False})
        done = finished(1)
        hidden = COMPUTER.is_minimized(window)
        found = COMPUTER.texts()
        report("An agent works in a minimized window", bool(opened) and hidden and done[0]["status"] == "completed" and any("thank" in t.lower() for t in found.values()),
               f"Still minimized: {hidden}\n{story(done)}\n{found}")
        self.say("Done, and the window never popped up. I open it to check.", 1)
        COMPUTER.bring_back(window)
        time.sleep(4)

    def browser(self) -> None:
        """Two small models on a website, each in a browser window of its own, while I type."""
        self.say("7. On the web: one agent searches a shop, opens the second result and writes down its price. The other one reads the help page.")
        shop = kiteshop.start()
        me = Me(self.out)
        try:
            self.give("Qwen", f"Open {shop} and search for kites, then open the second result and write its name and price in Notepad")
            self.give("Llama", f"Open {shop}/help and tell me how long I can send things back")
            me.start()
            done = finished(2, 300)
            wait_for(lambda: len(me.typed) > 100, 20)
            kept, detail = me.finish()
        finally:
            me.close()
        found = list(COMPUTER.texts().values())
        good = all(t["status"] == "completed" for t in done) and any("falcon" in t.lower() and "42" in t for t in found)
        report("An agent searches a website, opens a result and writes down what it says", good, f"{story(done[:1])}\nThe editors contain: {found}")
        report("An agent finds an answer further down a page", "45" in done[-1]["summary"], story(done[1:]))
        report("I keep typing while both use browsers", kept, detail)
        self.say("Both did it in their own browser windows, and every letter I typed stayed in mine." if good and "45" in done[-1]["summary"] and kept else "That did not work this time.", 5)
        COMPUTER.close_browsers()

    def big_task(self) -> None:
        """Several kinds of work in one sentence, then everything back with one button."""
        self.say("8. One sentence, many steps: a folder, a drawing, my wallpaper, Wikipedia and a text. The other agent tidies my downloads.")
        desktop, downloads = Path.home() / "Desktop", Path.home() / "Downloads"
        for folder in (desktop, downloads):
            folder.mkdir(exist_ok=True)
        mine = {"holiday.jpg": "Pictures", "bill.pdf": "Documents", "song.mp3": "Music"}
        for name in mine:
            (downloads / name).write_text("Test file for the demo.")
        self.give("Llama", "Make a folder called Trip on my desktop, draw a sunset over the sea, set it as my wallpaper, "
                           "then look up the Eiffel Tower on Wikipedia and write a short summary in Notepad")
        self.give("Qwen", "Tidy up my downloads folder")
        done = finished(2, 300)
        found = list(COMPUTER.texts().values())
        pictures = list((Path.home() / "Pictures" / "PaneChorus").glob("*.png"))
        shown = COMPUTER.wallpaper()
        good = all(t["status"] == "completed" for t in done) and (desktop / "Trip").is_dir() and len(pictures) == 1 and pictures[0].name in shown
        good &= any("eiffel" in t.lower() and len(t) > 60 for t in found)
        report("One task with five different steps", good, f"{story(done[:1])}\nPictures: {pictures}\nWallpaper: {shown}\nThe editors contain: {found}")
        tidy = all((downloads / kind / name).is_file() for name, kind in mine.items())
        report("An agent tidies a folder", tidy, f"{story(done[1:])}\n{sorted(str(p.relative_to(downloads)) for p in downloads.rglob('*'))}")
        self.say("Done. The drawing is my wallpaper now, and the summary comes from Wikipedia.", 7)
        self.say("And if I do not like it: Undo changes takes back what they did to my files.", 1)
        for _ in range(2):
            self.page.get_by_role("button", name="Undo changes").first.click()
            time.sleep(2)
        clicked = time.monotonic()
        back = wait_for(lambda: all((downloads / name).is_file() for name in mine) and not (desktop / "Trip").exists() and not any(p.exists() for p in pictures), 30)
        report("Undo brings the files back to where they were", bool(back), f"{time.monotonic() - clicked + 2:.0f} seconds after the click: {sorted(p.name for p in downloads.iterdir())}, Trip: {(desktop / 'Trip').exists()}, pictures: {pictures and pictures[0].exists()}\nWallpaper: {COMPUTER.wallpaper()}")
        time.sleep(3)

        self.say("End of the demo.", 2)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--only", default="", help="names of scenes, with commas, to try just those")
    options = parser.parse_args()
    out = Path(options.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    COMPUTER.prepare()

    # Load both models first, so the video does not start with a long wait.
    for model in MODELS.values():
        body = json.dumps({"model": model, "prompt": "Hi", "stream": False, "options": {"num_predict": 1}}).encode()
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/generate", data=body), timeout=300).read()

    app = subprocess.Popen(
        [options.app, "--no-window"], stdout=open(out / "app.log", "w"), stderr=subprocess.STDOUT,
        env={**os.environ, "PANECHORUS_TOKEN": TOKEN, "PANECHORUS_HOME": str(out.parent / "demo-home")},
    )
    started: list[subprocess.Popen] = [app]
    recorder, stop, crashed = None, threading.Event(), True
    try:
        def up():
            try:
                return api("GET", "/state")
            except OSError:
                return None

        state = wait_for(up, 60)
        if not state:
            report("The packaged app starts", False, (out / "app.log").read_text()[-1500:])
            sys.exit(1)
        # On a busy PC the accessibility service starts late. The app then finds it by itself.
        state = wait_for(lambda: (now := api("GET", "/state"))["desktopAvailable"] and now, 60) or state
        report("The packaged app starts", state["desktopAvailable"] and not state["desktopNote"], f"Version {state['version']}. {state['desktopNote']}")
        qwen = next(a for a in state["agents"] if a["id"] == "agent-ollama")
        api("PUT", "/agents", {**qwen, "name": "Qwen", "shortTag": "Qwen", "model": MODELS["Qwen"], "cursorColor": "#4F46E5", "pet": "cat", "notes": "Local model on this computer."})
        api("PUT", "/agents", {**qwen, "id": "", "name": "Llama", "shortTag": "Llama", "model": MODELS["Llama"], "cursorColor": "#BE123C", "pet": "dog", "notes": "A second local model on this computer."})
        for agent in api("GET", "/state")["agents"]:
            api("POST" if agent["name"] in MODELS else "DELETE", f"/agents/{agent['id']}" + ("/test" if agent["name"] in MODELS else ""))
        ready = [a["name"] for a in api("GET", "/state")["agents"] if a["lastStatus"] == "ready"]
        report("Two different models are ready", len(ready) == 2, ", ".join(ready))

        (out / "caption.txt").write_text(f"PaneChorus on {COMPUTER.name}")
        started.append(COMPUTER.show_caption(out / "caption.txt"))
        recorder = subprocess.Popen(
            ["ffmpeg", "-y", *COMPUTER.recorder(),
             "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p", "-threads", "1", "-movflags", "+faststart", str(out / f"panechorus-{COMPUTER.name.lower()}-demo.mp4")],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=open(out / "ffmpeg.log", "w"),
        )
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch_persistent_context(
                str(out.parent / "demo-browser"), headless=False, **COMPUTER.browser(), no_viewport=True, ignore_default_args=["--enable-automation"],
                args=[f"--app={BASE}/#token={TOKEN}", f"--window-position={COMPUTER.ui[0]},{COMPUTER.ui[1]}", f"--window-size={COMPUTER.ui[2]},{COMPUTER.ui[3]}", "--no-first-run"],
            )
            page = wait_for(lambda: next((p for p in browser.pages if str(PORT) in p.url), None), 20) or browser.pages[0]
            page.set_default_timeout(30_000)
            page.get_by_label("Task").wait_for(timeout=30_000)
            threading.Thread(target=COMPUTER.arrange_windows, args=(stop,), daemon=True).start()
            demo = Demo(page, out)
            for scene in (demo.parallel, demo.pointers, demo.together, demo.permission, demo.ranks, demo.background, demo.browser, demo.big_task):
                if options.only and scene.__name__ not in options.only.split(","):
                    continue
                try:
                    api("POST", "/stop-all")
                    api("POST", "/agents/all/pause", {"paused": False})
                    wait_for(lambda: all(t["status"] in DONE for t in api("GET", "/state")["tasks"]), 20)
                    api("POST", "/tasks/clear")
                    COMPUTER.close_editors()
                    time.sleep(1)
                    demo.go("Home")
                    scene()
                except Exception as exc:  # keep going, so one run shows every problem
                    page.screenshot(path=out / f"failed-{scene.__name__}.png")
                    report(f"Scene '{scene.__name__}' ran", False, re.sub(r"\x1b\[\d+m", "", str(exc))[:900] + "\n" + story(tasks(2)))
            browser.close()
        crashed = False
    finally:
        stop.set()
        if recorder:
            recorder.communicate(b"q", timeout=60)
        for process in started:
            process.terminate()
        (out / "results.json").write_text(json.dumps([{"check": n, "passed": p, "detail": d} for n, p, d in results], indent=2, ensure_ascii=False))
    failed = [name for name, passed, _ in results if not passed]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed: {failed}")
    sys.exit(1 if failed or crashed else 0)


if __name__ == "__main__":
    main()
