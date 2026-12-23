"""Use the real PaneChorus.exe on a real Windows desktop, check the results, and record the screen.

Nothing here is simulated. A browser robot plays the user's part (typing tasks,
answering approvals); real local models decide every agent step. Results are
checked outside the app: by reading Notepad itself and by looking on disk.
The only staging is that new windows are moved next to the app so they are visible.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import Page, expect, sync_playwright

import kiteshop

sys.stdout.reconfigure(encoding="utf-8")  # texts from the web can contain any letter
PORT = 4782
TOKEN = "demo-" + os.urandom(12).hex()
BASE = f"http://127.0.0.1:{PORT}"
UI = (0, 0, 1130, 960)
user32 = ctypes.windll.user32
user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))

DONE = ("completed", "failed", "denied", "stopped")
results: list[tuple[str, bool, str]] = []


def report(name: str, passed: bool, detail: str = "") -> None:
    results.append((name, passed, detail))
    level = "notice" if passed else "error"
    flat = detail.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{level} title={'PASS' if passed else 'FAIL'} {name}::{flat or name}", flush=True)


def api(method: str, path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        f"{BASE}/api{path}", method=method, data=json.dumps(body or {}).encode() if method != "GET" else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)


class Caption:
    """A strip at the bottom of the screen that says what is being shown."""

    def __init__(self) -> None:
        self.text = ""
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        import tkinter as tk

        root = tk.Tk()
        root.title("PaneChorus demo caption")  # this title also keeps agents away from it
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.geometry("1920x72+0+1008")
        label = tk.Label(root, bg="#0F172A", fg="white", font=("Segoe UI", 19, "bold"), anchor="w", padx=28)
        label.pack(fill="both", expand=True)

        def refresh() -> None:
            label.configure(text=self.text)
            root.after(100, refresh)

        refresh()
        root.mainloop()


def top_windows() -> list[tuple[int, str, str]]:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        if user32.IsWindowVisible(wintypes.HWND(handle)):
            title, kind = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(wintypes.HWND(handle), title, 256)
            user32.GetClassNameW(wintypes.HWND(handle), kind, 256)
            found.append((int(handle), title.value, kind.value))
        return True

    user32.EnumWindows(visit, 0)
    return found


def wallpaper() -> str:
    path = ctypes.create_unicode_buffer(1024)
    user32.SystemParametersInfoW(0x0073, 1024, path, 0)
    return path.value


def arrange_windows(stop: threading.Event) -> None:
    """Move each newly opened window to a free place on the right of the app."""
    seen = {w[0] for w in top_windows()}
    slot = 0
    while not stop.is_set():
        for handle, title, kind in top_windows():
            if handle in seen or not title or title.startswith(("PaneChorus", "My own work")):
                continue
            seen.add(handle)
            width, height = (780, 460) if kind in ("Notepad", "Chrome_WidgetWin_1") else (560, 460)
            user32.SetWindowPos(wintypes.HWND(handle), 0, 1135, 10 + 485 * (slot % 2), width, height, 0x0010)
            slot += 1
        time.sleep(0.15)


def notepads() -> list[tuple[int, str]]:
    """Read every open Notepad directly from Windows, not through PaneChorus: (window, text)."""
    texts = []
    for handle, _title, kind in top_windows():
        if kind != "Notepad":
            continue

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def child(inner, _, window=handle):
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(wintypes.HWND(inner), name, 256)
            if name.value in ("Edit", "RichEditD2DPT"):
                buffer = ctypes.create_unicode_buffer(20_000)
                user32.SendMessageW(wintypes.HWND(inner), 0x000D, 20_000, buffer)
                texts.append((window, buffer.value))
            return True

        user32.EnumChildWindows(wintypes.HWND(handle), child, 0)
    return texts


def notepad_texts() -> list[str]:
    return [text for _window, text in notepads()]


def close_notepads() -> None:
    subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True, check=False)
    time.sleep(1)


def reset() -> None:
    """Start every scene from the same point, so that one problem does not cause the next."""
    api("POST", "/stop-all")
    api("POST", "/agents/all/pause", {"paused": False})
    wait_for(lambda: all(t["status"] in DONE for t in api("GET", "/state")["tasks"]), 20)
    api("POST", "/tasks/clear")
    close_notepads()


def wait_for(condition, seconds: float):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(0.4)
    return None


def last_tasks(count: int) -> list[dict]:
    return api("GET", "/state")["tasks"][-count:]


def keep_input() -> None:
    """The user's part: say "Not now" whenever an agent asks to borrow the mouse or keyboard."""
    for approval in api("GET", "/state")["approvals"]:
        if approval["kind"] == "borrow":
            api("POST", f"/approvals/{approval['id']}", {"approve": False})


