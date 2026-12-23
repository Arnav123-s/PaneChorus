"""Tasks for later and tasks that come back: when they are due, and what happens if they cannot start then."""

import asyncio
import json
from datetime import datetime, timedelta

import pytest
from aiohttp.test_utils import TestClient, TestServer

from fakes import step
from panechorus import providers, schedule
from panechorus.engine import EngineError
from panechorus.news import News
from panechorus.schedule import Schedule, clean, next_time
from panechorus.server import PORTS, SCHEDULE, create_app
from panechorus.store import Store

MONDAY = datetime(2026, 12, 21, 8, 0)
AUTH = {"Authorization": "Bearer secret"}


def wish(**values):
    return {"task": "Tidy my downloads", "agentId": "agent-ollama", "repeat": "days", "time": "09:00", "days": list(range(7)), **values}


class Clock:
    def __init__(self, now=MONDAY):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def plan(make_engine):
    def make(**answers):
        engine, clock = make_engine(**answers), Clock()
        return engine, Schedule(engine, clock), clock

    return make


@pytest.mark.parametrize("values, now, due", [
    ({"time": "09:00"}, MONDAY, datetime(2026, 12, 21, 9)),
    ({"time": "08:00"}, MONDAY, datetime(2026, 12, 22, 8)),  # right now is over already
    ({"time": "07:30", "days": [0]}, MONDAY, datetime(2026, 12, 28, 7, 30)),  # the only day is today, but it is too late
    ({"days": [4, 5]}, MONDAY, datetime(2026, 12, 25, 9)),
    ({"days": [0]}, datetime(2026, 12, 27, 23, 59), datetime(2026, 12, 28, 9)),
    ({"repeat": "hours", "hours": 3}, MONDAY, datetime(2026, 12, 21, 11)),
    ({"repeat": "once", "date": "2027-02-28"}, MONDAY, datetime(2027, 2, 28, 9)),
    ({"repeat": "once", "date": "2026-12-20"}, MONDAY, None),
])
def test_when_it_is_due(values, now, due):
    assert next_time(wish(**values), now) == due


@pytest.mark.parametrize("values, problem", [
    ({"task": "  "}, "Type what"), ({"task": "x" * 4001}, "4,000"), ({"agentId": "nobody"}, "no longer exists"), ({"agentId": None}, "no longer exists"),
    ({"repeat": "often"}, "how often"), ({"time": "25:00"}, "time"), ({"time": None}, "time"), ({"days": []}, "one day"), ({"days": [7]}, "one day"), ({"days": [True]}, "one day"),
    ({"repeat": "hours", "hours": 0}, "hours"), ({"repeat": "hours", "hours": True}, "hours"), ({"repeat": "once", "date": "2026-02-30"}, "day"), ({"repeat": "once"}, "day"),
])
def test_nonsense_is_refused(values, problem, make_engine):
    with pytest.raises(EngineError, match=problem):
        clean(wish(**values), make_engine().store)


async def test_it_starts_on_time_every_day(plan, until):
    engine, schedule, clock = plan(agent_ollama=[step("finish", text="Tidy.")] * 2)
    item = schedule.save(wish())
    schedule.look()
    assert not engine.tasks and item["next"] == "2026-12-21T09:00:00"
    clock.now = datetime(2026, 12, 21, 9, 0, 4)
    schedule.look()
    schedule.look()  # only once
    task, = engine.running()
    assert (task.source, task.mode, task.whole) == ("schedule", "co_work", "Tidy my downloads")
    assert schedule.state()[0]["taskId"] == task.id and item["next"] == "2026-12-22T09:00:00"
    await until(lambda: item["last"]["status"] == "completed")
    assert item["last"] == {"at": "2026-12-21T09:00:04", "status": "completed", "summary": "Tidy.", "taskId": task.id}
    assert schedule.state()[0]["taskId"] == "" and engine.store.data["sessions"][0]["source"] == "schedule"
    clock.now = datetime(2026, 12, 22, 9, 0, 1)
    schedule.look()
    assert len(engine.running()) == 1


async def test_once_is_once(plan, until):
    engine, schedule, clock = plan()
    item = schedule.save(wish(repeat="once", date="2026-12-21"))
    clock.now = MONDAY + timedelta(hours=1)
    schedule.look()
    await until(lambda: item["last"]["status"] == "completed")
    assert not item["on"] and item["next"] == ""
    with pytest.raises(EngineError, match="already over"):
        schedule.switch(item["id"], True)
    with pytest.raises(EngineError, match="already over"):
        schedule.save(wish(repeat="once", date="2026-12-20"))
    assert len(schedule.items) == 1


