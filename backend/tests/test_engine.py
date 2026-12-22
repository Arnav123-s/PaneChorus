import asyncio
import json

import pytest

from fakes import step
from panechorus.actions import InvalidAction, exact_schema, parse_action
from panechorus.companion import PETS
from panechorus.desktop import DesktopError, Element, NotAnswering, UnavailableDesktop, Window
from panechorus.engine import EngineError, Task, _joined, all_done, described, finished_question, given_command, named_apps
from panechorus.providers import ProviderError
from panechorus.safety import SAFE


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
    engine = make_engine(agent_ollama=[step("run_command", "Remove-Item C:\\x")])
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


async def test_an_agent_waits_for_a_window_that_cannot_be_shared(make_engine, desktop, until):
    desktop.add("Shared", "notepad.exe", [("Button", "Start", "")])
    engine = make_engine(
        agent_ollama=[step("focus_window", "w1"), step("run_command", "Stop-Service x")],
        agent_gemini=[step("focus_window", "w1")],
    )
    first = engine.start_task("agent-ollama", "a")
    await until(lambda: engine.approvals)
    second = engine.start_task("agent-gemini", "press Start in Shared")
    await until(lambda: second.status == "waiting")
    assert "'Shared' (notepad.exe, in use by Local Ollama: focus it to work it out together)" in engine.ask.prompts[-1][1]
    assert second.window is None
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
                      step("run_command", "Stop-Service x")],
        agent_claude=[{"verdict": "be_careful", "opinion": "This stops a service."}],
    )
    engine.store.data["routing"]["safetyReviewAgentId"] = "agent-claude"
    tasks = await engine.launch_team("A and B")
    assert [(t.agent["id"], t.text) for t in tasks] == [("agent-ollama", "A"), ("agent-gemini", "B")]
    shown = {t["agentId"]: t for t in engine.state()["tasks"]}
    assert shown["agent-ollama"]["partners"] == ["agent-gemini"] and shown["agent-gemini"]["goal"] == "A and B"
    await until(lambda: any(a["review"] for a in engine.approvals.values()))
    approval = next(iter(engine.approvals.values()))
    assert approval["review"]["verdict"] == "be_careful"
    assert not any(c[0] == "run_command" for c in desktop.calls)  # a review never approves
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
        if "anyOf" in schema:
            offered.append([v["properties"]["action"]["enum"][0] for v in schema["anyOf"]])
        return await answer(agent, system, prompt, schema, image)

    engine.ask = watch
    task = engine.start_task("agent-ollama", "Write Hi")
    await until(done(task), 6)
    assert "write_text" not in offered[0] and "press_keys" not in offered[0] and "run_command" in offered[0]
    assert "write_text" in offered[1] and "focus_window" not in offered[1]  # there is no other window
    assert desktop.calls.count(("write_text", "Hi")) == 1  # the same text is not written twice
    assert "write_text" not in offered[3] and "write_text" in offered[4]  # not offered for one turn after that


async def test_a_risky_command_that_worked_is_not_asked_again(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_command", "Remove-Item x"), step("run_command", "Remove-Item x")])
    task = engine.start_task("agent-ollama", "Remove x")
    await until(lambda: engine.approvals)
    engine.decide(next(iter(engine.approvals)), True)
    await until(done(task))
    assert desktop.calls == [("run_command", "Remove-Item x")]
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


async def test_one_agent_can_work_on_several_tasks_up_to_the_limit(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_command", "Stop-Service x")] * 3)
    engine.store.data["settings"]["maxAgentsAtOnce"] = 2
    first, second = (engine.start_task("agent-ollama", x) for x in "ab")
    assert (first.name, second.name, second.tag) == ("Local Ollama", "Local Ollama (2)", "Ollama 2")
    with pytest.raises(EngineError, match="already working"):
        engine.start_task("agent-gemini", "c")
    with pytest.raises(EngineError, match="already working"):
        engine.start_all("c")
    with pytest.raises(EngineError, match="one real mouse"):
        engine.start_all("c", "control")
    engine.stop_all()
    await until(lambda: not engine.running())
    desktop.memory_is_low = True
    with pytest.raises(EngineError, match="low on memory"):
        engine.start_task("agent-ollama", "d")
    desktop.memory_is_low = False
    engine.store.agent("agent-gemini")["paused"] = True
    assert [t.agent["id"] for t in engine.start_all("e")] == ["agent-ollama", "agent-claude"]  # ready and not paused, two at most
    await until(lambda: engine.approvals)
    engine.stop_all()
    await until(lambda: not engine.running())


async def test_one_agent_can_be_paused_while_others_go_on(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("wait"), step("open_app", "notepad")], agent_gemini=[step("open_app", "paint")])
    held = engine.start_task("agent-ollama", "a")
    engine.pause_agent("agent-ollama", True)
    free = engine.start_task("agent-gemini", "b")
    await until(done(free))
    await until(lambda: held.status == "paused")
    asked = len(engine.ask.prompts)
    await asyncio.sleep(0.3)
    assert len(engine.ask.prompts) == asked and desktop.calls == [("open_app", "paint")]
    assert held.public()["pausedBy"] == "you"
    with pytest.raises(EngineError, match="paused"):
        engine.start_task("agent-ollama", "c")
    with pytest.raises(EngineError, match="Nobody"):
        await engine.chat("hi", chat_id=engine.save_chat("", "Only one", ["agent-ollama"])["id"])
    engine.pause_agent("agent-ollama", False)
    await until(done(held))
    assert held.status == "completed" and ("open_app", "notepad") in desktop.calls


async def test_agents_message_each_other_and_take_turns_when_they_clash(make_engine, desktop, until):
    desktop.single_window = "settings"
    desktop.add("Settings", "settings.exe", [("Button", "Sound", "")])
    engine = make_engine(
        agent_ollama=[step("open_app", "settings"), step("run_command", "Stop-Service x"), step("message_agent", "gemini", text="Almost done.")],
        agent_gemini=[step("open_app", "settings")],
    )
    first = engine.start_task("agent-ollama", "a")
    await until(lambda: engine.approvals)
    assert "message_agent" not in engine._possible(first)  # no reason to talk yet
    second = engine.start_task("agent-gemini", "b")
    await until(lambda: second.status == "waiting")
    assert second.window is None
    engine.decide(next(iter(engine.approvals)), True)
    await until(done(second))
    assert first.status == second.status == "completed" and second.window.handle == first.window.handle
    said = [(m["senderName"], m["to"], m["automatic"]) for m in engine.store.data["messages"]]
    assert said == [("Gemini", "Local Ollama", True), ("Local Ollama", "Gemini", False), ("Local Ollama", "Gemini", True)]
    prompts = {agent: prompt for agent, prompt in engine.ask.prompts}
    assert "I will go on there when you are done" in prompts["agent-ollama"] and "Almost done." in prompts["agent-gemini"]


async def test_an_agents_own_new_window_is_not_offered_to_others(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "paint"), step("run_command", "Stop-Service x")])
    first = engine.start_task("agent-ollama", "a")
    await until(lambda: engine.approvals)
    second = engine.start_task("agent-gemini", "b")
    await until(done(second))
    assert "Other windows: none" in engine.ask.prompts[-1][1]
    engine.stop_all()
    await until(done(first))


