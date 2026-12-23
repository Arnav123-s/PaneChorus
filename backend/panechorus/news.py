"""What the user should know while they look at something else.

``News`` watches the engine. It keeps the small icon next to the clock up to date, and sends a message of the system when an agent is
done or waits for an answer. It stays quiet while the user looks at the PaneChorus window, which shows the same. A message only
opens that window: a permission is never given in it, as other programs could press its buttons.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable

from .engine import Engine

KINDS = {"all", "questions", "off"}
PATIENCE = 20.0  # seconds a question is only on the screen, where the pet or the card asks it
GONE = 4.0  # seconds without a window, so that reloading it does not count as closing it


def shorten(text: str, most: int = 160) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + "…"


class News:
    def __init__(self, engine: Engine, tray: Any, windows: Callable[[], int] = lambda: 0) -> None:
        self.engine, self.tray, self._windows = engine, tray, windows
        self.looking: set[Any] = set()  # the windows that the user looks at right now
        self._working: set[str] = set()
        self._told: dict[str, asyncio.TimerHandle | None] = {}  # question: when it is told, None once it is
        self._sent: set[str] = set()
        self._shown: tuple | None = None
        self._leaving: asyncio.TimerHandle | None = None

    def seen(self, window: Any) -> None:
        """The user looks at the window, where everything is, so the messages about it can go."""
        self.looking.add(window)
        for key in self._sent:
            self.tray.forget(key)
        self._sent.clear()

    def _tell(self, key: str, title: str, text: str, agent: dict) -> None:
        self._sent.add(key)
        self.tray.notify(key, title, text, agent)

    @property
    def _settings(self) -> dict:
        return self.engine.store.data["settings"]

    def look(self) -> None:
        """After every change."""
        running = {task.id for task in self.engine.running()}
        for task_id in self._working - running:
            if task := self.engine.tasks.get(task_id):
                self._finished(task, running)
        self._working = running
        self._questions()
        agents = self.engine.store.agents
        paused, asks = bool(agents) and all(a.get("paused") for a in agents), list(self.engine.approvals.values())
        if asks:
            line = f"{asks[0]['agentName']} has a question for you"
        elif paused:
            line = "All agents are paused"
        else:
            line = {0: "No agent is working", 1: "1 agent is working"}.get(len(running), f"{len(running)} agents are working")
        if (now := (line, bool(asks), paused)) != self._shown:
            self._shown = now
            self.tray.state(*now)

    def _finished(self, task: Any, running: set[str]) -> None:
        if task.status not in ("completed", "failed") or self.looking or self._settings["notify"] != "all":
            return
        team = [t for t in self.engine.tasks.values() if task.team and t.team == task.team]
        if len(team) > 1:
            if any(t.id in running for t in team):
                return  # the last one tells it for all
            failed = [t.name for t in team if t.status == "failed"]
            title = "Your team is done" if not failed else "Your team stopped early"
            return self._tell(task.team, title, shorten(f"{', '.join(failed)} could not finish: {task.goal}" if failed else task.goal), task.agent)
        title = f"{task.name} is done" if task.status == "completed" else f"{task.name} could not finish"
        self._tell(task.id, title, shorten(f"{task.whole.strip().rstrip('.')}." if task.status == "completed" else task.summary), task.agent)

    def missed(self, item: dict, agent: dict) -> None:
        """A scheduled task could not start for a long time. The user may count on it, so they hear it."""
        if self._settings["notify"] == "all" and not self.looking:
            self._tell(item["id"], "A scheduled task did not start", shorten(f"{item['task'].strip().rstrip('.')}. {item['last']['summary']}"), agent)

    def _questions(self) -> None:
        for gone in set(self._told) - set(self.engine.approvals):
            if timer := self._told.pop(gone):
                timer.cancel()
            elif gone in self._sent:
                self._sent.discard(gone)
                self.tray.forget(gone)
        if self._settings["notify"] == "off":
            return
        for question in set(self.engine.approvals) - set(self._told):
            on_screen = self._settings["askStyle"] != "hidden" and self.engine.overlay.asks
            self._told[question] = asyncio.get_running_loop().call_later(PATIENCE if on_screen else 0, self._remind, question)

    def _remind(self, question: str) -> None:
        asked = self.engine.approvals.get(question)
        if not asked or self._settings["notify"] == "off":
            return
        if self.looking:  # they can see it there. Tell them if they leave without an answer
            self._told[question] = asyncio.get_running_loop().call_later(5, self._remind, question)
            return
        self._told[question] = None
        self._tell(question, f"{asked['agentName']} needs your OK", shorten(asked["title"]), self.engine.store.agent(asked["agentId"]) or {})

    def window_left(self) -> None:
        """The first time that the user closes the window, they hear that PaneChorus is still there."""
        if self._leaving:
            self._leaving.cancel()
        self._leaving = asyncio.get_running_loop().call_later(GONE, self._still_here)

    def _still_here(self) -> None:
        if self._windows() or self._settings["knowsItGoesOn"] or not self.tray.there:
            return
        self._settings["knowsItGoesOn"] = True
        self.engine.store.save()
        self._tell("goes-on", "PaneChorus is still here", "Your agents go on with their work. Its icon opens the window again, and can also quit it.", {})

    def close(self) -> None:
        for timer in (*self._told.values(), self._leaving):
            if timer:
                timer.cancel()
