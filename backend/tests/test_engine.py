import asyncio

import pytest

from fakes import step
from panechorus.actions import exact_schema
from panechorus.desktop import DesktopError, Element, Window
from panechorus.engine import EngineError, Task, _joined, all_done, finished_question, given_command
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


async def test_an_agent_waits_for_a_window_that_cannot_be_shared(make_engine, desktop, until):
    desktop.add("Shared", "notepad.exe", [("Button", "Start", "")])
    engine = make_engine(
        agent_ollama=[step("focus_window", "w1"), step("run_powershell", "Stop-Service x")],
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
        if "anyOf" in schema:
            offered.append([v["properties"]["action"]["enum"][0] for v in schema["anyOf"]])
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


async def test_one_agent_can_work_on_several_tasks_up_to_the_limit(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_powershell", "Stop-Service x")] * 3)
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
        agent_ollama=[step("open_app", "settings"), step("run_powershell", "Stop-Service x"), step("message_agent", "gemini", text="Almost done.")],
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
    engine = make_engine(agent_ollama=[step("open_app", "paint"), step("run_powershell", "Stop-Service x")])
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
        agent_ollama=[step("run_powershell", "Stop-Service x")], agent_gemini=[step("open_app", "paint")],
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
    await until(done(engine.start_task("agent-ollama", "Write a poem")))
    assert "notepad" in offered[0][0] and "notepad" not in offered[1][0] and "paint" in offered[1][0]
    assert "- Opened notepad." in checks[0]
    await until(done(engine.start_task("agent-ollama", "Run this PowerShell command: Get-Date")))
    assert offered[-1] == []


async def test_a_given_command_ends_the_task_once_it_ran(make_engine, desktop, until):
    engine = make_engine(agent_ollama=[step("run_powershell", "Get-Date"), step("run_powershell", "Remove-Item C:\\other.txt")])
    task = engine.start_task("agent-ollama", "Run this PowerShell command: Get-Date")
    await until(done(task))
    assert task.status == "completed" and [c[1] for c in desktop.calls if c[0] == "run_powershell"] == ["Get-Date"]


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
    schema = exact_schema(["run_powershell"], [], [], [], [], [], path)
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
        "agent_ollama": [step("focus_window", "w1"), step("run_powershell", "Stop-Service x"), step("write_text", element=1, text="I was here first")],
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