async def test_two_agents_waiting_for_each_other_do_not_hang(make_engine, desktop, until):
    engine = make_engine()
    a, b = (engine.start_task(x, "t") for x in ("agent-ollama", "agent-gemini"))
    a.window, b.window = desktop.open_app("one"), desktop.open_app("two")
    for window in desktop.open.values():
        window["elements"] = [("Button", "Go", "")]  # nothing that two agents could do together
    a.waiting_for = b
    with pytest.raises(DesktopError, match="waits for yours"):
        await engine._solve_clash(b, a.window, reused=True)
    engine.stop_all()


async def test_chats_with_chosen_members_stay_separate(make_engine, until):
    engine = make_engine(agent_gemini=[{"text": "Only me.", "proposedTask": ""}])
    chat = engine.save_chat("", "Gemini and me", ["agent-gemini", "gone"])
    assert chat["members"] == ["agent-gemini"]
    await engine.chat("Hello @ollama", chat_id=chat["id"])
    await until(lambda: not engine.chat_busy)
    assert [p[0] for p in engine.ask.prompts] == ["agent-gemini"]
    assert {m["chatId"] for m in engine.store.data["messages"]} == {chat["id"]}
    with pytest.raises(EngineError):
        engine.save_chat("", "Empty", [])
    engine.clear_chat("all")
    assert len(engine.store.data["messages"]) == 2
    engine.clear_chat(chat["id"], remove=True)
    assert [c["id"] for c in engine.store.data["chats"]] == ["all"] and not engine.store.data["messages"]


async def test_a_step_can_be_marked_as_the_last_one(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[
        {**step("open_app", "notepad"), "last": False}, {**step("write_text", element=1, text="Hi"), "last": True}, step("write_text", element=1, text="again"),
    ])
    task = engine.start_task("agent-ollama", "Write Hi")
    await until(done(task))
    assert task.status == "completed" and len(engine.ask.prompts) == 2 and "Wrote 2 characters" in task.summary


def test_the_exact_schema_only_allows_what_exists():
    schema = exact_schema(["open_app", "focus_window", "click", "write_text", "finish"], ["notepad"], [1, 2], [], ["Edit 'Name'"], [])
    by_name = {v["properties"]["action"]["enum"][0]: v["properties"] for v in schema["anyOf"]}
    assert list(by_name) == ["open_app", "focus_window", "write_text", "finish"]  # nothing to click, so no click
    assert by_name["focus_window"]["target"]["enum"] == ["w1", "w2"]
    assert by_name["write_text"]["element"]["enum"] == ["Edit 'Name'"] and by_name["write_text"]["text"]["minLength"] == 1


async def test_a_local_model_is_asked_whether_the_task_is_done(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad")], agent_gemini=[step("open_app", "paint")])
    engine.ask.finished = True
    local, hosted = engine.start_task("agent-ollama", "Open Notepad"), engine.start_task("agent-gemini", "Open Paint")
    await until(done(local))
    await until(done(hosted))
    asked = [agent for agent, _ in engine.ask.prompts]
    assert local.status == "completed" and asked.count("agent-ollama") == 1 and asked.count("agent-gemini") == 2


async def test_short_text_of_someone_else_is_not_replaced_without_asking(make_engine, desktop, until):
    desktop.add("Untitled - Notepad", "notepad.exe", [("Edit", "Text Editor", "Hello from me")])
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("write_text", element=1, text="milk")])
    task = engine.start_task("agent-ollama", "Write a list")
    await until(lambda: engine.approvals)
    assert next(iter(engine.approvals.values()))["riskCategory"] == "file_delete"
    engine.stop_all()
    await until(done(task))
    assert not [c for c in desktop.calls if c[0] == "write_text"]


async def test_windows_of_an_agent_that_just_finished_stay_its_own(make_engine, desktop, until):
    engine = make_engine(
        agent_ollama=[step("run_command", "Stop-Service x")], agent_gemini=[step("open_app", "paint")],
    )
    slow = engine.start_task("agent-ollama", "a")
    await until(lambda: engine.approvals)
    await until(done(engine.start_task("agent-gemini", "b")))
    engine.decide(next(iter(engine.approvals)), True)
    await until(done(slow))
    assert "Other windows: none" in [p for a, p in engine.ask.prompts if a == "agent-ollama"][-1]
    later = engine.start_task("agent-ollama", "c")  # a new task may use it
    await until(done(later))
    assert "Paint" in engine.ask.prompts[-1][1]


async def test_a_local_model_chooses_elements_by_name(make_engine, desktop, until):
    desktop.add("Calculator", "calculator.exe", [("Text", "0", ""), *[("Button", str(n), "") for n in range(9)], ("Button", "7", "")])
    engine = make_engine(agent_ollama=[
        step("focus_window", "w1"), {**step("click"), "element": "Button '7'"}, {**step("click"), "element": "Button '7' (number 2)"},
    ])
    task = engine.start_task("agent-ollama", "Click 7")
    await until(done(task))
    assert [c[1] for c in desktop.calls if c[0] == "click"] == ["7", "7"]
    screen = engine.ask.prompts[1][1]
    assert "\nButton '7'\n" in screen and "Button '7' (number 2)" in screen and "[9]" not in screen


async def test_a_failed_check_does_not_end_the_task(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("finish", text="Opened.")])
    answer = engine.ask

    async def ask(agent, system, prompt, schema, image=None):
        if "parts" in schema.get("properties", {}):
            raise ProviderError("returned HTTP 500")
        return await answer(agent, system, prompt, schema, image)

    engine.ask = ask
    task = engine.start_task("agent-ollama", "Open Notepad")
    await until(done(task))
    assert (task.status, task.summary) == ("completed", "Opened.")


async def test_a_local_model_is_not_offered_the_app_it_has_open(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("finish", text="Done.")])
    answer, offered, checks = engine.ask, [], []

    async def ask(agent, system, prompt, schema, image=None):
        if "anyOf" in schema:
            offered.append([v["properties"]["target"]["enum"] for v in schema["anyOf"] if v["properties"]["action"]["enum"] == ["open_app"]])
        else:
            checks.append(prompt)
        return await answer(agent, system, prompt, schema, image)

    engine.ask = ask
    await until(done(engine.start_task("agent-ollama", "Draw a tree")))
    assert "notepad" in offered[0][0] and "notepad" not in offered[1][0] and "paint" in offered[1][0]
    assert "- Opened notepad." in checks[0]
    await until(done(engine.start_task("agent-ollama", "Run this PowerShell command: Get-Date")))
    assert offered[-1] == []