async def test_it_catches_up_after_the_computer_was_off(plan, until):
    engine, schedule, clock = plan()
    item, other = schedule.save(wish()), schedule.save(wish(task="Say good morning", catchUp=False))
    schedule = Schedule(engine, clock)  # a new start, days later
    engine.store._load()
    item, other = schedule.items
    clock.now = datetime(2026, 12, 24, 15, 0)
    schedule.look()
    assert [t.whole for t in engine.running()] == ["Tidy my downloads"]  # once, and not for each of the four days
    assert item["next"] == other["next"] == "2026-12-25T09:00:00"
    assert other["last"]["status"] == "missed" and "closed" in other["last"]["summary"]
    await until(lambda: not engine.running())


async def test_it_waits_until_it_can_start(plan, until):
    engine, schedule, clock = plan()
    item = schedule.save(wish())
    engine.pause_agent("agent-ollama", True)
    clock.now = MONDAY + timedelta(hours=1)
    schedule.look()
    assert not engine.tasks and "is paused" in schedule.state()[0]["waiting"]
    engine.pause_agent("agent-ollama", False)
    clock.now += timedelta(minutes=20)
    schedule.look()
    assert len(engine.running()) == 1 and schedule.state()[0]["waiting"] == ""
    await until(lambda: item["last"]["status"] == "completed")


async def test_it_gives_up_after_an_hour_and_says_so(plan):
    engine, schedule, clock = plan()
    said = []
    schedule.missed = lambda item, agent: said.append((item["last"]["summary"], agent["id"]))
    item = schedule.save(wish())
    engine.pause_agent("all", True)
    clock.now = MONDAY + timedelta(hours=1)
    schedule.look()
    clock.now += timedelta(minutes=59)
    schedule.look()
    assert not said
    clock.now += timedelta(minutes=2)
    schedule.look()
    assert item["last"]["status"] == "missed" and said == [(item["last"]["summary"], "agent-ollama")] and "is paused" in said[0][0]
    assert item["next"] == "2026-12-22T09:00:00" and schedule.state()[0]["waiting"] == ""


async def test_an_agent_that_is_not_ready_is_checked_again(plan, monkeypatch, until):
    """Such as right after the computer started, when the local model is still on its way."""
    checks = []

    async def check(_agent):
        checks.append(1)
        return ("offline", "Ollama is not running.") if len(checks) == 1 else ("ready", "ok")

    monkeypatch.setattr(providers, "check", check)
    engine, schedule, clock = plan()
    schedule.save(wish())
    engine.store.agent("agent-ollama")["lastStatus"] = "offline"
    clock.now = MONDAY + timedelta(hours=1)
    schedule.look()
    await until(lambda: checks)
    await asyncio.sleep(0.02)
    schedule.look()
    assert len(checks) == 1 and not engine.tasks and "Ollama is not running." in schedule.state()[0]["waiting"]  # not every few seconds
    clock.now += timedelta(minutes=1)
    schedule.look()
    await until(lambda: engine.store.agent("agent-ollama")["lastStatus"] == "ready")
    schedule.look()
    assert len(engine.running()) == 1


async def test_it_does_not_run_twice_at_once(plan):
    engine, schedule, clock = plan(agent_ollama=[step("run_command", "Stop-Service x")])  # waits for a yes
    item = schedule.save(wish(repeat="hours", hours=1))
    clock.now += timedelta(hours=1)
    schedule.look()
    clock.now += timedelta(hours=1)
    schedule.look()
    assert len(engine.running()) == 1 and item["next"] == "2026-12-21T11:00:00"
    with pytest.raises(EngineError, match="already"):
        schedule.run_now(item["id"])


async def test_nobody_says_yes_for_the_user(plan, until):
    engine, schedule, clock = plan(agent_ollama=[step("run_command", "Stop-Service x")])
    schedule.save(wish(task="Stop the service x"))
    clock.now += timedelta(hours=1)
    schedule.look()
    await until(lambda: engine.approvals)
    assert not [c for c in engine.desktop.calls if c[0] == "run_command"]


async def test_whoever_fits_best_is_somebody_who_can(plan):
    engine, schedule, _ = plan()
    for agent in engine.store.agents:
        agent["lastStatus"] = "ready" if agent["id"] == "agent-codex" else "offline"
    schedule.run_now(schedule.save(wish(agentId="auto"))["id"])
    assert engine.running()[0].agent["id"] == "agent-codex"


