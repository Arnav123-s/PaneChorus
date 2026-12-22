"""How the engine lets an agent work on web pages. The browser itself is tested in test_linux_web.py and test_windows_web.py."""

from fakes import step

from panechorus.actions import Action, parse_action
from panechorus.safety import classify
from test_engine import done

PAGE = [("Edit", "Search", ""), ("Button", "Go", ""), ("Hyperlink", "First result", "")]


def hosted(engine):
    """A big model somewhere else, which plans for itself."""
    engine.store.agents[0]["endpoint"] = "https://models.example/v1"
    return engine


def browser(desktop):
    handle = desktop.add("Shop", "chrome.exe", list(PAGE))
    desktop.pages.add(handle)
    look = desktop.snapshot

    def snapshot(where, owner):
        found = look(where, owner)
        found.below = where in desktop.pages
        return found

    desktop.snapshot = snapshot
    return handle


async def test_a_search_needs_no_question_but_other_forms_do(make_engine, desktop, until):
    handle = browser(desktop)
    engine = hosted(make_engine(agent_ollama=[
        step("focus_window", "w1"), step("write_text", element=1, text="kites"), step("press_keys", "enter"), step("press_keys", "enter"), step("finish", text="Found."),
    ]))
    task = engine.start_task("agent-ollama", "Search for kites in the shop")
    await until(lambda: engine.approvals or done(task)())
    assert [s["status"] for s in task.steps][:3] == ["completed"] * 3, task.steps  # Enter right after writing into the search field
    assert task.steps[3]["riskCategory"] == "external_message"  # but not a second time, when anything could have the keyboard
    assert ("press_keys", "enter") in desktop.calls and handle in desktop.pages
    engine.stop_task(task.id)
    await until(done(task))

    desktop.open[handle]["elements"][0] = ("Edit", "Comment", "")
    engine = hosted(make_engine(agent_ollama=[step("focus_window", "w1"), step("write_text", element=1, text="kites"), step("press_keys", "enter")]))
    task = engine.start_task("agent-ollama", "Search for kites in the shop")
    await until(lambda: engine.approvals)
    engine.stop_task(task.id)
    await until(done(task))


async def test_an_agent_keeps_its_notes_after_it_left_the_page(make_engine, desktop, until):
    browser(desktop)
    engine = hosted(make_engine(agent_ollama=[step("focus_window", "w1", thought="The kite costs 12 euros."), step("wait"), step("finish", text="12 euros.")]))
    task = engine.start_task("agent-ollama", "Find the price of a kite")
    await until(done(task))
    assert "you noted: The kite costs 12 euros." in engine.ask.prompts[-1][1]


async def test_scrolling_on_is_not_going_in_circles(make_engine, desktop, until):
    handle = browser(desktop)
    down = desktop.scroll

    def scroll(where, *how):
        desktop.open[handle]["elements"][2] = ("Hyperlink", f"Result {len(desktop.calls)}", "")
        return down(where, *how)

    desktop.scroll = scroll
    engine = hosted(make_engine(agent_ollama=[step("focus_window", "w1"), *[step("scroll", "down")] * 6, step("finish", text="Seen it all.")]))
    task = engine.start_task("agent-ollama", "Read the whole page of the shop")
    await until(done(task))
    assert task.status == "completed" and sum(c[0] == "scroll" for c in desktop.calls) == 6
    assert "the page goes on below: use scroll" in engine.ask.prompts[-1][1]

    desktop.scroll = down  # nothing new comes any more
    engine = hosted(make_engine(agent_ollama=[step("focus_window", "w1"), *[step("scroll", "down")] * 6]))
    task = engine.start_task("agent-ollama", "Read the whole page of the shop")
    await until(done(task))
    assert task.status == "failed" and "repeating" in task.summary


async def test_an_agent_goes_on_in_its_own_browser_window(make_engine, desktop, until):
    engine = hosted(make_engine(agent_ollama=[step("open_url", "https://shop.example/a?x=1&y=2"), step("open_url", "https://shop.example/b"), step("finish", text="Done.")]))
    opened = desktop.open_url

    def open_url(url, agents=frozenset(), window=0):
        found = opened(url, agents, window)
        desktop.pages.add(found.handle)
        return found

    desktop.open_url = open_url
    task = engine.start_task("agent-ollama", "Compare the two pages of shop.example")
    await until(done(task))
    assert task.status == "completed" and len(desktop.open) == 1


def test_words_to_scroll_to_can_be_in_either_place():
    for given, wanted in (({"target": "down"}, ("down", "")), ({"target": "", "text": "Prices"}, ("down", "Prices")), ({"target": "Prices"}, ("down", "Prices")), ({"target": "Bottom"}, ("bottom", ""))):
        action = parse_action({"action": "scroll", **given})
        assert (action.target, action.text) == wanted


def test_reading_how_to_install_something_is_not_installing_it():
    click = Action("click", element=1)
    assert classify(click, element_name="Install Cargo", element_type="Hyperlink", process="chrome").category == "none"
    assert classify(click, element_name="Install Cargo", element_type="Button", process="chrome").category == "system_config"
    assert classify(click, element_name="Install and pay", element_type="Hyperlink", process="chrome").category == "external_message"
    assert classify(click, element_name="Install", element_type="Hyperlink", process="setup.exe").category == "system_config"


async def test_writing_into_a_label_is_not_a_reason_to_ask_for_the_keyboard(make_engine, desktop, until):
    desktop.add("Notes", "notepad.exe", [("Text", "Warning", ""), ("Document", "Text editor", "")])
    engine = hosted(make_engine(agent_ollama=[
        step("focus_window", "w1"), step("write_text", element=1, text="Hi"), step("write_text", element=2, text="Hi"), step("finish", text="Written."),
    ]))
    task = engine.start_task("agent-ollama", "Write Hi in Notes")
    await until(lambda: engine.approvals or done(task)())
    assert task.status == "completed" and "[2] 'Text editor'" in task.steps[1]["result"]
    assert [c for c in desktop.calls if c[0] == "write_text"] == [("write_text", "Hi")]