async def test_a_given_command_ends_the_task_once_it_ran(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_command", "Get-Date"), step("run_command", "Remove-Item C:\\other.txt")])
    task = engine.start_task("agent-ollama", "Run this PowerShell command: Get-Date")
    await until(done(task))
    assert task.status == "completed" and [c[1] for c in desktop.calls if c[0] == "run_command"] == ["Get-Date"]


def offered_to(engine, text, **state):
    task = Task("t", engine.store.agents[0], text, "co_work", "user")
    for name, value in state.items():
        setattr(task, name, value)
    return engine._sensible_apps(task)


async def test_small_models_are_only_offered_what_fits_the_task(make_engine):
    engine = make_engine()
    notepad = Window(5, "Untitled - Notepad", "notepad.exe")
    assert offered_to(engine, "Open Notepad and write Hi") == ["notepad"]
    assert offered_to(engine, "Open Notepad and write Hi", window=notepad, apps={5: "notepad"}) == []
    assert offered_to(engine, "Open Notepad, then open Calculator", windows=[notepad], apps={5: "notepad"}) == ["calculator"]
    assert offered_to(engine, "Switch to the window with shared-notes in its title.") == []
    assert len(offered_to(engine, "Write a poem")) > 5


def test_the_check_reads_only_clear_answers():
    assert all_done({"parts": [{"part": "a", "done": True}]})
    for bad in ({}, {"parts": []}, {"parts": "yes"}, {"parts": [{"part": "a", "done": True}, {"part": "b"}]}):
        assert not all_done(bad)
    asked = finished_question("Open Calculator, then click 7, then finish", ["Opened calculator."], "Calculator", [])
    assert asked.startswith("Task: Open Calculator, then click 7\n") and "- Opened calculator." in asked


def test_only_an_exact_command_is_taken_literally():
    path = "Remove-Item 'C:\\Users\\me\\old notes.txt'"
    assert given_command(f"Run this PowerShell command: {path}") == path
    for text in ("Run this command: delete my old notes", f"Run this command: {path} and then open Notepad", "Open Notepad"):
        assert given_command(text) == ""
    schema = exact_schema(["run_command"], [], [], [], [], [], path)
    assert schema["anyOf"][0]["properties"]["target"]["enum"] == [path]


async def test_switching_to_a_window_is_checked_by_its_title(make_engine, desktop, until):
    desktop.add("Budget.xlsx - Excel", "excel.exe", [("Button", "Save", "")])
    desktop.add("shared-notes.txt - Notepad", "notepad.exe", [("Edit", "Text Editor", "")])
    text = "Switch to the window with shared-notes in its title. Nothing else."
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("focus_window", "w1"), step("fail", text="Wrong window.")])
    task = engine.start_task("agent-ollama", text)
    await until(done(task))
    assert task.status == "completed" and task.window.title.startswith("shared-notes") and len(task.steps) == 2


async def test_writing_the_same_again_ends_only_a_plain_writing_task(make_engine, desktop, until):
    again = [step("open_app", "notepad"), *[step("write_text", element=1, text="milk")] * 2]
    for text, steps in (("Open Notepad and write milk", 3), ("Open Notepad, write milk, then save it", 4), ("Open Notepad and Paint, and write milk", 4)):
        engine = make_engine(agent_ollama=[*again, step("wait")])
        task = engine.start_task("agent-ollama", text)
        await until(done(task))
        assert (task.status, len(task.steps)) == ("completed", steps), text


async def test_exactly_given_text_ends_the_task_once_it_is_written(make_engine, desktop, until):
    desktop.add("shared-notes.txt - Notepad", "notepad.exe", [("Edit", "Text Editor", "")])
    switch = "Switch to the window with shared-notes in its title, then write: I was here"
    write = step("write_text", element=1, text="I was here")
    cases = [  # task, first step, does the text end it?
        (switch, step("focus_window", "w1"), True),
        ("Open Notepad and write the sentence: I was here", step("open_app", "notepad"), True),
        ("Open Notepad and write: I was here, then save it", step("open_app", "notepad"), False),
        ("Open Notepad, click Close, then write: I was here", step("open_app", "notepad"), False),
        ("Open Paint and Notepad and write: I was here", step("open_app", "notepad"), False),
        (switch.replace("shared-notes", "budget"), step("focus_window", "w1"), False),
    ]
    for text, first, ends in cases:
        engine = make_engine(agent_ollama=[first, write, step("wait")])
        task = engine.start_task("agent-ollama", text)
        await until(done(task))
        assert (task.status, len(task.steps)) == ("completed", 2 if ends else 3), text
        desktop.open = {h: w for h, w in list(desktop.open.items())[:1]}
        desktop.open[100]["elements"] = [("Edit", "Text Editor", "")]


async def test_a_small_model_that_gives_up_after_a_good_step_is_asked_once_to_go_on(make_engine, desktop, until):
    desktop.add("shared-notes.txt - Notepad", "notepad.exe", [("Edit", "Text Editor", "")])
    text = "Switch to the window with shared-notes in its title, then write: I was here"
    give_up = step("fail", text="Could not find the window.")
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), give_up, step("write_text", element=1, text="I was here")])
    task = engine.start_task("agent-ollama", text)
    await until(done(task))
    assert task.status == "completed"
    assert "shared-notes.txt" in task.steps[1]["result"]

    engine = make_engine(agent_ollama=[step("focus_window", "w1"), give_up, step("wait"), give_up])
    task = engine.start_task("agent-ollama", "Find the window with invoices")
    await until(done(task))
    assert (task.status, task.summary) == ("failed", "Could not find the window.")  # the second time it is believed

    engine = make_engine(agent_ollama=[give_up])
    task = engine.start_task("agent-ollama", "Do something impossible")
    await until(done(task))
    assert (task.status, len(task.steps)) == ("failed", 0)


SHARED = "Switch to the window with shared-notes in its title, then write: "


async def shared_document(make_engine, desktop, until, text="", **script):
    """Two agents need the same document. The first one is in it when the second one comes."""
    desktop.add("shared-notes.txt - Notepad", "notepad.exe", [("Document", "Text", text)])
    engine = make_engine(**{
        "agent_ollama": [step("focus_window", "w1"), step("run_command", "Stop-Service x"), step("write_text", element=1, text="I was here first")],
        "agent_gemini": [step("focus_window", "w1"), step("write_text", element=1, text="Me too")],
    } | script)
    first = engine.start_task("agent-ollama", SHARED + "I was here first")
    await until(lambda: engine.approvals)
    return engine, first


async def test_agents_that_need_the_same_document_agree_and_work_in_it_together(make_engine, desktop, until):
    engine, first = await shared_document(make_engine, desktop, until, text="Notes of the user")
    second = engine.start_task("agent-gemini", SHARED + "Me too")
    await until(done(second))  # without waiting for the first one
    assert second.status == "completed" and first in engine.running()
    assert desktop.open[100]["elements"][0][2] == "Notes of the user\nMe too"
    engine.decide(next(iter(engine.approvals)), True)
    await until(done(first))
    assert desktop.open[100]["elements"][0][2] == "Notes of the user\nMe too\nI was here first"
    assert engine.ask.asked[0] == "agent-ollama" and "Me too" in engine.ask.asked[2]
    said = [(m["senderName"], m["to"], m["automatic"]) for m in engine.store.data["messages"]]
    assert said == [("Gemini", "Local Ollama", True), ("Local Ollama", "Gemini", False)]
    assert engine.store.data["messages"][1]["text"] == "Let us both write in it."


async def test_agents_still_find_a_solution_when_no_model_answers(make_engine, desktop, until):
    engine, first = await shared_document(make_engine, desktop, until)
    engine.pause_agent("agent-ollama", True)  # a paused agent stands still, so its model is not asked
    first.snapshot = None  # it was only just looking at the window: that must not make the other one wait
    second = engine.start_task("agent-gemini", SHARED + "Me too")
    await until(done(second))
    assert second.status == "completed" and desktop.open[100]["elements"][0][2] == "Me too"
    assert not hasattr(engine.ask, "asked") and engine.store.data["messages"][1]["automatic"]
    engine.stop_all()
    await until(done(first))


async def test_agents_can_agree_on_an_own_window(make_engine, desktop, until):
    engine, first = await shared_document(make_engine, desktop, until, agent_gemini=[step("focus_window", "w1"), step("open_app", "notepad")])
    engine.ask.solution = {"solution": "own_window", "message": "I need this one, sorry."}
    second = engine.start_task("agent-gemini", "Write a poem")  # not about exactly that document
    await until(done(second))
    assert engine.ask.asked[1] == ["together", "own_window"]
    assert second.status == "completed" and second.window.handle != first.window.handle
    assert "I need this one, sorry. Open your own window" in second.steps[0]["result"]
    engine.stop_all()
    await until(done(first))


