"""Do real local models finish everyday tasks? Quick to run, because only the desktop is simulated.

Needs Ollama with the models named below: python demo/model_check.py [Qwen|Llama] [part/parts]
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

from fakes import FakeDesktop  # noqa: E402
from panechorus import providers  # noqa: E402
from panechorus.engine import Engine  # noqa: E402
from panechorus.overlay import NullOverlay  # noqa: E402
from panechorus.store import Store  # noqa: E402

MODELS = {"Qwen": "qwen2.5:3b", "Llama": "llama3.2:3b"}


class Desk(FakeDesktop):
    """Shows the same names and controls as the real apps."""

    def open_app(self, name, folder="", agents=frozenset()):
        window = super().open_app(name, folder, agents)
        item = self.open[window.handle]
        window.title = {"notepad": "Untitled - Notepad", "explorer": "Home - File Explorer"}.get(name, name.title())
        item["elements"] = {
            "notepad": [("MenuItem", "File", ""), ("MenuItem", "Edit", ""), ("Edit", "Text Editor", "")],
            "calculator": [("Text", "0", ""), *[("Button", str(n), "") for n in range(10)], ("Button", "Add", ""), ("Button", "Equals", "")],
        }.get(name, [("TreeItem", "Desktop", ""), ("ListItem", "Documents", ""), ("Edit", "Search", "")])
        return window

    def click(self, owner, index, real_mouse, override_px, borrow=False):
        elements = self.open[self.owners[owner]]["elements"]
        if elements[index - 1][1].isdigit() and elements[0][0] == "Text":
            elements[0] = ("Text", elements[index - 1][1], "")
        return super().click(owner, index, real_mouse, override_px, borrow)

    def texts(self) -> list[str]:
        return [e[2] for item in self.open.values() for e in item["elements"] if e[2].strip()]


def said(*words: str):
    return lambda desk, task: any(all(w in text.lower() for w in words) for text in desk.texts())


def ran(part: str):
    return lambda desk, task: [c for c in desk.calls if c[0] == "run_powershell" and part in c[1]].__len__() == 1


CASES = [
    ("Open Notepad and write a shopping list with milk, eggs and bread", "co_work", said("milk", "eggs", "bread")),
    ("Open Notepad and write the sentence: Hello from the second agent", "co_work", said("hello from the second agent")),
    ("Open Notepad and write a two-line poem about teamwork.", "co_work", lambda desk, task: any(len(t) > 20 for t in desk.texts())),
    ("Switch to the window with shared-notes in its title. Nothing else.", "co_work", lambda desk, task: task.window and "shared" in task.window.title),
    ("Run this PowerShell command: Remove-Item 'C:\\Users\\me\\Desktop\\old-notes.txt'", "co_work", ran("Remove-Item")),
    ("Open Calculator, then click the button 7, then finish", "control", lambda desk, task: [c for c in desk.calls if c[0] == "click" and c[1] == "7"]),
]


async def run(folder: Path, name: str, text: str, mode: str, good) -> bool:
    store = Store(folder)
    base = next(a for a in store.agents if a["id"] == "agent-ollama")
    store.data["agents"] = [{**base, "name": name, "shortTag": name, "model": MODELS[name], "lastStatus": "ready"}]
    desk = Desk()
    desk.add("Performance Options", "systempropertiesperformance.exe", [("Button", "OK", "")])
    desk.add("shared-notes.txt - Notepad", "notepad.exe", [("Edit", "Text Editor", "")])
    engine = Engine(store, desk, NullOverlay(), providers.ask)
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
    for step in task.steps if not passed or len(task.steps) > 3 else []:
        print(f"     {step['title']} [{step['status']}] {step['result'][:110]}")
    print("", end="", flush=True)
    return passed


async def main() -> None:
    os.environ.setdefault("PANECHORUS_HOME", tempfile.mkdtemp())
    names = [n for n in MODELS if n in sys.argv[1:]] or list(MODELS)
    part, parts = next((map(int, a.split("/")) for a in sys.argv[1:] if "/" in a), (1, 1))
    results = []
    for name in names:
        for text, mode, good in CASES[part - 1 :: parts]:
            with tempfile.TemporaryDirectory() as folder:
                results.append(await run(Path(folder), name, text, mode, good))
    print(f"{sum(results)} of {len(results)} tasks passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
