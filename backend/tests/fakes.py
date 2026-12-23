"""Test doubles. Only used by tests and the UI test server, never by the app."""

from __future__ import annotations

import io

from PIL import Image, ImageDraw

from panechorus.desktop import DesktopError, Element, NeedsInput, PointerOverride, Snapshot, Window
from panechorus.providers import Reply


class FakeDesktop:
    available = True
    system = "windows"
    note = ""

    def __init__(self) -> None:
        self.open: dict[int, dict] = {}
        self.calls: list[tuple] = []
        self.owners: dict[str, int] = {}
        self.override_once = False
        self.background_clicks = True
        self.users = 0
        self.idle = 5000
        self.memory_is_low = False
        self.single_window = ""
        self.rooms = None
        self.pages: set[int] = set()  # browser windows that take keys without the user's keyboard
        self.aliases = {"calc": "calculator"}

    def add(self, title: str, process: str, elements: list[tuple[str, str, str]]) -> int:
        handle = 100 + len(self.open)
        self.open[handle] = {"window": Window(handle, title, process, (50, 50, 650, 450)), "elements": elements}
        return handle

    def windows(self):
        return [w["window"] for w in self.open.values()]

    def user_window(self):
        return self.users

    def low_memory(self):
        return self.memory_is_low

    def snapshot(self, handle, owner):
        if handle not in self.open:
            raise DesktopError("That window is closed.")
        self.owners[owner] = handle
        item = self.open[handle]
        return Snapshot(item["window"], [Element(i, *e, rect=(60, 90, 640, 440)) for i, e in enumerate(item["elements"], 1)])

    def open_app(self, name, folder="", agents=frozenset()):
        self.calls.append(("open_app", name))
        for item in self.open.values():
            if name == self.single_window and item["window"].process == f"{name}.exe":
                return item["window"]
        handle = self.add(f"Untitled - {name.title()}", f"{name}.exe", [("Document", "Text editor", ""), ("Button", "Close", "")])
        return self.open[handle]["window"]

    def types_quietly(self, handle):
        return handle in self.pages

    def scroll(self, handle, where, words=""):
        self.calls.append(("scroll", where, words))
        return f"Scrolled {where}."

    def open_url(self, url, agents=frozenset(), window=0):
        self.calls.append(("open_url", url))
        if window in self.pages:
            return self.open[window]["window"]
        return self.open[self.add(url, "msedge.exe", [])]["window"]

    def click(self, owner, index, real_mouse, override_px, borrow=False):
        if self.override_once:
            self.override_once = False
            raise PointerOverride("You moved the mouse, so the agent stopped using it.")
        if not (self.background_clicks or real_mouse or borrow):
            raise NeedsInput("This can only be clicked with your real mouse.")
        self.calls.append(("click", self.open[self.owners[owner]]["elements"][index - 1][1], real_mouse))
        return "Clicked."

    def write_text(self, owner, index, text, borrow=False, after=None):
        elements = self.open[self.owners[owner]]["elements"]
        if after is not None and elements[index - 1][2] != after:
            raise DesktopError("Somebody else wrote there at the same moment.")
        kind, name, _ = elements[index - 1]
        elements[index - 1] = (kind, name, text)
        self.calls.append(("write_text", text))
        return f"Wrote {len(text)} characters."

    def press_keys(self, handle, keys, borrow=False):
        if not borrow and handle not in self.pages:
            raise NeedsInput("Pressing keys needs your real keyboard.")
        self.calls.append(("press_keys", keys))
        return f"Pressed {keys}."

    def run_command(self, command, owner):
        self.calls.append(("run_command", command))
        return "ok"

    def idle_ms(self):
        return self.idle

    def kill_commands(self, owner=None):
        self.calls.append(("kill", owner))

    def screenshot(self, handle=None, max_width=1280):
        image = Image.new("RGB", (960, 540), "#dbe4ee")
        ImageDraw.Draw(image).text((20, 20), "TEST DESKTOP (not a real screen)", fill="black")
        out = io.BytesIO()
        image.save(out, "JPEG")
        return out.getvalue()


class FakeOverlay:
    asks = True

    def __init__(self) -> None:
        self.pointers: dict[str, tuple] = {}
        self.shown: list[tuple[str, str]] = []  # what the pointers did, and the word they carried
        self.labels: list[str] = []
        self.card, self.answer = None, None
        self.easels: list = []
        self.menus: list[tuple[str, bool] | None] = []

    def show(self, agent_id, *rest):
        self.pointers[agent_id] = rest
        self.shown.append(rest[7:])
        self.labels.append(rest[0])
        return 0.0

    def menu(self, agent_id, by, color, apps, typed, pressed=False):
        self.menus.append((typed, pressed))
        return (10, 10, 200, 40), (10, 50, 200, 70)

    def easel(self, agent_id, picture):
        self.easels.append(picture and picture.size)
        return (1000, 500) if picture else None

    def close_menu(self, agent_id):
        self.menus.append(None)

    def hide(self, agent_id, cheer=False):
        self.pointers.pop(agent_id, None)

    def ask(self, request, answer):
        self.card, self.answer = request, answer

    def close(self): ...


def step(action: str, target: str = "", element: int = 0, text: str = "", thought: str = "Next step.") -> dict:
    return {"thought": thought, "action": action, "target": target, "element": element, "text": text}


class Script:
    """Answers per agent id, in order. Records the prompts it was given."""

    def __init__(self, **answers: list[dict]) -> None:
        self.answers = {k.replace("_", "-"): list(v) for k, v in answers.items()}
        self.prompts: list[tuple[str, str]] = []
        self.solution = {"solution": "together", "message": "Let us both write in it."}  # when agents need the same window
        self.finished = False  # the answer when a local model is asked whether the task is done

    async def __call__(self, agent, system, prompt, schema, image=None):
        if "parts" in schema.get("properties", {}):
            return Reply({"parts": [{"part": "all", "done": self.finished}]}, 0, 0)
        if "solution" in schema.get("properties", {}):
            self.asked = (agent["id"], schema["properties"]["solution"]["enum"], prompt)
            return Reply(self.solution, 10, 5)
        self.prompts.append((agent["id"], prompt))
        queue = self.answers.get(agent["id"], [])
        return Reply(queue.pop(0) if queue else step("finish", text="Done."), 100, 20)