async def test_agents_that_may_not_talk_wait_instead(make_engine, desktop, until):
    engine, first = await shared_document(make_engine, desktop, until)
    engine.store.agent("agent-gemini")["permissions"]["messageAgents"] = False
    second = engine.start_task("agent-gemini", SHARED + "Me too")
    await until(lambda: second.status == "waiting")
    assert engine.store.data["messages"] == [] and not second.shared
    engine.stop_all()
    await until(done(first))


async def test_text_of_a_teammate_that_finished_stays_too(make_engine, desktop, until):
    engine = make_engine(
        agent_ollama=[step("focus_window", "w1"), step("write_text", element=1, text="from a"), step("finish", text="ok")],
        agent_gemini=[step("run_command", "Get-Date"), step("focus_window", "w1"), step("write_text", element=1, text="from b"), step("finish", text="ok")],
    )
    handle = desktop.add("notes.txt - Notepad", "notepad.exe", [("Edit", "Text Editor", "")])
    second = engine.start_task("agent-gemini", "b", "co_work")
    gate, ask = asyncio.Event(), engine.ask

    async def later(agent, *rest):
        if agent["id"] == "agent-gemini":
            await gate.wait()
        return await ask(agent, *rest)

    engine.ask = later
    first = engine.start_task("agent-ollama", "a", "co_work")
    await until(lambda: first not in engine.running())
    gate.set()
    await until(lambda: second not in engine.running())
    assert first.status == second.status == "completed", second.steps
    assert desktop.open[handle]["elements"][0][2] == "from a\nfrom b"
    await engine.close()


async def test_a_field_that_is_missing_for_a_moment_is_looked_for_again(make_engine, desktop, until):
    """Seen on Windows while a teammate wrote in it."""
    engine, first = await shared_document(make_engine, desktop, until)
    look, missed = desktop.snapshot, []

    def snapshot(handle, owner):
        shot = look(handle, owner)
        if second.shared and second.runner and engine._writing.get(handle) and engine._writing[handle].locked() and not missed:
            missed.append(shot)
            return type(shot)(shot.window, [], False)
        return shot

    second = engine.start_task("agent-gemini", SHARED + "Me too")
    desktop.snapshot = snapshot
    await until(done(second))
    assert missed and desktop.open[100]["elements"][0][2] == "Me too"
    assert not any("gone" in s["result"] for s in second.steps)


@pytest.mark.parametrize("what", ["snapshot", "screenshot"])
async def test_an_agent_keeps_its_window_when_it_cannot_be_read_for_a_moment(make_engine, desktop, until, what):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("wait"), step("write_text", element=1, text="Hi"), step("finish")])
    engine.store.data["settings"]["snapshotMode"] = "active_window"
    engine.store.agent("agent-ollama")["supportsVision"] = True
    look, failed = getattr(desktop, what), []

    def read(*args, **kwargs):
        if not failed and desktop.open:
            failed.append(True)
            raise NotAnswering("It does not answer right now.") if what == "snapshot" else DesktopError("Pictures are not allowed.")
        return look(*args, **kwargs)

    setattr(desktop, what, read)
    task = engine.start_task("agent-ollama", "Write Hi")
    await until(done(task))
    assert failed and task.status == "completed" and desktop.open[100]["elements"][0][2] == "Hi", task.steps


def test_a_shared_text_never_loses_a_part():
    def joined(value, mine, text, kind="Document", rect=(0, 0, 300, 200)):
        return _joined(Element(1, kind, "Text", value, rect=rect), mine, text)

    assert joined("", "", "a") == ("a", "a")
    assert joined("theirs", "", "mine") == ("theirs\nmine", "mine")
    assert joined("theirs\r\nmine", "mine", "mine, better") == ("theirs\nmine, better", "mine, better")
    assert joined("mine\ntheirs", "mine", "new") == ("new\ntheirs", "new")
    assert joined("theirs", "", "theirs\nmine") == ("theirs\nmine", "mine")  # the model repeated all of it
    assert joined("mine", "mine", "") == ("", "")
    with pytest.raises(DesktopError, match="Another agent uses that field"):
        joined("theirs", "", "mine", "Edit", (0, 0, 300, 24))
    with pytest.raises(DesktopError, match="too long"):
        joined("x" * 20_000, "", "mine")


async def test_pointers_can_be_switched_off_for_one_agent_or_all(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("click", element=2)] + [step("wait")] * 3)
    desktop.background_clicks = False
    task = engine.start_task("agent-ollama", "Click a button")
    await until(lambda: engine.approvals)
    shown = engine.overlay.pointers
    assert shown.keys() == {task.id}
    engine.show_pointer("agent-ollama", False)
    assert not shown and task.status == "awaiting_approval"  # at once, and it works on
    engine.show_pointer("agent-ollama", True)
    assert shown.keys() == {task.id}
    engine.store.data["settings"]["showPointers"] = False
    engine.settings_changed()
    assert not shown
    engine.stop_all()
    await until(done(task))


async def test_the_pointer_shows_what_the_agent_really_does(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[
        step("open_app", "notepad"), step("write_text", element=1, text="Milk and eggs"), step("run_command", "rm old.txt"), step("wait"), step("finish"),
    ])
    task = engine.start_task("agent-ollama", "Write milk and eggs, then run rm old.txt")
    await until(lambda: engine.approvals)
    assert engine.overlay.shown[-1] == ("ask", "")
    engine.pause_agent("agent-ollama", True)
    engine.decide(next(iter(engine.approvals)), True)
    await until(lambda: engine.overlay.shown[-1] == ("nap", ""))
    engine.pause_agent("agent-ollama", False)
    await until(done(task))
    did = [doing for doing, _ in engine.overlay.shown]
    assert ("type", "Milk") in engine.overlay.shown
    assert [d for i, d in enumerate(did) if d != "think" and d != (did[i - 1] if i else "")] == ["type", "ask", "nap", "run"]


async def test_it_opens_apps_and_writes_by_hand(make_engine, desktop, until):
    text = "Milk\nEggs and bread\nCall the plumber before noon"
    engine = make_engine(agent_ollama=[step("open_app", "calc"), step("open_app", "notepad"), step("write_text", element=1, text=text), step("finish")])
    engine.store.data["settings"]["byHand"] = True
    task = engine.start_task("agent-ollama", "Write my list")
    await until(done(task), 15)
    menus, name = engine.overlay.menus, "Notepad" if desktop.system == "windows" else "Text Editor"
    assert ("Calculator", True) in menus and menus[-1] is None and menus[-2] == (name, True)  # pressed, then closed
    assert [typed for typed, _ in menus[menus.index(None) + 1:-2]] == [name[:n] for n in range(len(name) + 1)]
    assert [call[0] for call in desktop.calls if call[0] == "open_app"] == ["open_app"] * 2
    wrote = [call[1] for call in desktop.calls if call[0] == "write_text"]
    assert wrote[-1] == text and 3 <= len(wrote) <= 6 and all(text.startswith(part) for part in wrote)
    assert len([p for p in engine.ask.prompts if p[0] == "agent-ollama"]) <= 4  # not one question more to the model


