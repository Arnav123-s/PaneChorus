import asyncio

import pytest

from fakes import step
from panechorus.engine import EngineError
from panechorus.providers import ProviderError


def done(task):
    return lambda: task.runner.done()


async def test_agent_opens_writes_and_reports(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[
        step("open_app", "notepad"), step("write_text", element=1, text="Hello"), step("finish", text="Wrote Hello."),
    ])
    task = engine.start_task("agent-ollama", "Write Hello in Notepad", "co_work")
    await until(done(task))
    assert (task.status, task.summary) == ("completed", "Wrote Hello.")
    assert desktop.calls == [("open_app", "notepad"), ("write_text", "Hello")]
    assert task.tokens == 360
    assert engine.store.data["sessions"][0]["steps"][1]["result"] == "Wrote 5 characters."
    assert "contains 'Hello'" in engine.ask.prompts[2][1]  # the model saw the real result


@pytest.mark.parametrize("mode", ["co_work", "control"])
async def test_risky_steps_wait_for_approval_in_every_mode(make_engine, desktop, until, mode):
    """The original app skipped this check in Co-Work, its default mode."""
    desktop.add("Mail", "outlook.exe", [("Button", "Send", "")])
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("click", element=1)])
    task = engine.start_task("agent-ollama", "Send the draft", mode)
    await until(lambda: engine.approvals)
    await asyncio.sleep(0.05)
    assert task.status == "awaiting_approval" and desktop.calls == []
    request = next(iter(engine.approvals.values()))
    assert request["riskCategory"] == "external_message"
    engine.decide(request["id"], True)
    await until(done(task))
    assert desktop.calls == [("click", "Send", mode == "control")]
    assert task.approvals == 1 and not engine.approvals


async def test_denied_step_never_runs(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_powershell", "Remove-Item C:\\x")])
    task = engine.start_task("agent-ollama", "Clean up", "co_work")
    await until(lambda: engine.approvals)
    engine.decide(next(iter(engine.approvals)), False)
    await until(done(task))
    assert task.status == "denied" and desktop.calls == []
    assert engine.store.data["sessions"][0]["status"] == "denied"


async def test_changed_screen_cancels_an_approved_click(make_engine, desktop, until):
    handle = desktop.add("Mail", "outlook.exe", [("Button", "Send", "")])
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("click", element=1)])
    task = engine.start_task("agent-ollama", "Send the draft")
    await until(lambda: engine.approvals)
    desktop.open[handle]["elements"][0] = ("Button", "Delete all", "")
    engine.decide(next(iter(engine.approvals)), True)
    await until(done(task))
    assert desktop.calls == [] and "screen changed" in task.steps[1]["result"]


async def test_replacing_the_users_own_text_asks_first(make_engine, desktop, until):
    desktop.add("diary.txt - Notepad", "notepad.exe", [("Document", "Text editor", "line one\nline two")])
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("write_text", element=1, text="x")])
    task = engine.start_task("agent-ollama", "Write x")
    await until(lambda: engine.approvals)
    assert desktop.calls == []
    engine.stop_task(task.id)
    await until(done(task))
    assert task.status == "stopped" and not engine.approvals


async def test_permissions_are_enforced(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad")])
    engine.store.agent("agent-ollama")["permissions"].update(virtualInput=False, readScreen=False)
    desktop.add("Bank statement", "msedge.exe", [])
    task = engine.start_task("agent-ollama", "Open notepad")
    await until(done(task))
    assert task.status == "failed" and desktop.calls == []
    assert "Bank statement" not in engine.ask.prompts[0][1]


async def test_agents_work_in_parallel_but_never_in_the_same_window(make_engine, desktop, until):
    desktop.add("Shared", "notepad.exe", [("Document", "Text", "")])
    engine = make_engine(
        agent_ollama=[step("focus_window", "w1"), step("run_powershell", "Stop-Service x")],
        agent_gemini=[step("focus_window", "w1")],
    )
    first = engine.start_task("agent-ollama", "a")
    await until(lambda: engine.approvals)
    second = engine.start_task("agent-gemini", "b")
    await until(done(second))
    assert "Shared" not in engine.ask.prompts[-1][1]
    assert second.steps[0]["status"] == "failed"
    with pytest.raises(EngineError):
        engine.start_task("agent-ollama", "again")
    with pytest.raises(EngineError):
        engine.start_task("agent-claude", "c", "control")
    engine.stop_all()
    await until(done(first))


async def test_moving_the_mouse_pauses_control_mode(make_engine, desktop, until):
    desktop.add("App", "app.exe", [("Button", "Bold", "")])
    desktop.override_once = True
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("click", element=1)])
    task = engine.start_task("agent-ollama", "Make it bold", "control")
    await until(lambda: task.status == "paused")
    assert desktop.calls == []
    engine.resume_task(task.id)
    await until(done(task))
    assert desktop.calls == [("click", "Bold", True)] and task.overrides == 1


