"""Tasks for later, and tasks that come back: once, on certain days, or every few hours.

Only the user makes them, in the window. When one is due it starts like any other task next to the user, so everything risky still
waits for their yes. Times are those on the clock of the computer: nine in the morning stays that, in summer and on a journey.
"""

from __future__ import annotations

import asyncio
import re
import traceback
from datetime import date, datetime, time, timedelta
from typing import Any, Callable

from .engine import Engine, EngineError, Task, new_id
from .store import Store

EVERY = 5.0  # seconds between two looks, so that waking up from sleep and a changed clock are noticed, too
LATE = timedelta(minutes=10)  # from then on it was missed, and catching up is a choice
PATIENCE = timedelta(hours=1)  # so long it waits for an agent or for room
CHECK = timedelta(minutes=1)  # between two looks whether an agent is ready again
HOURS = (1, 2, 3, 4, 6, 8, 12)
MOST = 50
CLOSED = "PaneChorus was closed at that time, or the computer was off or asleep."


def next_time(item: dict[str, Any], now: datetime) -> datetime | None:
    """The first time after now, on the clock of the computer. None if there is no other."""
    if item["repeat"] == "hours":
        return now.replace(microsecond=0) + timedelta(hours=item["hours"])
    at = time.fromisoformat(item["time"])
    if item["repeat"] == "once":
        due = datetime.combine(date.fromisoformat(item["date"]), at)
        return due if due > now else None
    days = (datetime.combine(now.date() + timedelta(days=n), at) for n in range(8))
    return next(day for day in days if day > now and day.weekday() in item["days"])


def clean(data: dict[str, Any], store: Store) -> dict[str, Any]:
    """What the window sent, checked. Only the parts that count for its kind."""
    task, agent, repeat = str(data.get("task") or "").strip(), data.get("agentId"), data.get("repeat")
    if not task:
        raise EngineError("Type what the agent should do.")
    if len(task) > 4000:
        raise EngineError("Keep the task under 4,000 characters.")
    if agent != "auto" and not (isinstance(agent, str) and store.agent(agent)):
        raise EngineError("That agent no longer exists. Choose another one.")
    item = {"task": task, "agentId": agent, "repeat": repeat, "catchUp": data.get("catchUp") is not False}
    if repeat == "hours":
        if type(data.get("hours")) is not int or data["hours"] not in HOURS:
            raise EngineError("Choose after how many hours it comes back.")
        return {**item, "hours": data["hours"]}
    if repeat not in ("once", "days"):
        raise EngineError("Choose how often.")
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(data.get("time"))):
        raise EngineError("Choose a time.")
    item["time"] = data["time"]
    if repeat == "once":
        try:
            item["date"] = date.fromisoformat(str(data.get("date"))).isoformat()
        except ValueError:
            raise EngineError("Choose a day.") from None
        return item
    days = data.get("days")
    if not isinstance(days, list) or not days or not all(type(day) is int and 0 <= day <= 6 for day in days):
        raise EngineError("Choose at least one day.")
    return {**item, "days": sorted(set(days))}  # 0 is Monday