async def test_it_does_not_write_over_what_somebody_types_meanwhile(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("write_text", element=1, text="one two three four five six"), step("finish")])
    engine.store.data["settings"]["byHand"] = True
    write = desktop.write_text

    def write_with_user(owner, index, text, *rest):
        result = write(owner, index, text, *rest)
        if text == "one two three":
            elements = desktop.open[desktop.owners[owner]]["elements"]
            elements[index - 1] = (*elements[index - 1][:2], text + " and me")
        return result

    desktop.write_text = write_with_user
    task = engine.start_task("agent-ollama", "Count")
    await until(done(task), 10)
    failed = next(s for s in task.steps if s["status"] == "failed")
    assert "Somebody else wrote" in failed["result"]
    assert any(e[2].endswith("and me") for w in desktop.open.values() for e in w["elements"])


async def test_an_unknown_app_or_hidden_pointers_need_no_menu(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("finish")])
    engine.store.data["settings"].update(byHand=True, showPointers=False)
    await until(done(engine.start_task("agent-ollama", "Open it")))
    assert engine.overlay.menus == []


async def test_guide_mode_points_even_with_pointers_off(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("click", element=1)])
    desktop.add("Paint", "mspaint.exe", [("Button", "Brush", "")])
    engine.store.data["settings"]["showPointers"] = False
    task = engine.start_task("agent-ollama", "Show me the brush", "guide")
    await until(lambda: engine.approvals)
    if next(iter(engine.approvals.values()))["title"].startswith("Switch"):
        engine.decide(next(iter(engine.approvals)), True)
        await until(lambda: any("Brush" in a["title"] for a in engine.approvals.values()))
    assert engine.overlay.pointers[task.id][3] is True
    engine.stop_all()
    await until(done(task))


async def test_card_shows_the_oldest_question_and_takes_the_answer(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_command", "Remove-Item C:\\a")], agent_gemini=[step("run_command", "Remove-Item C:\\b")])
    first = engine.start_task("agent-ollama", "Clean up a")
    await until(lambda: engine.approvals)
    second = engine.start_task("agent-gemini", "Clean up b")
    await until(lambda: len(engine.approvals) == 2)
    overlay = engine.overlay
    assert overlay.card["taskId"] == first.id and overlay.card["canRemember"] is False  # deleting asks every time
    old = overlay.card["id"]
    overlay.answer(old, "always")
    await until(lambda: overlay.card and overlay.card["taskId"] == second.id)
    assert not first.allowed and not first.always_borrow
    overlay.answer(old, "yes")  # a late click on the old card approves nothing else
    await asyncio.sleep(0.05)
    assert second.status == "awaiting_approval"
    engine.store.data["settings"]["askStyle"] = "hidden"
    engine.settings_changed()
    assert overlay.card is None and engine.approvals
    engine.store.data["settings"]["askStyle"] = "pet"
    engine.settings_changed()
    assert overlay.card["style"] == "pet"
    overlay.answer(overlay.card["id"], "no")
    await until(lambda: second.status == "denied")
    assert overlay.card is None
    assert [c for c in desktop.calls if c[0] == "run_command"] == [("run_command", "Remove-Item C:\\a")]
    engine.stop_all()
    await until(done(first))


async def test_allowed_for_the_task_asks_only_once(make_engine, desktop, until):
    desktop.background_clicks = False
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("click", element=2), step("press_keys", "ctrl+s"), step("finish", text="ok")])
    task = engine.start_task("agent-ollama", "Close it")
    await until(lambda: engine.approvals)
    engine.decide(next(iter(engine.approvals)), True, remember=True)
    await until(done(task))
    assert [c[0] for c in desktop.calls] == ["open_app", "click", "press_keys"]


async def test_allowed_setting_changes_do_not_cover_other_risks(make_engine, desktop, until):
    desktop.add("Settings", "systemsettings.exe", [("CheckBox", "Night light", ""), ("CheckBox", "Dark", ""), ("Button", "Uninstall", "")])
    engine = make_engine(agent_ollama=[step("focus_window", "w1")] + [step("click", element=n) for n in (1, 2, 3)])
    task = engine.start_task("agent-ollama", "Change the display")
    await until(lambda: engine.approvals)
    engine.decide(next(iter(engine.approvals)), True, remember=True)
    await until(lambda: any("Uninstall" in a["title"] for a in engine.approvals.values()))
    assert [c[1] for c in desktop.calls if c[0] == "click"] == ["Night light", "Dark"]
    assert next(iter(engine.approvals.values()))["canRemember"] is False
    engine.stop_all()
    await until(done(task))


async def test_waiting_for_a_pause_in_the_users_typing_does_not_hold_up_others(make_engine, desktop, until):
    desktop.background_clicks = False
    engine = make_engine(
        agent_ollama=[step("open_app", "notepad"), step("click", element=2), step("finish", text="ok")],
        agent_gemini=[step("open_app", "calculator"), step("write_text", element=1, text="Hi"), step("finish", text="ok")],
    )
    one = engine.start_task("agent-ollama", "Close it")
    await until(lambda: engine.approvals)
    desktop.idle = 0  # the user is typing
    engine.decide(next(iter(engine.approvals)), True)
    other = engine.start_task("agent-gemini", "Write Hi")
    await until(done(other))
    assert other.status == "completed" and not one.runner.done() and not any(c[0] == "click" for c in desktop.calls)
    desktop.idle = 5000
    await until(done(one))
    assert any(c[0] == "click" for c in desktop.calls)


async def test_agents_do_not_minimize_a_window_that_is_not_theirs(make_engine, desktop, until):
    desktop.add("notes.txt - Notepad", "notepad.exe", [("Document", "Text editor", ""), ("Button", "Minimize", "")])
    engine = make_engine(agent_ollama=[step("focus_window", "w1"), step("click", element=2), step("finish", text="ok")])
    task = engine.start_task("agent-ollama", "Write in notes")
    await until(done(task))
    assert not any(c[0] == "click" for c in desktop.calls)
    engine.ask.answers["agent-ollama"] = [step("focus_window", "w1"), step("click", element=2), step("finish", text="ok")]
    task = engine.start_task("agent-ollama", "Minimize notes")
    await until(done(task))
    assert any(c[0] == "click" for c in desktop.calls)


async def test_agents_know_who_else_is_here_but_not_what_the_user_does(make_engine, desktop, until):
    desktop.users = desktop.add("My diary - Word", "winword.exe", [("Document", "Page", "secret thoughts")])
    engine = make_engine(agent_gemini=[step("open_app", "calculator")] + [step("wait")] * 9, agent_claude=[step("finish", text="ok")], agent_ollama=[step("finish", text="ok")])
    other = engine.start_task("agent-gemini", "Add up the invoices")
    await until(lambda: other.window)
    for agent in ("agent-claude", "agent-ollama"):
        await until(done(engine.start_task(agent, "Write a poem")))
    cloud, local = (next(p for a, p in engine.ask.prompts if a == name) for name in ("agent-claude", "agent-ollama"))
    for prompt in (cloud, local):
        assert "- Gemini: working, its own window (calculator.exe)" in prompt and "The user: working in winword.exe" in prompt
        assert "diary" not in prompt and "secret" not in prompt
    assert "Add up the invoices" in cloud and "Add up the invoices" not in local
    engine.stop_all()
    await until(done(other))