async def test_guide_mode_never_acts(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad")])
    task = engine.start_task("agent-ollama", "Open notepad", "guide")
    await until(lambda: engine.approvals)
    assert next(iter(engine.approvals.values()))["kind"] == "guide"
    engine.decide(next(iter(engine.approvals)), True)
    await until(done(task))
    assert desktop.calls == [] and task.status == "completed"


async def test_loops_errors_and_limits_end_as_failures(make_engine, until):
    engine = make_engine(agent_ollama=[step("wait")] * 9, agent_gemini=[{"action": "nope"}] * 3)
    engine.store.data["settings"]["maxStepsPerTask"] = 1
    task = engine.start_task("agent-ollama", "wait")
    await until(done(task), 5)
    assert task.status == "failed" and "1 steps" in task.summary
    engine.store.data["settings"]["maxStepsPerTask"] = 20
    task = engine.start_task("agent-gemini", "x")
    await until(done(task))
    assert task.status == "failed" and "unusable" in task.summary

    async def broken(*_):
        raise ProviderError("Could not reach it.")

    engine.ask = broken
    task = engine.start_task("agent-claude", "x")
    await until(done(task))
    assert (task.status, task.summary) == ("failed", "Could not reach it.")


async def test_group_chat_asks_each_agent_separately(make_engine, desktop, until):
    engine = make_engine(
        agent_ollama=[{"text": "I can do it.", "proposedTask": "Open notepad"}],
        agent_gemini=[{"text": "Agreed.", "proposedTask": ""}],
    )
    await engine.chat("@ollama and @gemini, open notepad?")
    await until(lambda: not engine.chat_busy)
    messages = engine.store.data["messages"]
    assert [m["senderName"] for m in messages] == ["You", "Local Ollama", "Gemini"]
    assert [p[0] for p in engine.ask.prompts] == ["agent-ollama", "agent-gemini"]
    assert "I can do it." in engine.ask.prompts[1][1]
    assert desktop.calls == []  # a proposal does nothing until the user launches it
    task = engine.launch_proposal(messages[1]["id"])
    await until(done(task))
    with pytest.raises(EngineError):
        engine.launch_proposal(messages[1]["id"])


async def test_team_and_review(make_engine, desktop, until):
    engine = make_engine(
        agent_ollama=[{"tasks": [{"agent": "ollama", "task": "A"}, {"agent": "gemini", "task": "B"}, {"agent": "ghost", "task": "C"}]},
                      step("run_powershell", "Stop-Service x")],
        agent_claude=[{"verdict": "be_careful", "opinion": "This stops a service."}],
    )
    engine.store.data["routing"]["safetyReviewAgentId"] = "agent-claude"
    tasks = await engine.launch_team("A and B")
    assert [(t.agent["id"], t.text) for t in tasks] == [("agent-ollama", "A"), ("agent-gemini", "B")]
    await until(lambda: any(a["review"] for a in engine.approvals.values()))
    approval = next(iter(engine.approvals.values()))
    assert approval["review"]["verdict"] == "be_careful"
    assert not any(c[0] == "run_powershell" for c in desktop.calls)  # a review never approves
    engine.stop_all()
    await until(lambda: not engine.running())


async def test_models_are_steered_away_from_dead_ends(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[
        step("open_app", "notepad"), step("write_text", element=1, text="Hi"), step("write_text", element=1, text="Hi"),
        step("wait"),
    ])
    offered = []
    answer = engine.ask

    async def watch(agent, system, prompt, schema, image=None):
        offered.append(schema["properties"]["action"]["enum"])
        return await answer(agent, system, prompt, schema, image)

    engine.ask = watch
    task = engine.start_task("agent-ollama", "Write Hi")
    await until(done(task), 6)
    assert "write_text" not in offered[0] and "press_keys" not in offered[0] and "run_powershell" in offered[0]
    assert "write_text" in offered[1] and "focus_window" not in offered[1]  # there is no other window
    assert desktop.calls.count(("write_text", "Hi")) == 1  # the same text is not written twice
    assert "write_text" not in offered[3] and "write_text" in offered[4]  # not offered for one turn after that


async def test_a_risky_command_that_worked_is_not_asked_again(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_powershell", "Remove-Item x"), step("run_powershell", "Remove-Item x")])
    task = engine.start_task("agent-ollama", "Remove x")
    await until(lambda: engine.approvals)
    engine.decide(next(iter(engine.approvals)), True)
    await until(done(task))
    assert desktop.calls == [("run_powershell", "Remove-Item x")]
    assert task.approvals == 1 and "already ran" in task.steps[1]["result"]


@pytest.mark.parametrize("lend", [True, False])
async def test_co_work_asks_before_borrowing_the_mouse_or_keyboard(make_engine, desktop, until, lend):
    desktop.background_clicks = False
    engine = make_engine(agent_ollama=[
        step("open_app", "notepad"), step("click", element=2), step("press_keys", "ctrl+s"),
    ])
    task = engine.start_task("agent-ollama", "Close it", "co_work")
    await until(lambda: engine.approvals)
    asked = next(iter(engine.approvals.values()))
    assert asked["kind"] == "borrow" and "real mouse" in asked["reason"]
    assert desktop.calls == [("open_app", "notepad")]  # nothing was touched yet
    engine.decide(asked["id"], lend)
    if lend:
        await until(lambda: any(a != asked["id"] for a in engine.approvals))  # every time, not once for all
        engine.decide(next(iter(engine.approvals)), True)
    await until(done(task))
    assert task.status == "completed"  # keeping the mouse does not end the task
    used = [c[0] for c in desktop.calls[1:]]
    assert used == (["click", "press_keys"] if lend else [])


async def test_the_window_the_user_is_in_stays_theirs(make_engine, desktop, until):
    desktop.users = desktop.add("My letter", "notepad.exe", [("Document", "Text editor", "Dear")])
    engine = make_engine(agent_ollama=[step("focus_window", "w1")])
    task = engine.start_task("agent-ollama", "Look", "co_work")
    await until(done(task))
    assert "My letter" not in engine.ask.prompts[0][1]
    assert task.window is None and task.steps[0]["status"] == "failed"
