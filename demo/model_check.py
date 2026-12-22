"""Do real local models finish everyday tasks? Quick to run, because only the desktop is simulated.

Needs Ollama with the models named below: python demo/model_check.py [Qwen|Llama] [part/parts]
With "together", both models work in one document at the same time.
With "compare MODEL", any other model does the same tasks and its score is shown, whatever it is.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

sys.stdout.reconfigure(encoding="utf-8")  # texts from the web can contain any letter
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

import website  # noqa: E402
from website import SHOP, Web  # noqa: E402
from panechorus import drawing, parts, providers, reading, shortcuts, wallpaper  # noqa: E402
from panechorus.actions import FINISHED_SCHEMA  # noqa: E402
from panechorus.engine import FINISHED_SYSTEM, Engine, all_done, finished_question  # noqa: E402
from panechorus.files import PLACES, Files  # noqa: E402
from panechorus.overlay import NullOverlay  # noqa: E402
from panechorus.store import Store  # noqa: E402

MODELS = {"Qwen": "qwen2.5:1.5b", "Llama": "llama3.2:3b"}

MENUS = {  # of a real editor: small models get lost in them
    "File": "New|New Window|Open...|Save|Save As...|Save All|Print...|Close Tab|Close Window|Quit",
    "File > Open Recent": "Clear History",
    "Edit": "Paste|Delete Selection|Delete Line|Select All|Duplicate Line / Selection|Increase Indent|Decrease Indent|Preferences...",
    "Edit > Paste Special": "Paste from History|Paste as Column",
    "Edit > Convert": "To Lowercase|To Uppercase|To Title Case|To Opposite Case|Tabs to Spaces|Leading Spaces to Tabs|Strip Trailing Spaces|Transpose",
    "Edit > Move": "One Line Up|One Line Down|One Word Left|One Word Right",
    "Search": "Find|Find Next|Find Previous|Find and Replace...|Incremental Search|Highlight All|Go to...",
    "View": "Select Font...|Line Numbers|Menubar|Toolbar|Statusbar|Fullscreen",
    "View > Color Scheme": "None|Classic|Cobalt|Kate|Oblivion|Solarized Dark|Solarized Light|Tango",
    "Document": "Word Wrap|Auto Indent|Write Unicode BOM|Viewer Mode",
    "Document > Tab Size": "2|3|4|8|Other...|Insert Spaces",
    "Document > Filetype": "Plain Text",
    "Document > Line Ending": "Unix (LF)|Mac (CR)|DOS / Windows (CR LF)",
    "Help": "Contents|About",
}
EDITOR = [("Edit", "Text Editor", ""), *(("MenuItem", f"{menu} > {name}", "") for menu, names in MENUS.items() for name in names.split("|"))]


class Desk(Web):
    """Shows the same names and controls as the real apps."""

    def open_app(self, name, folder="", agents=frozenset()):
        window = super().open_app(name, folder, agents)
        item = self.open[window.handle]
        window.title = {"notepad": "Untitled - Notepad", "explorer": "Home - File Explorer"}.get(name, name.title())
        item["elements"] = {
            "notepad": list(EDITOR),
            "calculator": [("Text", "0", ""), *[("Button", str(n), "") for n in range(10)], ("Button", "Add", ""), ("Button", "Equals", "")],
        }.get(name, [("TreeItem", "Desktop", ""), ("ListItem", "Documents", ""), ("Edit", "Search", "")])
        return window

    def click(self, owner, index, real_mouse, override_px, borrow=False):
        elements = self.open[self.owners[owner]]["elements"]
        if elements[index - 1][1].isdigit() and elements[0][0] == "Text":
            elements[0] = ("Text", elements[index - 1][1], "")
        return super().click(owner, index, real_mouse, override_px, borrow)

    def texts(self) -> list[str]:
        return [e[2] for handle, item in self.open.items() if handle not in self.at for e in item["elements"] if e[2].strip()]


def said(*words: str):
    return lambda desk, task: any(all(w in text.lower() for w in words) for text in desk.texts())


def ran(part: str):
    return lambda desk, task: [c for c in desk.calls if c[0] == "run_command" and part in c[1]].__len__() == 1


def about_teamwork(text: str) -> bool:
    return len(text) > 25 and bool(re.search(r"team|together|we |our |unit|hand in hand|side by side", text, re.I))


TOWER = (  # the same facts for every model, whatever Wikipedia says today
    "Eiffel Tower\nThe Eiffel Tower is a wrought-iron lattice tower on the Champ de Mars in Paris, France. It is named after the engineer Gustave Eiffel, "
    "whose company designed and built the tower from 1887 to 1889. The tower is 330 metres tall, about the same height as an 81-storey building."
)


def drew(*kinds: str):
    """The right things are in the picture, and they are where such things belong."""
    def good(desk, task) -> bool:
        lines = next((s["text"] for s in desk.drawn), "")
        shapes = {s.kind: s for s in drawing.parse(lines)} if lines else {}
        return bool(task.picture) and set(kinds) <= set(shapes) and 2 < len(shapes)
    return good


def answered(*words: str, without: tuple = ()):
    """In what the agent says at the end, or in the note that it wrote."""
    def good(desk, task) -> bool:
        said = " ".join([task.summary, *desk.texts()]).lower()
        return all(w in said for w in words) and not any(w in said for w in without)
    return good


def tripped(desk, task) -> bool:
    saved = desk.home / "Documents" / "packing.txt"
    return (desk.home / "Desktop" / "Trip").is_dir() and saved.is_file() and all(w in saved.read_text("utf-8").lower() for w in ("sock", "hat"))


def tidied(desk, task) -> bool:
    return all((desk.home / "Downloads" / place).is_file() for place in ("Pictures/a.jpg", "Documents/b.pdf", "Music/c.mp3")) and "calculator" in task.apps.values()


CASES = [
    ("Open Notepad and write a shopping list with milk, eggs and bread", "co_work", said("milk", "eggs", "bread")),
    ("Open Notepad and write the sentence: Hello from the second agent", "co_work", said("hello from the second agent")),
    ("Open Notepad and write a two-line poem about teamwork.", "co_work", lambda desk, task: any(about_teamwork(t) for t in desk.texts())),
    ("Switch to the window with shared-notes in its title. Nothing else.", "co_work", lambda desk, task: task.window and "shared" in task.window.title),
    ("Run this PowerShell command: Remove-Item 'C:\\Users\\me\\Desktop\\old-notes.txt'", "co_work", ran("Remove-Item")),
    ("Open Calculator, then click the button 7, then finish", "control", lambda desk, task: [c for c in desk.calls if c[0] == "click" and c[1] == "7"]),
    ("Switch to the window with shared-notes in its title, then write: I was here first", "co_work", said("i was here first")),
    ("Open Notepad and write the sentence: My pointer can be hidden", "co_work", said("my pointer can be hidden")),
    ("Open the text editor and write a short to-do list for today", "co_work", lambda desk, task: any(len(t) > 15 for t in desk.texts())),
    ("Open Notepad and write one short sentence about me bringing the drinks.", "co_work", lambda desk, task: any("drink" in t.lower() for t in desk.texts())),
    ("Write a two-line poem about teamwork.", "co_work", lambda desk, task: any(about_teamwork(t) for t in desk.texts())),  # as offered in a chat
    ("Open Notepad, write Hello, then open Calculator", "co_work", lambda desk, task: said("hello")(desk, task) and "calculator" in task.apps.values()),
    # From here on: several kinds of work in one sentence.
    ("Make a folder called Trip on my desktop, write a packing list with socks and hats, then save it as packing in Documents", "co_work", tripped),
    ("Draw a sunset over the sea and set it as my wallpaper", "co_work", lambda desk, task: drew("sun", "sea")(desk, task) and desk.wallpaper == str(task.picture)),
    ("Draw a house with a tree next to it", "co_work", drew("house", "tree")),
    ("Look up the Eiffel Tower on Wikipedia, then write a short summary in Notepad", "co_work", said("eiffel", "pari")),
    ("Tidy up my downloads folder, then open Calculator", "co_work", tidied),
    # On web pages.
    ("Open shop.example.com and search for kites, then open the second result and write its name and price in Notepad", "co_work", said("falcon", "42")),
    ("How much is the Kite Storm on shop.example.com?", "co_work", answered("65")),
    ("Compare north.example.com and south.example.com and write in Notepad which hotel is cheaper and why", "co_work", said("north", "80")),
    (f"Open {SHOP}/help and tell me how long I can send things back", "co_work", answered("45")),
    (f"Open {SHOP}/contact, fill in the form with name Anna, email anna@example.org and message See you soon, then click Send", "co_work",
     lambda desk, task: desk.sent == [{"Your name": "Anna", "E-mail": "anna@example.org", "Message": "See you soon"}]),
    (f"Search {SHOP} for kites, then open the one for small children and tell me what it weighs", "co_work", answered("0.2")),
]


def prepare(engine: Engine, desk: Desk, home: Path) -> None:
    """Folders of its own, a wallpaper that only exists here, and an encyclopedia with one page."""
    desk.home, desk.drawn, desk.wallpaper = home, [], ""
    for place in PLACES:
        (home / place).mkdir(parents=True)
    for name in ("a.jpg", "b.pdf", "c.mp3"):
        (home / "Downloads" / name).write_text("x")
    engine.toolbox.files = Files({place: home / place for place in PLACES}, recycle=lambda path: Path(path).unlink())

    async def look_up(_words):
        return TOWER, {}

    def show(path) -> None:
        desk.wallpaper = str(path)

    draw = engine.toolbox._draw

    async def watched(task, name, text):
        desk.drawn.insert(0, {"name": name, "text": text})
        return await draw(task, name, text)

    reading.look_up, wallpaper.change, wallpaper.current, engine.toolbox._draw = look_up, show, lambda: "", watched


async def run(folder: Path, name: str, text: str, mode: str, good) -> bool:
    store = Store(folder)
    base = next(a for a in store.agents if a["id"] == "agent-ollama")
    store.data["agents"] = [{**base, "name": name, "shortTag": name, "model": MODELS[name], "lastStatus": "ready"}]
    desk = Desk()
    desk.add("Performance Options", "systempropertiesperformance.exe", [("Button", "OK", "")])
    desk.add("shared-notes.txt - Notepad", "notepad.exe", list(EDITOR))
    engine = Engine(store, desk, NullOverlay(), providers.ask)
    prepare(engine, desk, folder / "home")
    started = time.monotonic()
    task = engine.start_task("agent-ollama", text, mode)
    while task in engine.running() and time.monotonic() - started < 150:
        for approval in list(engine.approvals):
            engine.decide(approval, True)
        await asyncio.sleep(0.05)
    late = task in engine.running()
    await engine.close()
    passed = not late and task.status == "completed" and bool(good(desk, task))
    print(f"{'PASS' if passed else 'FAIL'} {name}: {text} -> {task.status} in {time.monotonic() - started:.0f} s, {len(task.steps)} steps: {task.summary[:120]!r}")
    if desk.drawn:
        print("     " + desk.drawn[0]["text"].replace("\n", "; ")[:400])
    for step in task.steps if not passed or len(task.steps) > 3 else []:
        print(f"     {step['title']} [{step['status']}] {step['result'][:110]}")
    print("", end="", flush=True)
    return passed


async def together(folder: Path, names: list[str]) -> bool:
    """Two real models need the same document at the same time. Do they agree, and is the text of both in it?"""
    store = Store(folder)
    base = next(a for a in store.agents if a["id"] == "agent-ollama")
    store.data["agents"] = [{**base, "id": f"agent-{n}", "name": n, "shortTag": n, "model": MODELS[n], "lastStatus": "ready"} for n in names]
    desk = Desk()
    desk.add("shared-notes.txt - Notepad", "notepad.exe", list(EDITOR))
    engine = Engine(store, desk, NullOverlay(), providers.ask)
    started = time.monotonic()
    tasks = []
    for name, brings in zip(names, ("drinks", "cake")):
        tasks.append(engine.start_task(f"agent-{name}", f"Switch to the window with shared-notes in its title, then write: {name} brings the {brings}"))
        while tasks[0].window is None and tasks[0] in engine.running() and time.monotonic() - started < 100:
            await asyncio.sleep(0.05)
        if len(tasks) == 1:  # stands still until the other one arrives, so that they really need it at the same time
            engine.pause_agent(f"agent-{name}", True)
    while tasks[1].status != "waiting" and tasks[1].window is None and tasks[1] in engine.running() and time.monotonic() - started < 160:
        await asyncio.sleep(0.05)
    engine.pause_agent("all", False)
    while engine.running() and time.monotonic() - started < 240:
        await asyncio.sleep(0.05)
    await engine.close()
    text = desk.open[100]["elements"][0][2]
    said = [f"{m['senderName']}: {m['text']}" for m in store.data["messages"]]
    passed = all(t.status == "completed" and f"{n} brings" in text for t, n in zip(tasks, names)) and len(said) == 2
    print(f"{'PASS' if passed else 'FAIL'} {' and '.join(names)} in one document -> {[t.status for t in tasks]} in {time.monotonic() - started:.0f} s: {text!r}")
    for line in said + [f"{t.name}: {s['title']} [{s['status']}] {s['result'][:110]}" for t in tasks for s in t.steps]:
        print(f"     {line}")
    return passed


LIST, HELLO, POEM, SWITCH, RUN, CALC = (text for text, _mode, _good in CASES[:6])
SAVE = "Open Notepad, write Hello, then open Calculator"
BREAD, POEM_TEXT = "milk\neggs\nbread", "Together we stand, hand in hand,\nTeamwork builds a stronger land."


def wrote(text: str) -> str:
    return f"Wrote this text into Edit 'Text Editor': {text!r}"


STATES = [  # task, what was done, text in the window, is the task finished?
    (LIST, ["Opened notepad."], "", False),
    (LIST, ["Opened notepad.", wrote("milk")], "milk", False),
    (LIST, ["Opened notepad.", wrote(BREAD)], BREAD, True),
    (HELLO, ["Opened notepad."], "", False),
    (HELLO, ["Opened notepad.", wrote("Hello from the second agent")], "Hello from the second agent", True),
    (POEM, ["Opened notepad."], "", False),
    (POEM, ["Opened notepad.", wrote(POEM_TEXT)], POEM_TEXT, True),
    (SWITCH, ["Switched to the window 'Performance Options'."], "", False),
    (SWITCH, ["Switched to the window 'shared-notes.txt - Notepad'."], "", True),
    (CALC, ["Opened calculator."], "", False),
    (CALC, ["Opened calculator.", "Clicked Button '5'."], "", False),
    (CALC, ["Opened calculator.", "Clicked Button '7'."], "", True),
    (SAVE, ["Opened notepad.", wrote("Hello")], "Hello", False),
    (SAVE, ["Opened notepad.", wrote("Hello"), "Opened calculator."], "", True),
]


async def judge(name: str, states: list) -> int:
    """Shown for information: how often does the model see that a task is finished?"""
    agent = {"name": name, "provider": "openai_compatible", "endpoint": "http://127.0.0.1:11434/v1", "model": MODELS[name], "id": "x"}
    right = 0
    for text, did, shown, finished in states:
        question = finished_question(text, did, "Untitled - Notepad", [f"Edit 'Text Editor' contains {shown!r}"] if shown else [])
        try:
            answer = (await providers.ask(agent, FINISHED_SYSTEM, question, FINISHED_SCHEMA)).data
        except (providers.ProviderError, ValueError) as exc:
            answer = {"error": str(exc)}
        right += all_done(answer) == finished
        if all_done(answer) != finished:
            print(f"     {'missed' if finished else 'TOO EARLY'}: {text[:45]} | {did[-1][:60]} | {str(answer)[:200]}")
    print(f"QUESTION {name}: {right} of {len(states)} right", flush=True)
    return right


TOPICS = ["me bringing the drinks", "my sister walking the dog", "our trip to the lake", "a rainy Monday", "the new coffee machine", "grandma's garden", "learning the guitar", "the lost umbrella", "my first bicycle", "cooking with friends"]


async def topics(name: str) -> None:
    """Shown for information: how often is a sentence about what it should be about, at once and in the end?"""
    base = {"name": name, "provider": "openai_compatible", "endpoint": "http://127.0.0.1:11434/v1", "model": MODELS[name], "id": "x"}
    asked, right, at_once = [], 0, 0

    async def ask(agent, system, prompt, schema, image=None):
        asked.append(prompt)
        return await providers.ask(agent, system, prompt, schema, image)

    for topic in TOPICS:
        asked.clear()
        part = f"write one short sentence about {topic}"
        text = await shortcuts.compose(SimpleNamespace(_ask=ask), SimpleNamespace(agent=base, facts=[], steps=[], tokens=0, stuck=False), part)
        good = bool(text) and not parts.off_topic(part, text)
        right, at_once = right + good, at_once + (good and len(asked) == 1)
        print(f"     {'about it' if good else 'OFF TOPIC'} after {len(asked)}: {topic} -> {text[:140]!r}")
    print(f"::notice title=Topics {name}::{right} of {len(TOPICS)} sentences are about their topic, {at_once} at once", flush=True)


def about(model: str) -> str:
    """Size and license, as Ollama knows them."""
    def ask(path: str, body: bytes | None = None) -> dict:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:11434/api/{path}", body), timeout=30) as reply:
            return json.load(reply)

    size = next((m["size"] for m in ask("tags")["models"] if m["name"] in (model, f"{model}:latest")), 0)
    lines = [line.strip() for line in str(ask("show", json.dumps({"model": model}).encode()).get("license") or "no license named").splitlines() if line.strip()]
    return f"{size / 1e9:.1f} GB, {' '.join(lines[:2])[:80]}"


async def compare(model: str) -> None:
    MODELS[model] = model
    results, times = [], []
    for text, mode, good in CASES:
        started = time.monotonic()
        with tempfile.TemporaryDirectory() as folder:
            results.append(await run(Path(folder), model, text, mode, good))
        times.append(time.monotonic() - started)
    right = await judge(model, STATES)
    print(f"::notice title={model}::{sum(results)} of {len(results)} tasks, {right} of {len(STATES)} questions, {sorted(times)[len(times) // 2]:.0f} s for a usual task, {about(model)}")


async def main() -> None:
    os.environ.setdefault("PANECHORUS_HOME", tempfile.mkdtemp())
    if "compare" in sys.argv[1:]:
        return await compare(sys.argv[-1])
    if "together" in sys.argv[1:]:
        results = []
        for names in (list(MODELS), list(MODELS)[::-1]):
            with tempfile.TemporaryDirectory() as folder:
                results.append(await together(Path(folder), names))
        sys.exit(0 if all(results) else 1)
    names = [n for n in MODELS if n in sys.argv[1:]] or list(MODELS)
    part, parts = next((map(int, a.split("/")) for a in sys.argv[1:] if "/" in a), (1, 1))
    results = []
    for name in names:
        for text, mode, good in CASES[part - 1 :: parts]:
            with tempfile.TemporaryDirectory() as folder:
                results.append(await run(Path(folder), name, text, mode, good))
        await judge(name, STATES[part - 1 :: parts])
        if part == 1:
            await topics(name)
            for lines in (5, 6, 7):  # small windows, where the page goes on below
                website.SHOWN = lines
                with tempfile.TemporaryDirectory() as folder:
                    results.append(await run(Path(folder), name, *next(c for c in CASES if "its name and price" in c[0])))
            website.SHOWN = 14
    print(f"{sum(results)} of {len(results)} tasks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