async def test_a_small_model_cannot_be_done_before_it_wrote_the_given_text(make_engine, desktop, until):
    handle = desktop.add("notes.txt - Notepad", "notepad.exe", [("Document", "Text editor", "")])
    engine = make_engine(agent_ollama=[
        step("focus_window", "w1"), step("finish", text="Done."), step("write_text", element=1, text="Hello there"), step("finish", text="Done."),
    ])
    task = engine.start_task("agent-ollama", "Switch to the window with notes in its title, then write: Hello there")
    await until(done(task))
    assert task.status == "completed" and desktop.open[handle]["elements"][0][2] == "Hello there"
    engine.ask.answers["agent-ollama"] = [step("finish", text="No.")] * 3  # it can still end
    task = engine.start_task("agent-ollama", "Open Notepad and write: Hi")
    await until(done(task))
    assert task.runner.done()


async def test_an_agent_chooses_its_own_name_and_pet(make_engine):
    engine = make_engine(
        agent_gemini=[{"name": "Pixel the Great", "pet": "frog"}, {"name": "Nova", "pet": "dragon"}],
        agent_claude=[{"name": "PaneChorus", "pet": "dog"}, {"name": "pixel!", "pet": "dog"}],
    )
    gemini, claude = engine.store.agent("agent-gemini"), engine.store.agent("agent-claude")
    await engine.introduce("agent-gemini")
    assert (gemini["name"], gemini["shortTag"], gemini["pet"]) == ("Pixel", "Pixel", "frog")
    # Its name stands on every request, so it may not be the name of the app or of a colleague.
    for _ in range(2):
        await engine.introduce("agent-claude")
        assert (claude["name"], claude["pet"]) == ("Claude", "dog")
    await engine.introduce("agent-gemini")
    assert gemini["name"] == "Nova" and gemini["pet"] in PETS
    with pytest.raises(EngineError):
        await engine.introduce("nobody")


async def test_everybody_picks_a_name_and_none_is_used_twice(make_engine, until):
    engine = make_engine(
        agent_gemini=[{"name": "Pixel", "others": ["Nova", "Juno"], "pet": "frog"}],
        agent_claude=[{"name": "pixel", "others": ["You", "Nova", "Milo", "Fern"], "pet": "dog"}],
    )
    for agent in engine.store.agents:
        agent["lastStatus"] = "ready" if agent["id"] in ("agent-gemini", "agent-claude", "agent-ollama") else "unknown"
    engine.store.agent("agent-ollama")["namedBy"] = "you"
    assert await engine.introduce_all() == 2
    gemini, claude = engine.store.agent("agent-gemini"), engine.store.agent("agent-claude")
    names = [gemini["name"], *gemini["nicknames"], claude["name"], *claude["nicknames"]]
    assert sorted(names) == ["Fern", "Juno", "Milo", "Nova", "Pixel"] and engine.store.agent("agent-ollama")["name"] == "Local Ollama"
    assert await engine.introduce_all() == 0  # they keep them
    # Working on several things at once, it has another name for each. When these run out, a number.
    engine.ask.answers["agent-gemini"] = [step("wait")] * 40
    tasks = [engine.start_task("agent-gemini", f"Task {n}") for n in range(4)]
    seen = [t.name for t in tasks]
    assert seen[:1 + len(gemini["nicknames"])] == [gemini["name"], *gemini["nicknames"]] and len(set(seen)) == 4
    engine.stop_all()
    await until(lambda: not engine.running())


async def test_the_pointer_and_the_history_say_which_model_it_was(make_engine, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("finish", text="Done.")] * 2)
    answer = engine.ask

    async def named(*question):
        reply = await answer(*question)
        reply.model = "tiny-model:latest"
        return reply

    engine.ask = named
    task = engine.start_task("agent-ollama", "Open Notepad")
    await until(done(task))
    assert engine.store.data["sessions"][0]["model"] == "tiny-model:latest"
    assert any("· tiny-model" in label for label in engine.overlay.labels)
    engine.store.data["settings"]["showModels"] = False
    engine.overlay.labels.clear()
    await until(done(engine.start_task("agent-ollama", "Open Notepad")))
    assert engine.overlay.labels and not any("tiny-model" in label for label in engine.overlay.labels)


INSTALL = step("run_command", "Set-Volume -NewFileSystemLabel X")  # not on the read-only list, so somebody has to allow it


def ranked(engine, **powers):
    engine.store.agent("agent-claude")["rank"] = "manager"
    engine.store.data["settings"]["rankPowers"] = {"submanager": [], "manager": ["admin_shell"], "head": [], **powers}


async def test_a_manager_answers_for_the_user(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[INSTALL, INSTALL, step("finish", text="Done.")], agent_claude=[
        {"answer": "no", "reason": "Not needed."}, {"answer": "yes", "reason": "It fits."},
    ])
    ranked(engine)
    task = engine.start_task("agent-ollama", "Name the drive X", "co_work")
    await until(done(task))
    assert task.status == "completed" and not engine.approvals and task.approvals == 0
    assert [s["status"] for s in task.steps[:2]] == ["denied", "completed"] and task.steps[1]["answeredBy"] == "Claude"
    assert [c for c in desktop.calls if c[0] == "run_command"] == [("run_command", INSTALL["target"])]  # only after the yes
    said = [(m["senderId"], m["text"][:4]) for m in engine.store.data["messages"]]
    assert said == [("agent-ollama", "May "), ("agent-claude", "No. "), ("agent-ollama", "May "), ("agent-claude", "Yes.")]


@pytest.mark.parametrize("why", ["unsure", "broken", "same rank", "no power", "paused", "payment", "own files", "demoted meanwhile"])
async def test_everything_a_manager_may_not_decide_goes_to_the_user(make_engine, desktop, until, why):
    target = {"payment": "Start-Process buy-now", "own files": "Set-Content ~/.panechorus/state.json x"}.get(why, INSTALL["target"])
    engine = make_engine(agent_ollama=[step("run_command", target)], agent_claude=[{"answer": "ask_the_user" if why == "unsure" else "yes", "reason": "Hm."}])
    ranked(engine, **({"manager": ["system_config"]} if why == "no power" else {}))
    claude, plain = engine.store.agent("agent-claude"), engine.ask
    claude["paused"] = why == "paused"
    if why == "same rank":
        engine.store.agent("agent-ollama")["rank"] = "manager"

    async def ask(agent, *rest):
        if agent is claude and why == "broken":
            raise ProviderError("offline")
        if agent is claude and why == "demoted meanwhile":
            claude["rank"] = "helper"
        return await plain(agent, *rest)

    engine.ask = ask
    task = engine.start_task("agent-ollama", "Do it", "co_work")
    await until(lambda: engine.approvals)
    assert not any(c[0] == "run_command" for c in desktop.calls)
    engine.decide(next(iter(engine.approvals)), False)
    await until(done(task))
    assert task.status == "denied"