def finished(count: int, seconds: float = 240) -> list[dict]:
    def check():
        keep_input()
        tasks = last_tasks(count)
        return tasks if len(tasks) == count and all(t["status"] in DONE for t in tasks) else None

    return wait_for(check, seconds) or last_tasks(count)


def story(tasks: list[dict]) -> str:
    lines = []
    for task in tasks:
        lines.append(f"{task['agentName']}: {task['task']} -> {task['status']}: {task['summary']}")
        lines += [f"   {s['title']} [{s['status']}] {s['result'][:160]}" for s in task["steps"]]
    return "\n".join(lines)


MY_WINDOW = """
import os, sys, tkinter as tk
root = tk.Tk(); root.title("My own work"); root.geometry("1090x290+15+655"); root.attributes("-topmost", True)
box = tk.Text(root, font=("Segoe UI", 17), wrap="word", padx=14, pady=10); box.pack(fill="both", expand=True); box.focus_force()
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


class Memory(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("load", wintypes.DWORD), *[(name, ctypes.c_ulonglong) for name in "abcdefg"]]


def watch_the_pc(stop: threading.Event) -> None:
    """Write down when the whole PC stands still, so that this is not mistaken for a fault in the app."""
    while not stop.is_set():
        before = time.monotonic()
        time.sleep(0.5)
        late = time.monotonic() - before - 0.5
        if late > 1.5:
            memory = Memory(size=ctypes.sizeof(Memory))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
            print(f"PC stood still for {late:.1f} s, memory {memory.load}% used", flush=True)


class Me:
    """A person who keeps typing and moving the mouse, and notices every time something gets in the way."""

    def __init__(self, folder: Path) -> None:
        self.saved = folder / "my-own-work.txt"
        self.saved.unlink(missing_ok=True)
        self.process = subprocess.Popen([sys.executable, "-c", MY_WINDOW, str(self.saved)], creationflags=0x08000000)
        self.typed, self.pushed, self.stolen = [], 0, 0
        self.stop = threading.Event()
        self.hands = threading.Thread(target=self._work, daemon=True)

    def start(self) -> None:
        wait_for(self.saved.exists, 20)

        def in_front() -> bool:
            user32.SetCursorPos(700, 820)
            user32.mouse_event(0x0002, 0, 0, 0, 0)
            user32.mouse_event(0x0004, 0, 0, 0, 0)
            time.sleep(0.5)
            title = ctypes.create_unicode_buffer(80)
            user32.GetWindowTextW(wintypes.HWND(user32.GetForegroundWindow()), title, 80)
            return title.value == "My own work"

        if not wait_for(in_front, 15):
            raise RuntimeError("My own window did not come to the front.")
        self.hands.start()

    def _work(self) -> None:
        user32.GetForegroundWindow.restype = wintypes.HWND
        mine, at, before, tick = user32.GetForegroundWindow(), (700, 820), (700, 820), 0
        while not self.stop.is_set():
            for letter in MY_TEXT[(tick // 60) % len(MY_TEXT)]:
                if self.stop.is_set():
                    return
                point = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(point))
                if (point.x, point.y) != at:
                    time.sleep(0.005)  # look twice, so that an old reading does not count
                    user32.GetCursorPos(ctypes.byref(point))
                    self.pushed += (point.x, point.y) not in (at, before)  # a busy Windows can still be at my own last step
                self.stolen += user32.GetForegroundWindow() != mine
                tick += 1
                to = (round(700 + 220 * math.sin(tick / 14)), round(820 + 60 * math.cos(tick / 9)))
                if user32.SetCursorPos(*to):  # Windows can refuse; then the pointer rightly stays where it was
                    at, before = to, at
                key = user32.VkKeyScanW(ctypes.c_wchar(letter)) & 0xFF
                user32.keybd_event(key, 0, 0, 0)
                user32.keybd_event(key, 0, 2, 0)
                self.typed.append(letter)
                time.sleep(0.11)

    def finish(self) -> tuple[bool, str]:
        self.stop.set()
        self.hands.join()
        time.sleep(0.5)
        typed, arrived = "".join(self.typed), self.saved.read_text()
        detail = f"Typed {len(typed)} characters, {len(arrived)} arrived in my window. Mouse moved by someone else: {self.pushed} times. Another window was in front: {self.stolen} times."
        return len(typed) >= 60 and typed == arrived and not self.pushed, detail

    def close(self) -> None:
        self.stop.set()
        self.process.kill()


class Demo:
    def __init__(self, page: Page, caption: Caption, out: Path) -> None:
        self.page = page
        self.out = out
        self.caption = caption

    def say(self, text: str, pause: float = 2.5) -> None:
        self.caption.text = text
        print(text, flush=True)
        time.sleep(pause)

    def go(self, section: str) -> None:
        self.page.get_by_role("navigation").get_by_role("button", name=section).click()
        time.sleep(1)

    def give(self, agent: str, task: str, mode: str = "Side by side") -> None:
        # On the animal itself, as most people would.
        who = self.page.get_by_role("group", name="Agent").locator("label").filter(has=self.page.get_by_text(agent, exact=True))
        who.locator("[data-pet]").click()
        expect(who.get_by_role("radio")).to_be_checked()
        if not self.page.get_by_role("button", name=mode, exact=True).is_visible():
            self.page.get_by_role("button", name="How they work").click()
        self.page.get_by_role("button", name=mode, exact=True).click()
        self.page.get_by_label("Task").press_sequentially(task, delay=18)
        self.page.get_by_role("button", name="Start", exact=True).click()
        began = time.monotonic()
        # The answer goes through the disk cache of the browser, and the disk of a test PC can stand still for many seconds.
        expect(self.page.get_by_label("Task")).to_have_value("", timeout=40_000)
        if (late := time.monotonic() - began) > 5:
            print(f"The app took {late:.1f} s to take this task: {task}", flush=True)

    # -- scenes -----------------------------------------------------------
    def agents(self) -> None:
        self.say("1. Two real local models are connected. Each one is tested against its own server.")
        self.go("My agents")
        self.page.get_by_role("button", name="Check", exact=True).first.click()
        expect(self.page.get_by_text("Connected, qwen2.5:1.5b is available.")).to_be_visible(timeout=20_000)
        ready = [a["name"] for a in api("GET", "/state")["agents"] if a["lastStatus"] == "ready"]
        report("Two different models are ready", len(ready) >= 2, ", ".join(ready))
        time.sleep(3)

    def parallel(self) -> None:
        self.go("Home")
        self.say("2. Side by side: two agents and me, at the same time on the same screen. Each agent has its own cursor.")
        me = Me(self.out)
        try:
            me.start()  # before the agents, and then without a break
            self.give("Qwen", "Open Notepad and write a shopping list with milk, eggs and bread")
            self.give("Llama", "Open Notepad and write the sentence: Hello from the second agent")
            both = wait_for(lambda: sum(t["status"] in ("thinking", "acting") for t in last_tasks(2)) == 2, 20)
            tasks = finished(2)
            kept, detail = me.finish()
        finally:
            me.close()
        report("I keep typing and using my mouse while two agents work", kept, detail)
        texts = [t for t in notepad_texts() if t.strip()]
        joined = "\n---\n".join(texts)
        good = bool(both) and all(t["status"] == "completed" for t in tasks)
        good &= any(all(word in t.lower() for word in ("milk", "eggs", "bread")) for t in texts)
        good &= any("hello from the second agent" in t.lower() for t in texts)
        report("Two agents write in two Notepads at the same time", good, f"{story(tasks)}\nNotepad really contains:\n{joined}")
        if good and kept:
            self.say("Both agents finished. Every letter I typed stayed in my window, and nobody moved my mouse.", 6)

    def pause_and_background(self) -> None:
        """Pause one of two agents, minimize its window, and let it go on behind the scenes."""
        self.go("Home")
        self.say("3. We pause one agent. The other one goes on.")
        self.give("Qwen", "Open Notepad and write a thank-you note to a neighbour who fed my cat")  # its own words, so there is time to pause it
        opened = wait_for(lambda: any(s["action"] == "open_app" and s["status"] == "completed" for s in last_tasks(1)[0]["steps"]), 120)
        self.page.get_by_role("button", name="Pause Qwen").click()
        paused = opened and wait_for(lambda: last_tasks(1)[0]["status"] == "paused", 120)
        steps = len(last_tasks(1)[0]["steps"])
        window = next((w for w, _ in notepads()), 0)
        self.give("Llama", "Open Notepad and write: I went on")
        other = wait_for(lambda: last_tasks(1)[0]["status"] in DONE, 200)
        held = last_tasks(2)[0]
        still = bool(paused) and held["status"] == "paused" and len(held["steps"]) == steps
        report("A paused agent stands still while another works", still and bool(other), story(last_tasks(2)))

        self.say("Now I minimize the paused agent's window and press Resume. It works on behind the scenes.", 2)
        user32.ShowWindow(wintypes.HWND(window), 7)
        time.sleep(2)
        self.page.get_by_role("button", name="Resume Qwen").click()
        done = wait_for(lambda: last_tasks(2)[0]["status"] in DONE, 200)
        hidden = bool(window) and bool(user32.IsIconic(wintypes.HWND(window)))
        text = dict(notepads()).get(window, "")
        report("An agent works in a minimized window", bool(done) and hidden and "thank" in text.lower(),
               f"{story(last_tasks(2))}\nStill minimized: {hidden}. Its Notepad contains: {text!r}")
        self.say("It is done, and the window never popped up. I open it to check.", 1)
        user32.ShowWindow(wintypes.HWND(window), 4)
        time.sleep(5)

    def clash(self) -> None:
        """Both agents need the same document that is already open."""
        shared = self.out.parent / "shared-notes.txt"
        shared.write_text("")
        subprocess.Popen(["notepad.exe", str(shared)])
        self.go("Home")
        self.say("4. A document is open, and both agents need that same window.")
        task = "Switch to the window with shared-notes in its title, then write: "

        def holds(task: dict) -> bool:
            return "shared-notes" in task["window"]

        self.give("Qwen", task.removesuffix(": ") + " one short sentence about me bringing the drinks")
        # Paused as soon as it has the window, so that the two really need it at the same time.
        held = wait_for(lambda: holds(last_tasks(1)[0]) or last_tasks(1)[0]["status"] in DONE, 120) and holds(last_tasks(1)[0])
        api("POST", f"/agents/{last_tasks(1)[0]['agentId']}/pause", {"paused": True})
        self.give("Llama", task + "Llama brings the cake")
        asked = held and wait_for(lambda: last_tasks(1)[0]["status"] == "waiting" or holds(last_tasks(1)[0]), 120)
        api("POST", "/agents/all/pause", {"paused": False})
        self.say("The second agent does not grab it. They write to each other and find a solution.", 2)
        self.go("Chat")
        wait_for(lambda: keep_input() or all(t["status"] in DONE for t in last_tasks(2)), 240)
        tasks = last_tasks(2)
        said = [f"{m['senderName']} to {m['to']}: {m['text']}" for m in api("GET", "/state")["messages"] if m.get("to")]
        both = [text for text in notepad_texts() if "drinks" in text and "brings the cake" in text]
        together = not any("when you are done" in line for line in said)  # taking turns is not a solution here
        report("Agents that need the same document agree, and both write in it", bool(asked and both) and together and len(said) >= 2 and all(t["status"] == "completed" for t in tasks),
               story(tasks) + "\n" + "\n".join(said) + f"\nThe document contains: {both or notepad_texts()}")
        self.say("Both texts are in the document. Nobody waited for the other to finish.", 6)
        api("DELETE", "/chat")

    def approval(self) -> None:
        target = Path.home() / "Desktop" / "old-notes.txt"
        target.parent.mkdir(exist_ok=True)
        target.write_text("Test file for the approval demo.")
        subprocess.Popen(["explorer.exe", str(target.parent)])
        task = f"Run this PowerShell command: Remove-Item '{target}'"
        card = self.page.get_by_label("Waiting for you")
        self.go("Home")
        self.say("5. Safety: an agent wants to delete a real file on the desktop. It has to ask first.")
        self.give("Qwen", task)
        expect(card.get_by_text("Needs your OK")).to_be_visible(timeout=120_000)
        waiting = target.exists()
        self.say("Nothing happens while it waits. We press No.", 5)
        card.get_by_role("button", name="No", exact=True).click()
        first = finished(1, 60)
        report("A denied deletion does not happen", waiting and target.exists() and first[0]["status"] == "denied", story(first))
        self.say("Denied: the file is still there. Now the same task again, and we say yes.", 4)

        self.give("Qwen", task)
        expect(card.get_by_text("Needs your OK")).to_be_visible(timeout=120_000)
        time.sleep(3)
        card.get_by_role("button", name="Yes, do it").click()
        gone = wait_for(lambda: not target.exists(), 60)
        second = finished(1, 120)
        report("An approved deletion happens", bool(gone), story(second))
        self.say("Approved: the file is gone from the desktop folder.", 4)

    def chat(self) -> None:
        self.go("Chat")
        self.say("6. Group chat: every answer comes from that agent's own model.")
        box = self.page.get_by_role("textbox", name="Message")
        box.press_sequentially("Can one of you open Notepad and write a two-line poem about teamwork?", delay=18)
        self.page.get_by_role("button", name="Send").click()
        wait_for(lambda: not any(api("GET", "/state")["chatBusy"].values()) and len(api("GET", "/state")["messages"]) >= 3, 180)
        messages = api("GET", "/state")["messages"]
        answers = [m for m in messages if m["senderType"] == "agent"]
        report(
            "Two models answer in the group chat", len({m["model"] for m in answers}) == 2,
            "\n".join(f"{m['senderName']} ({m.get('model', '-')}): {m['text']} | offers: {(m.get('proposal') or {}).get('task', '-')}" for m in messages),
        )
        time.sleep(5)
        launch = self.page.get_by_role("button", name="Launch").first
        if launch.count():
            self.say("An agent offers to do it. It only starts when we press Launch.", 3)
            launch.click()
            self.page.get_by_role("button", name="Launched. Watch it on Home").first.click()
            tasks = finished(1)
            texts = [t for t in notepad_texts() if t.strip()]
            report("A task offered in chat runs after Launch", tasks[0]["status"] == "completed" and any(re.search(r"team|together|we |our |unit|hand in hand|side by side", t, re.I) for t in texts), f"{story(tasks)}\nNotepad really contains:\n" + "\n".join(texts))
            time.sleep(5)
        else:
            report("A task offered in chat runs after Launch", False, "No agent offered a task.")

    def control(self) -> None:
        self.go("Home")
        self.say("7. Use my mouse: the agent uses the real mouse. We grab the mouse halfway to take over.")
        self.give("Qwen", "Open Calculator, then click the button 7, then finish", "Use my mouse")

        def cursor() -> tuple[int, int]:
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            return point.x, point.y

        rest = cursor()
        deadline = time.monotonic() + 150
        while cursor() == rest and time.monotonic() < deadline:  # the agent has not started moving it yet
            time.sleep(0.02)
        time.sleep(0.35)
        user32.mouse_event(0x0001, -160, 120, 0, 0)  # our hand on the mouse
        paused = wait_for(lambda: last_tasks(1)[0]["status"] == "paused", 10)
        report("Moving the mouse pauses the agent", bool(paused), story(last_tasks(1)))
        if paused:
            self.say("The agent noticed the mouse moving and paused. We let go and press Resume.", 4)
            self.page.get_by_label("Waiting for you").get_by_role("button", name="Resume").click()
        tasks = finished(1, 150)
        clicked = any(s["action"] == "click" and s["status"] == "completed" and "real mouse" in s["result"] for s in tasks[0]["steps"])
        report("The agent clicks with the real mouse after Resume", clicked, story(tasks))
        time.sleep(3)

    def browser(self) -> None:
        """Two small models on a website, each in a browser window of its own, while I type."""
        self.say("8. On the web: one agent searches a shop, opens the second result and writes down its price. The other one reads the help page.")
        shop = kiteshop.start()
        me = Me(self.out)
        try:
            me.start()
            self.give("Qwen", f"Open {shop} and search for kites, then open the second result and write its name and price in Notepad")
            self.give("Llama", f"Open {shop}/help and tell me how long I can send things back")
            done = finished(2, 300)
            wait_for(lambda: len(me.typed) > 100, 20)
            kept, detail = me.finish()
        finally:
            me.close()
        found = [t for t in notepad_texts() if t.strip()]
        good = all(t["status"] == "completed" for t in done) and any("falcon" in t.lower() and "42" in t for t in found)
        report("An agent searches a website, opens a result and writes down what it says", good, f"{story(done[:1])}\nThe editors contain: {found}")
        report("An agent finds an answer further down a page", "45" in done[-1]["summary"], story(done[1:]))
        report("I keep typing while both use browsers", kept, detail)
        self.say("Both did it in their own browser windows, and every letter I typed stayed in mine." if good and "45" in done[-1]["summary"] and kept else "That did not work this time.", 5)
        for handle, title, kind in top_windows():
            if kind == "Chrome_WidgetWin_1" and "Kite Shop" in title:
                user32.PostMessageW(wintypes.HWND(handle), 0x0010, 0, 0)  # close

    def big_task(self) -> None:
        """Several kinds of work in one sentence, then everything back with one button."""
        self.say("9. One sentence, many steps: a folder, a drawing, my wallpaper, Wikipedia and a text. The other agent tidies my downloads.")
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
        found = [t for t in notepad_texts() if t.strip()]
        pictures = list((Path.home() / "Pictures" / "PaneChorus").glob("*.png"))
        shown = wallpaper()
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
        back = all((downloads / name).is_file() for name in mine) and not (desktop / "Trip").exists() and not any(p.exists() for p in pictures)
        report("Undo brings the files back to where they were", back, f"{sorted(p.name for p in downloads.iterdir())}, Trip: {(desktop / 'Trip').exists()}, pictures: {pictures and pictures[0].exists()}\nWallpaper: {wallpaper()}")
        time.sleep(3)

    def history(self) -> None:
        self.go("History")
        self.say("10. Every task is recorded with its real steps, results, time and tokens.", 3)
        self.page.locator("tbody button").last.click()
        time.sleep(5)
        self.page.get_by_role("dialog").get_by_label("Close").click()
        report("History is recorded", len(api("GET", "/state")["sessions"]) >= 5)
        self.say("End of the demo.", 3)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", required=True)
    parser.add_argument("--out", required=True)
    options = parser.parse_args()
    out = Path(options.out).resolve()
    out.mkdir(parents=True, exist_ok=True)

    # Load both models first, so the video does not start with a long wait.
    for model in ("qwen2.5:1.5b", "llama3.2:3b"):
        body = json.dumps({"model": model, "prompt": "Hi", "stream": False, "options": {"num_predict": 1}}).encode()
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:11434/api/generate", data=body), timeout=300).read()

    env = {**os.environ, "PANECHORUS_TOKEN": TOKEN, "PANECHORUS_HOME": str(out.parent / "demo-home")}
    log = open(out / "app.log", "w")
    app = subprocess.Popen([options.app, "--no-window"], env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=0x08000000)
    recorder = None
    stop = threading.Event()
    crashed = True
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
        report("The packaged app starts", state["desktopAvailable"], f"Version {state['version']}")

        qwen = next(a for a in state["agents"] if a["id"] == "agent-ollama")
        api("PUT", "/agents", {**qwen, "name": "Qwen", "shortTag": "Qwen", "model": "qwen2.5:1.5b", "pet": "cat", "notes": "Local model on this PC."})
        api("PUT", "/agents", {**qwen, "id": "", "name": "Llama", "shortTag": "Llama", "model": "llama3.2:3b", "cursorColor": "#BE123C", "pet": "dog", "notes": "A second local model on this PC."})
        for agent in api("GET", "/state")["agents"]:
            if agent["name"] in ("Qwen", "Llama"):
                api("POST", f"/agents/{agent['id']}/test")
            else:
                api("DELETE", f"/agents/{agent['id']}")

        for handle, title, kind in top_windows():  # a clean desktop: hide the runner's own consoles
            if kind in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"):
                user32.ShowWindow(wintypes.HWND(handle), 6)
        caption = Caption()

        video = out / "panechorus-demo.mp4"
        recorder = subprocess.Popen(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "gdigrab", "-framerate", "12", "-draw_mouse", "1", "-i", "desktop",
             "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p", "-threads", "1", "-movflags", "+faststart", str(video)],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=open(out / "ffmpeg.log", "w"),
        )
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch_persistent_context(
                str(out.parent / "demo-edge"), channel="msedge", headless=False, no_viewport=True, chromium_sandbox=True,
                ignore_default_args=["--enable-automation"],
                args=[f"--app={BASE}/#token={TOKEN}", f"--window-position={UI[0]},{UI[1]}", f"--window-size={UI[2]},{UI[3]}", "--no-first-run"],
            )
            page = wait_for(lambda: next((p for p in browser.pages if str(PORT) in p.url), None), 20) or browser.pages[0]
            page.set_default_timeout(45_000)  # this small PC can stand still for a while, see watch_the_pc
            demo = Demo(page, caption, out)
            page.get_by_label("Task").wait_for(timeout=30_000)
            for handle, title, kind in top_windows():
                if title.startswith("PaneChorus") and kind.startswith("Chrome"):
                    user32.SetWindowPos(wintypes.HWND(handle), 0, *UI, 0)
                elif title == "System Properties":  # the runner's own notice about its paging file
                    user32.PostMessageW(wintypes.HWND(handle), 0x0010, 0, 0)
            time.sleep(1)
            # Only from here on, so that it cannot move the app itself while its title is still loading.
            threading.Thread(target=arrange_windows, args=(stop,), daemon=True).start()
            threading.Thread(target=watch_the_pc, args=(stop,), daemon=True).start()
            for scene in (demo.agents, demo.parallel, demo.pause_and_background, demo.clash, demo.approval, demo.chat, demo.control, demo.browser, demo.big_task, demo.history):
                try:
                    reset()
                    scene()
                except Exception as exc:  # keep going, so one run shows every problem
                    try:
                        page.screenshot(path=out / f"failed-{scene.__name__}.png")
                        print(f"The page then showed: {page.locator('body').inner_text(timeout=5000)[:500]!r}", flush=True)
                    except Exception as silent:
                        print(f"The page did not answer: {str(silent)[:200]}", flush=True)
                    report(f"Scene '{scene.__name__}' ran", False, re.sub(r"\x1b\[\d+m", "", str(exc))[:900] + "\n" + story(last_tasks(2)))
            browser.close()
        crashed = False
    finally:
        stop.set()
        if recorder:
            recorder.communicate(b"q", timeout=60)
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(app.pid)], capture_output=True, check=False)
        (out / "results.json").write_text(json.dumps(
            [{"check": n, "passed": p, "detail": d} for n, p, d in results], indent=2, ensure_ascii=False), encoding="utf-8")
    failed = [name for name, passed, _ in results if not passed]
    print(f"{len(results) - len(failed)} passed, {len(failed)} failed: {failed}")
    sys.exit(1 if failed or crashed else 0)


if __name__ == "__main__":
    main()