async def test_change_pause_and_delete(plan):
    engine, schedule, clock = plan()
    item = schedule.save(wish())
    assert schedule.save(wish(time="10:30"), item["id"]) is item and item["next"].endswith("T10:30:00")
    schedule.switch(item["id"], False)
    clock.now += timedelta(days=2)
    schedule.look()
    assert not engine.tasks and schedule.save(wish(time="07:00"), item["id"])["next"] == ""  # a change does not switch it on
    schedule.switch(item["id"], True)
    schedule.look()
    assert not engine.tasks and item["next"] == "2026-12-24T07:00:00"  # what was due in between is over
    schedule.delete(item["id"])
    assert schedule.items == [] and json.loads(engine.store.path.read_text())["schedule"] == []
    with pytest.raises(EngineError, match="not there"):
        schedule.delete(item["id"])


async def test_one_problem_does_not_end_all_later_ones(plan, monkeypatch, until):
    engine, plans, clock = plan()
    monkeypatch.setattr(schedule, "EVERY", 0.01)
    plans.save(wish())
    clock.now = MONDAY + timedelta(hours=1)
    save, problems = engine.store.save, [OSError("The disk is full.")]

    def full():
        if problems:
            raise problems.pop()
        save()

    engine.store.save = full
    watching = asyncio.create_task(plans.watch())
    await until(lambda: not problems and plans.items[0]["last"]["status"] == "completed")
    assert not watching.done() and len(engine.tasks) == 1
    watching.cancel()


async def test_there_is_a_limit(plan):
    _, schedule, _ = plan()
    for _ in range(50):
        schedule.save(wish())
    with pytest.raises(EngineError, match="50"):
        schedule.save(wish())


def test_a_file_that_was_changed_by_hand_does_not_stop_the_start(tmp_path, make_engine):
    store = Store(tmp_path)
    store.data["schedule"] = [{"id": "s"}, "x", {**wish(), "id": "good", "on": True, "next": "2026-12-22T09:00:00", "last": None, "catchUp": True}, {**wish(), "id": "bad", "on": True, "next": "soon", "last": None, "catchUp": True}]
    store.save()
    assert [i["id"] for i in Schedule(make_engine()).items] == ["good"]


async def test_the_user_hears_about_a_missed_one(make_engine):
    class Tray:
        told = []

        def notify(self, key, title, text, agent):
            self.told.append((title, text))

    engine = make_engine()
    news = News(engine, Tray())
    item, agent = {"id": "s", "task": "Tidy my downloads.", "last": {"summary": "Mochi is paused."}}, engine.store.agents[0]
    news.missed(item, agent)
    assert Tray.told == [("A scheduled task did not start", "Tidy my downloads. Mochi is paused.")]
    engine.store.data["settings"]["notify"] = "questions"
    news.missed(item, agent)
    assert len(Tray.told) == 1


async def test_over_http(make_engine, monkeypatch, until):
    async def check(_agent):
        return "ready", "ok"

    monkeypatch.setattr(providers, "check", check)
    engine = make_engine()
    app = create_app(engine, "secret", set(), None, "bridge")
    async with TestClient(TestServer(app)) as client:
        app[PORTS].add(client.port)
        assert (await client.post("/api/schedule", json=wish())).status == 401
        assert (await client.post("/api/schedule", json=wish(), headers={"Authorization": "Bearer bridge"})).status == 401  # not for other AI apps
        answer = await client.post("/api/schedule", json=wish(days=[]), headers=AUTH)
        assert answer.status == 400 and "one day" in (await answer.json())["error"]
        made = await (await client.post("/api/schedule", json=wish(), headers=AUTH)).json()
        path = f"/api/schedule/{made['id']}"
        assert (await client.put(path, json=wish(time="10:00"), headers=AUTH)).status == 200
        shown = (await (await client.get("/api/state", headers=AUTH)).json())["schedule"]
        assert len(shown) == 1 and shown[0]["time"] == "10:00" and shown[0]["taskId"] == shown[0]["waiting"] == ""
        assert (await client.post(f"{path}/off", headers=AUTH)).status == (await client.post(f"{path}/on", headers=AUTH)).status == 200
        assert (await client.post(f"{path}/run", headers=AUTH)).status == 200
        await until(lambda: engine.store.data["schedule"][0]["last"]["status"] == "completed")

        # Without its agent it stands still, and does not go to an agent of another account by itself.
        assert (await client.delete("/api/agents/agent-ollama", headers=AUTH)).status == 200
        item = engine.store.data["schedule"][0]
        assert not item["on"] and item["agentId"] == "" and item["next"] == ""
        assert (await client.post(f"{path}/on", headers=AUTH)).status == (await client.post(f"{path}/run", headers=AUTH)).status == 400
        assert (await client.delete(path, headers=AUTH)).status == 200
        assert app[SCHEDULE].items == []