async def test_a_manager_who_says_no_twice_is_not_asked_again(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_command", f"Set-Volume {n}") for n in range(3)], agent_claude=[{"answer": "no", "reason": ""}] * 3)
    ranked(engine)
    engine.start_task("agent-ollama", "Do it", "co_work")
    await until(lambda: engine.approvals)
    assert len(engine.ask.answers["agent-claude"]) == 1
    engine.stop_all()


async def test_a_head_agent_can_propose_work_for_another_in_a_chat(make_engine, desktop, until):
    engine = make_engine(agent_claude=[{"text": "Ollama can do it.", "proposedTask": "Open Notepad", "proposedFor": "ollama"}])
    engine.store.agent("agent-claude")["rank"] = "head"
    await engine.chat("@claude who opens Notepad?")
    await until(lambda: not engine.chat_busy)
    task = engine.launch_proposal(engine.store.data["messages"][-1]["id"])
    assert task.agent["id"] == "agent-ollama"
    engine.stop_all()


@pytest.mark.parametrize("text,label,detour", [
    ("Switch to the window with notes in its title, then write: Hello", "MenuItem 'File > Open...'", True),
    ("Open Notepad and write hello", "MenuItem 'File > Open...'", True),
    ("Open the text editor and write hello", "MenuItem 'File > Open\u2026'", True),
    ("Open notes.txt in Notepad and write hello", "MenuItem 'File > Open...'", False),
    ("Write hello and print it", "MenuItem 'File > Print...'", False),
    ("Switch to the window with shared-notes in its title, then write: Hello", "MenuItem 'File > Open Recent > Clear History'", True),
    ("Change the font", "MenuItem 'View > Select Font...'", False),
])
def test_a_small_model_that_should_write_does_not_wander_into_menus(make_engine, text, label, detour):
    engine = make_engine(agent_ollama=[])
    task = type("T", (), {"text": text, "last_text": ""})()
    assert engine._detour(task, label) is detour
    task.last_text = "hello"  # written, so for example saving may come next
    assert engine._detour(task, label) is False


@pytest.mark.parametrize("text,written,only", [
    ("Open Notepad and write a shopping list with milk, eggs and bread", "", True),
    ("Open Notepad and write a shopping list with milk, eggs and bread", "milk", False),
    ("Write how much free space there is into Notepad", "", False),
    ("Run a command and write down what it says", "", False),
    ("Work out 3 times 4", "", False),
])
def test_a_small_model_that_should_write_runs_no_commands(make_engine, text, written, only):
    engine = make_engine(agent_ollama=[])
    assert engine._only_writes(type("T", (), {"text": text, "last_text": written})()) is only


@pytest.mark.parametrize("text,app,title,now", [
    ("Open Notepad and write a shopping list with milk", "notepad", "Untitled - Notepad", True),
    ("Open Notepad, write Hello, then open Calculator", "notepad", "Untitled - Notepad", True),
    ("Switch to the window with shared-notes in its title, then write: Hi", "", "shared-notes.txt - Notepad", True),
    ("Switch to the window with shared-notes in its title, then write: Hi", "", "Other - Notepad", False),
    ("Open Calculator and Notepad and write Hi", "notepad", "Untitled - Notepad", False),  # one of them is still missing
    ("Open Notepad, click File > New, then write Hi", "notepad", "Untitled - Notepad", False),
    ("Tell me what is on the screen", "notepad", "Untitled - Notepad", False),
    ("Write down what the weather is", "notepad", "Untitled - Notepad", False),
    ("Write a two-line poem about teamwork.", "notepad", "Untitled - Notepad", True),  # a chat offer that names no app
    ("Write a two-line poem about teamwork.", "", "Other - Notepad", False),  # not a window that it opened
])
async def test_a_small_model_writes_when_the_place_for_its_text_is_open(make_engine, desktop, text, app, title, now):
    engine = make_engine(agent_ollama=[])
    handle = desktop.add(title, "notepad.exe", [("Edit", "Text Editor", ""), ("MenuItem", "File > Save", "")])
    window = desktop.open[handle]["window"]
    task = Task("t", engine.store.agent("agent-ollama"), text, "co_work", "studio")
    task.window, task.apps = window, {window.handle: app} if app else {}
    task.snapshot = desktop.snapshot(handle, "t")
    task.windows, task.labels = [], {"Edit 'Text Editor'": 1, "MenuItem 'File > Save'": 2}
    assert engine._writes_now(task) is now
    possible = json.dumps(engine._schema(task))
    assert ('"finish"' in possible, '"wait"' in possible) == (not now, not now)
    engine._add_step(task, parse_action(step("write_text", element=1, text="Hi")), SAFE, "failed", "No.")
    assert not engine._writes_now(task)  # it may look for another way


def test_a_small_model_opens_the_second_app_and_runs_no_command_for_it(make_engine):
    engine = make_engine(agent_ollama=[])
    for text, commands in (("Open Notepad, write Hello, then open Calculator", False), ("Open Notepad and write how much free space there is", True)):
        task = Task("t", engine.store.agent("agent-ollama"), text, "co_work", "studio")
        task.windows, task.apps, task.last_text = [], {5: "notepad"}, "Hello"
        offered = json.dumps(engine._schema(task))
        assert ("run_command" in offered) is commands


def test_a_small_model_runs_no_command_before_the_editor_is_open(make_engine):
    engine = make_engine(agent_ollama=[])
    task = Task("t", engine.store.agent("agent-ollama"), "Open Notepad and write the sentence: My pointer can be hidden", "co_work", "studio")
    task.windows = []
    assert "run_command" not in json.dumps(engine._schema(task)) and "open_app" in json.dumps(engine._schema(task))


async def test_a_small_model_does_not_stop_after_half_of_the_task(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), {**step("write_text", element=1, text="Hello"), "last": True}, step("finish"), step("open_app", "calculator"), step("finish")])
    engine.ask.finished = True  # it would say so itself
    task = engine.start_task("agent-ollama", "Open Notepad, write Hello, then open Calculator")
    await until(done(task))
    assert task.status == "completed" and [c[1] for c in desktop.calls if c[0] == "open_app"] == ["notepad", "calculator"]
    assert any(s["result"] == "You are not done: calculator is not open yet. Open it now." for s in task.steps)


async def test_a_small_model_is_not_done_before_it_wrote(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("finish"), step("write_text", element=1, text="Water the plants")])
    engine.ask.finished = True  # it would say so itself
    task = engine.start_task("agent-ollama", "Open the text editor and write a short to-do list for today")
    await until(done(task))
    assert task.status == "completed" and ("write_text", "Water the plants") in desktop.calls
    assert any(s["result"] == "You are not done: nothing is written yet. Write it now." for s in task.steps)


@pytest.mark.parametrize("wish", ["click the button 7", "press the 7 button"])
async def test_a_small_model_is_not_done_before_it_clicked(make_engine, desktop, until, wish):
    engine = make_engine(agent_ollama=[step("open_app", "calculator"), step("finish", text="It shows 7."), step("click", element=1), step("finish", text="ok")])
    engine.ask.finished = True  # it would say so itself
    task = engine.start_task("agent-ollama", f"Open Calculator, then {wish}, then finish")
    await until(done(task))
    assert task.status == "completed" and any(c[0] == "click" for c in desktop.calls)
    assert any(s["result"] == "You are not done: the button '7' is not clicked yet. Click it now." for s in task.steps)


async def test_a_small_model_goes_on_after_an_answer_that_was_cut_off(make_engine, desktop, until):
    """One answer that was cut off is no reason to give up."""
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("finish"), step("write_text", element=1, text="Together")])
    offered, answer, free = [], engine.ask, []

    async def watch(agent, system, prompt, schema, image=None):
        if "anyOf" in schema:
            free.append(agent.get("temperature", 0))
            offered.append([v["properties"]["action"]["enum"][0] for v in schema["anyOf"]])
            if len(offered) == 2:
                raise InvalidAction("Too long.")
        return await answer(agent, system, prompt, schema, image)

    engine.ask = watch
    task = engine.start_task("agent-ollama", "Write down what the weather is")
    await until(lambda: ("write_text", "Together") in desktop.calls)
    assert "fail" in offered[1] and "fail" not in offered[2]
    assert free[:4] == [0, 0, 0.6, 0]  # the same question again would only give the same answer
    assert not {"finish", "fail", "wait"} & set(offered[3])  # it said that it was done, with nothing written