class Schedule:
    def __init__(self, engine: Engine, now: Callable[[], datetime] = datetime.now) -> None:
        self.engine, self.now = engine, now
        engine.store.data["schedule"] = [item for item in self.items if usable(item)]  # somebody may have changed the file by hand
        self.missed: Callable[[dict, dict], None] = lambda item, agent: None  # tells the user
        self._tasks: dict[str, Task] = {}
        self._waiting: dict[str, tuple[datetime, str]] = {}  # since when, and why
        self._checked: dict[str, datetime] = {}  # agent: when it was last asked whether it is ready

    @property
    def items(self) -> list[dict[str, Any]]:
        return self.engine.store.data["schedule"]

    def state(self) -> list[dict[str, Any]]:
        return [{**item, "taskId": task.id if (task := self._running(item)) else "", "waiting": self._waiting.get(item["id"], ("", ""))[1]} for item in self.items]

    def _running(self, item: dict) -> Task | None:
        task = self._tasks.get(item["id"])
        return task if task in self.engine.running() else None

    def _item(self, item_id: str) -> dict[str, Any]:
        item = next((i for i in self.items if i["id"] == item_id), None)
        if not item:
            raise EngineError("That scheduled task is not there any more.")
        return item

    def _changed(self) -> None:
        self.engine.store.save()
        self.engine.on_change()

    # -- what the user does ------------------------------------------------
    def save(self, data: dict[str, Any], item_id: str = "") -> dict[str, Any]:
        """A new one, or a change to one that is there."""
        old = self._item(item_id) if item_id else None
        if not old and len(self.items) >= MOST:
            raise EngineError(f"There are {MOST} scheduled tasks already. Delete one first.")
        new = {"on": True, "last": None, **{key: old[key] for key in ("id", "on", "last") if old}, **clean(data, self.engine.store)}
        if new["repeat"] == "once" and (not old or any(old.get(key) != new[key] for key in ("repeat", "date", "time"))):
            new["on"] = True  # somebody who chooses a new time for it wants it to happen
        due = next_time(new, self.now()) if new["on"] else None
        if new["on"] and not due:
            raise EngineError("That time is already over. Choose a later one.")
        new["next"] = due.isoformat() if due else ""
        if old:
            old.clear()
            old.update(new)
            self._waiting.pop(old["id"], None)
        else:
            old = {"id": new_id("schedule"), **new}
            self.items.append(old)
        self._changed()
        return old

    def switch(self, item_id: str, on: bool) -> None:
        item = self._item(item_id)
        due = None
        if on:
            clean(item, self.engine.store)  # its agent may be gone
            if not (due := next_time(item, self.now())):
                raise EngineError("That time is already over. Choose a later one.")
        item["on"], item["next"] = on, due.isoformat() if due else ""
        self._waiting.pop(item_id, None)
        self._changed()

    def delete(self, item_id: str) -> None:
        """A task of it that is running goes on. The user can stop that like any other."""
        self.items.remove(self._item(item_id))
        self._waiting.pop(item_id, None)
        self._changed()

    def run_now(self, item_id: str) -> None:
        """In between. The next time stays as it is."""
        item = self._item(item_id)
        if self._running(item):
            raise EngineError("It is already working on that.")
        clean(item, self.engine.store)
        self._start(item)
        self._changed()

    def agent_gone(self, agent_id: str) -> None:
        """What an agent should do does not go to another one, perhaps of another service, without the user's say."""
        for item in self.items:
            if item["agentId"] == agent_id:
                item.update(agentId="", on=False, next="")
                self._waiting.pop(item["id"], None)

    # -- when it is time ---------------------------------------------------
    async def watch(self) -> None:
        while True:
            try:
                self.look()
            except Exception:  # such as a full disk. The others still have to start, also later
                traceback.print_exc()
            await asyncio.sleep(EVERY)

    def look(self) -> None:
        now = self.now()
        for item in sorted((i for i in self.items if i["on"] and datetime.fromisoformat(i["next"]) <= now), key=lambda i: i["next"]):
            self._due(item, now)

    def _due(self, item: dict, now: datetime) -> None:
        since, before = self._waiting.get(item["id"], (now, ""))
        if self._running(item):
            self._go_on(item, now)  # the last one takes longer than the time in between
        elif not before and not item["catchUp"] and now - datetime.fromisoformat(item["next"]) > LATE:
            self._miss(item, now, CLOSED)
        else:
            try:
                self._start(item)
                self._go_on(item, now)
            except EngineError as exc:
                if now - since < PATIENCE:
                    self._waiting[item["id"]] = since, str(exc)
                    if str(exc) != before:
                        self.engine.on_change()
                    return
                self._miss(item, now, str(exc))
                self.missed(item, self.engine.store.agent(item["agentId"]) or self.engine.store.default_agent())
        self._changed()

    def _miss(self, item: dict, now: datetime, why: str) -> None:
        item["last"] = {"at": now.isoformat(timespec="seconds"), "status": "missed", "summary": why}
        self._go_on(item, now)

    def _go_on(self, item: dict, now: datetime) -> None:
        self._waiting.pop(item["id"], None)
        due = next_time(item, now)
        item["on"], item["next"] = bool(due), due.isoformat() if due else ""

    def _start(self, item: dict) -> None:
        engine = self.engine
        agent = engine.route(item["agentId"], item["task"])
        if item["agentId"] == "auto" and not engine._available(agent):
            agent = next((a for a in engine.store.agents if engine._available(a)), agent)
        if agent["lastStatus"] != "ready" and not agent.get("paused"):
            if self.now() - self._checked.get(agent["id"], datetime.min) >= CHECK:
                self._checked[agent["id"]] = self.now()
                engine._spawn(engine.check_agent(agent["id"]))
            raise EngineError(f"{agent['name']} is not ready. {agent.get('lastMessage', '')}".strip())
        task = self._tasks[item["id"]] = engine.start_task(agent["id"], item["task"], "co_work", "schedule")
        # Until it is known better: this stays if PaneChorus ends before the task does.
        item["last"] = {"at": self.now().isoformat(timespec="seconds"), "status": "stopped", "summary": "PaneChorus was closed before it was done.", "taskId": task.id}
        engine._spawn(self._follow(item, task, item["last"]))

    async def _follow(self, item: dict, task: Task, last: dict) -> None:
        await asyncio.wait([task.runner])
        last.update(status=task.status, summary=task.summary[:1000])
        self._changed()


def usable(item: Any) -> bool:
    """Whether an item from the file can be worked with."""
    try:
        next_time(item, datetime(2000, 1, 1))
        if item["on"]:
            datetime.fromisoformat(item["next"])
        return all(isinstance(item[key], str) for key in ("id", "task", "agentId", "next")) and {"catchUp", "last"} <= item.keys()
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration):
        return False