def test_a_small_model_that_should_open_an_app_leaves_the_users_document_alone(make_engine, desktop):
    engine = make_engine(agent_ollama=[])
    notes = desktop.open[desktop.add("my-notes.txt - Notepad", "notepad.exe", [("Edit", "Text Editor", "")])]["window"]
    mine = desktop.open[desktop.add("Untitled - Notepad", "notepad.exe", [("Edit", "Text Editor", "")])]["window"]
    task = Task("t", engine.store.agent("agent-ollama"), "Open Notepad, write Hello, then open Calculator", "co_work", "studio")
    task.windows = [notes, mine]
    assert engine._sensible_windows(task) == []
    task.opened = {mine.handle}
    assert engine._sensible_windows(task) == [2]  # its own one, to go back to
    task.text = "Switch to the window with my-notes in its title"
    assert 1 in engine._sensible_windows(task)


async def test_a_small_model_that_only_says_the_poem_still_has_to_write_it(make_engine, desktop, until):
    poem = "A team is strong when all belong."
    engine = make_engine(agent_ollama=[step("finish", text=poem), step("open_app", "notepad"), step("write_text", element=1, text=poem)])
    engine.ask.finished = True  # it would say so itself
    task = engine.start_task("agent-ollama", "Write a two-line poem about teamwork.")
    await until(done(task))
    assert task.status == "completed" and ("write_text", poem) in desktop.calls
    assert task.steps[0]["result"] == "You are not done: nothing is written yet. Open notepad and write it there."


async def test_a_small_model_stays_in_the_editor_that_it_chose(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("write_text", element=1, text="Together")])
    offered, answer = [], engine.ask

    async def watch(agent, system, prompt, schema, image=None):
        if "anyOf" in schema:
            offered.append([v["properties"]["action"]["enum"][0] for v in schema["anyOf"]])
        return await answer(agent, system, prompt, schema, image)

    engine.ask = watch
    engine.start_task("agent-ollama", "Write a two-line poem about teamwork.")
    await until(lambda: ("write_text", "Together") in desktop.calls)
    assert "open_app" in offered[0] and "open_app" not in offered[1] and "write_text" in offered[1]


@pytest.mark.parametrize("words,offers", [("None", False), ("none.", False), ("N/A", False), ("", False), ("No task", False), ("Open Notepad", True)])
async def test_no_offer_is_no_offer_in_words_either(make_engine, until, words, offers):
    engine = make_engine(agent_ollama=[{"text": "Hello.", "proposedTask": words}])
    await engine.chat("@ollama hi")
    await until(lambda: not engine.chat_busy)
    assert bool(engine.store.data["messages"][1].get("proposal")) is offers


def test_there_is_always_something_to_answer():
    shapes = exact_schema(["open_app", "click"], [], [], [], [], [])["anyOf"]
    assert [s["properties"]["action"]["enum"] for s in shapes] == [["wait"]]


def test_menus_are_told_in_few_words():
    elements = [Element(1, "Edit", "Text Editor", "Hi"), Element(2, "MenuItem", "File > New", ""), Element(3, "MenuItem", "File > Save", "", enabled=False),
                Element(4, "MenuItem", "File > Recent > Clear", ""), Element(5, "MenuItem", "File", ""), Element(6, "Button", "OK", "")]
    assert described(elements) == [
        "[1] Edit 'Text Editor' contains 'Hi'", "MenuItems in 'File': [2] 'New', [3] 'Save' (disabled)", "MenuItems in 'File > Recent': [4] 'Clear'",
        "[5] MenuItem 'File'", "[6] Button 'OK'"]


async def test_an_agent_opens_its_apps_on_its_own_desktop_if_there_is_one(make_engine, desktop, until):
    class Rooms:
        names, visiting, moved, broken = {}, "", [], False

        def put(self, handle, key, name):
            if self.broken:
                raise DesktopError("No.")
            self.moved.append((desktop.open[handle]["window"].title, key, name))

        def keys(self):
            return ["team"] if self.moved else []

        def tidy(self):
            pass

        has = lambda self, handle: ""  # noqa: E731

    desktop.rooms = Rooms()
    engine = make_engine(agent_ollama=[step("open_app", "notepad"), step("finish", text="Done.")] * 4)
    agent = engine.store.agent("agent-ollama")
    for where, mode in (("mine", "co_work"), ("own", "co_work"), ("own", "guide"), ("team", "co_work")):
        agent["desktop"], desktop.rooms.broken = where, False
        engine.ask.answers["agent-ollama"] = [step("open_app", "notepad"), step("finish", text="Done.")]
        task = engine.start_task("agent-ollama", "Open Notepad", mode)
        await until(lambda: engine.approvals or done(task)())
        engine.stop_all()
        await until(done(task))
    assert [m[1:] for m in desktop.rooms.moved] == [("agent-ollama", "Local Ollama"), ("team", "Agents")]
    assert engine.state()["rooms"]["open"][0]["key"] == "team"
    desktop.rooms.broken = True  # then it works where the user is, and says so
    engine.ask.answers["agent-ollama"] = [step("open_app", "notepad"), step("finish", text="Done.")]
    task = engine.start_task("agent-ollama", "Open Notepad")
    await until(done(task))
    assert task.status == "completed" and "on the user's desktop: No." in task.steps[0]["result"]


async def test_a_desktop_that_is_ready_later_is_found_without_a_restart(make_engine, desktop):
    engine, told = make_engine(), []
    engine.on_change = lambda: told.append(engine.state()["desktopAvailable"])
    first, second = UnavailableDesktop("Not ready yet."), UnavailableDesktop("Still not ready.")
    first.again, second.again = lambda: second, lambda: desktop
    engine.desktop = first
    with pytest.raises(EngineError, match="Not ready yet"):
        engine.start_task("agent-ollama", "Open Notepad")
    await engine.find_desktop(pause=0.01)
    assert engine.desktop is desktop and told == [True]

    engine.desktop = UnavailableDesktop("Desktop control needs Windows 10 or 11, or Linux.")
    await asyncio.wait_for(engine.find_desktop(pause=0.01), 1)  # nothing to wait for
    assert not engine.desktop.available


async def test_agents_on_a_mac_hear_about_its_own_apps_and_keys(make_engine, desktop, until):
    desktop.system = "mac"
    engine, heard = make_engine(agent_ollama=[step("finish")]), []
    ask = engine.ask

    async def listen(agent, system, prompt, schema, image=None):
        heard.append(system)
        return await ask(agent, system, prompt, schema, image)

    engine.ask = listen
    await until(done(engine.start_task("agent-ollama", "Think about something")))
    assert not any(word in heard[0] for word in ("Windows PC", "PowerShell", "ctrl+s")) and "a real Mac" in heard[0] and "TextEdit" in heard[0] and "cmd+s" in heard[0]
    assert named_apps("Write it in TextEdit, then open the Finder and Safari") == ["notepad", "explorer", "browser"]


async def test_a_mac_works_soon_after_the_user_allowed_it(make_engine):
    engine = make_engine()
    allowed = engine.desktop
    engine.desktop = UnavailableDesktop("Not allowed yet.")
    engine.desktop.again, engine.desktop.longest = lambda: tries.pop(0), 0.01
    tries = [engine.desktop, engine.desktop, engine.desktop, allowed]
    await asyncio.wait_for(engine.find_desktop(pause=0.01, longest=60), 1)
    assert engine.desktop is allowed and not tries
