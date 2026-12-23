"""Web pages for small local models: what needs no model, and what is one short question."""

import pytest

from panechorus import parts, surfing
from panechorus.desktop import Element
from website import SHOP, Web


@pytest.fixture
def desktop():
    return Web()


@pytest.fixture
def engine(make_engine):
    """A small model that is only asked short questions. ``said`` has its answers by the word that the question is about."""
    def make(**said):
        engine = make_engine()
        engine.shortcuts, asked = True, []

        async def ask(agent, system, prompt, schema, image=None):
            from panechorus.providers import Reply
            fields = schema.get("properties", {})
            asked.append((next(iter(fields), ""), prompt))
            answer = next((v for k, v in said.items() if k in fields), None)
            assert answer is not None, f"Asked about the whole screen: {prompt[:300]}"
            return Reply(answer(prompt) if callable(answer) else answer, 10, 5)

        engine.ask, engine.asked = ask, asked
        return engine

    return make


def over(task):
    return lambda: task.status in ("completed", "failed", "denied", "stopped")


async def run(engine, until, text):
    task = engine.start_task("agent-ollama", text)
    await until(lambda: over(task)() or engine.approvals)
    return task


def told(desktop):
    """What is in the editors."""
    return [e[2] for h, item in desktop.open.items() if h not in desktop.at for e in item["elements"] if e[2]]


@pytest.mark.parametrize("text,expected", [
    ("Open shop.example.com and search for kites, then open the second result and write its price in Notepad",
     ["Open shop.example.com", "search for kites", "open the second result", "write its price in Notepad"]),
    ("Open the first result and go back", ["Open the first result", "go back"]),
    ("Open the first result, go back, open the third result", ["Open the first result", "go back", "open the third result"]),
    ("Compare north.example.com and south.example.com and write the difference in Notepad", ["open north.example.com", "open south.example.com", "write the difference in Notepad"]),
    ("Compare https://north.example.com with https://south.example.com", ["open https://north.example.com", "open https://south.example.com", "compare the two pages"]),
    ("Open a.dev, fill in the form with name Anna, email anna@example.org and message See you, and thanks, then click Send",
     ["Open a.dev", "fill in the form with name Anna, email anna@example.org and message See you, and thanks", "click Send"]),
])
def test_web_tasks_are_split(text, expected):
    assert parts.split(text) == expected


async def test_search_open_the_second_result_and_write_about_it(engine, desktop, until):
    engine = engine(text=lambda prompt: {"text": "42 euros"} if "Price: 42 euros" in prompt and "Price: 18" not in prompt else {"text": "wrong"})
    task = await run(engine, until, "Open shop.example.com and search for kites, then open the second result and write its price in Notepad")
    assert task.status == "completed" and told(desktop) == ["42 euros"], task.steps
    assert [name for name, _ in engine.asked] == ["text"]  # one short question for the whole task
    assert [s["action"] for s in task.steps] == ["open_url", "write_text", "press_keys", "click", "open_app", "write_text"]


async def test_the_name_is_the_one_of_the_opened_result(engine, desktop, until):
    """The page has the name of the shop as well, and a small model took that one."""
    engine = engine(text=lambda prompt: {"text": "Kite Falcon, 42 euros" if "name all of these: Kite Falcon" in prompt else "Its name is the Little shop, and its price is 42 euros."})
    task = await run(engine, until, "Open shop.example.com and search for kites, then open the second result and write its name and price in Notepad")
    assert task.status == "completed" and told(desktop) == ["Kite Falcon, 42 euros"], (task.steps, engine.asked)
    assert "Its name: Kite Falcon\n" in engine.asked[0][1]


@pytest.mark.parametrize("stubborn", [False, True])
async def test_the_name_in_a_small_window(engine, desktop, until, monkeypatch, stubborn):
    """There is more of the page below, so the page is asked first. On Windows the wrong name came in that way."""
    monkeypatch.setattr("website.SHOWN", 6)
    wrong, right = "Its name is the Little shop, and its price is 42 euros.", "Kite Falcon, 42 euros"

    def page(prompt):
        return {"on_page": "42 euros" in prompt, "answer": right if "has to have the name Kite Falcon" in prompt and not stubborn else wrong}
    engine = engine(on_page=page, text=lambda prompt: {"text": right if not stubborn or "name all of these: Kite Falcon" in prompt else wrong})
    task = await run(engine, until, "Open shop.example.com and search for kites, then open the second result and write its name and price in Notepad")
    assert task.status == "completed" and told(desktop) == [right], (task.steps, engine.asked)
    assert "on_page" in [kind for kind, _ in engine.asked] and all("Its name: Kite Falcon\n" in prompt for _, prompt in engine.asked)


async def test_two_results_are_compared(engine, desktop, until):
    engine = engine(text=lambda prompt: {"text": "Falcon costs more."} if "Price: 42" in prompt and "Price: 18" in prompt else {"text": "wrong"})
    task = await run(engine, until, f"Search {SHOP} for kites, open the first result, go back, open the second result, then write a comparison of both in Notepad")
    assert task.status == "completed" and told(desktop) == ["Falcon costs more."], (task.steps, engine.asked)


async def test_two_sites_are_compared(engine, desktop, until):
    engine = engine(on_page=lambda prompt: {"on_page": "80 euros" in prompt and "120 euros" in prompt, "answer": "The North Hotel is cheaper."})
    task = await run(engine, until, "Compare north.example.com and south.example.com")
    assert task.status == "completed" and task.summary == "The North Hotel is cheaper."


async def test_an_answer_further_down_the_page(engine, desktop, until):
    engine = engine(on_page=lambda prompt: {"on_page": "45 days" in prompt, "answer": "Within 45 days."})
    task = await run(engine, until, f"Open {SHOP}/help and tell me how long I can send things back")
    assert task.status == "completed" and task.summary == "Within 45 days."
    assert 1 <= sum(s["action"] == "scroll" for s in task.steps) <= 3


@pytest.mark.parametrize("title_last", [False, True])
@pytest.mark.parametrize("lines", range(5, 20))
async def test_an_answer_that_is_cut_off_at_the_edge(engine, desktop, until, monkeypatch, lines, title_last):
    """The question can be the last line that shows. A small model then takes an answer that belongs to another question."""
    desktop.title_last = title_last
    monkeypatch.setattr("website.SHOWN", lines)
    engine = engine(on_page=lambda prompt: {"on_page": True, "answer": "Within 45 days." if "45 days" in prompt else "From Monday to Friday."})
    task = await run(engine, until, f"Open {SHOP}/questions and tell me how long I can send things back")
    assert task.status == "completed" and task.summary == "Within 45 days.", task.steps


async def test_an_answer_that_needs_the_search_of_the_site(engine, desktop, until):
    engine = engine(on_page=lambda prompt: {"on_page": "65 euros" in prompt, "answer": "65 euros."}, words={"words": "Storm"})
    task = await run(engine, until, "How much is the Kite Storm on shop.example.com?")
    assert task.status == "completed" and task.summary == "65 euros." and ("write_text", "Storm") in desktop.calls


@pytest.mark.parametrize("which, name", [("first", "Swift"), ("second", "Falcon"), ("third", "Mini"), ("last", "Storm")])
@pytest.mark.parametrize("lines", [6, 7, 9])
async def test_results_are_counted_in_a_small_window(engine, desktop, until, monkeypatch, which, name, lines):
    monkeypatch.setattr("website.SHOWN", lines)  # so not all results show at once
    task = await run(engine(), until, f"Open shop.example.com and search for kites, then open the {which} result")
    assert task.status == "completed" and desktop.open[task.window.handle]["window"].title == f"Kite {name} - Little Shop", task.steps


@pytest.mark.parametrize("wish", ["How much is the Kite Storm on shop.example.com?", "How much is the kite storm on shop.example.com?"])
async def test_the_price_of_the_last_kite_in_the_list(engine, desktop, until, wish):
    """It is further down. Until then only the title and the search field have its name, and a small model takes the first price that it sees."""
    def first_price(prompt):
        page = prompt.split("</page>")[0]
        return {"on_page": "euros" in page, "answer": next((line for line in page.split("\n") if "euros" in line), "")}
    engine = engine(on_page=first_price, words={"words": "Kite Storm"})
    task = await run(engine, until, wish)
    assert task.status == "completed" and task.summary.startswith("65 euros"), engine.asked


@pytest.mark.parametrize("wish", ["Open shop.example.com and search for kites, then open the second result", "Open shop.example.com/help and tell me how long I can send things back"])
async def test_firefox_is_said_and_nothing_else_is_tried(engine, desktop, until, monkeypatch, wish):
    open_url = desktop.open_url

    def in_firefox(url, agents=frozenset(), window=0):
        found = open_url(url, agents, window)
        desktop.pages.discard(found.handle)
        found.process = "firefox"
        return found
    monkeypatch.setattr(desktop, "open_url", in_firefox)
    task = await run(engine(), until, wish)
    assert task.status == "failed" and "Firefox" in task.summary and {s["action"] for s in task.steps} <= {"open_url", "wait"}, task.steps


async def test_an_answer_behind_a_link(engine, desktop, until):
    engine = engine(on_page=lambda prompt: {"on_page": True, "answer": "Within 45 days." if "45 days" in prompt else "Within 30 days."}, words={"words": "returns"}, link={"link": "Help"})
    task = await run(engine, until, "How long can I send things back at shop.example.com?")
    assert task.status == "completed" and task.summary == "Within 45 days.", task.steps  # and not the 30 days that no page says


async def test_no_answer_is_not_made_up(engine, desktop, until):
    engine = engine(on_page={"on_page": True, "answer": "It costs $15.00."}, words={"words": "boats"}, link={"link": "none of these"})
    task = await run(engine, until, "What does a paper boat cost on shop.example.com?")
    assert task.status == "failed" and "could not find" in task.summary


async def test_a_form_is_filled_in_and_sending_it_is_asked(engine, desktop, until):
    engine = engine()
    task = await run(engine, until, f"Open {SHOP}/contact, fill in the form with name Anna, email anna@example.org and message See you, and thanks, then click Send")
    assert engine.approvals and not desktop.sent
    engine.decide(next(iter(engine.approvals)), True)
    await until(over(task))
    assert task.status == "completed" and desktop.sent == [{"Your name": "Anna", "E-mail": "anna@example.org", "Message": "See you, and thanks"}]


async def test_scrolling_and_links_by_name(engine, desktop, until):
    engine = engine(link=lambda prompt: {"link": "Kite Mini"})
    task = await run(engine, until, f"Open {SHOP}/help, scroll to Returns, scroll to the top, click Contact")
    assert task.status == "completed" and [c for c in desktop.calls if c[0] == "scroll"] == [("scroll", "down", "Returns"), ("scroll", "top", "")]
    assert any("Contact" in w.title for w in desktop.windows()) and not engine.asked
    task = await run(engine, until, f"Search {SHOP} for kites, then open the one for small children")
    assert task.status == "completed" and any("Kite Mini" in w.title for w in desktop.windows()) and len(engine.asked) == 1


async def test_without_a_page_nothing_changes(engine, desktop, until):
    engine = engine(text={"text": "Hello"})
    task = await run(engine, until, "Open Notepad and write a greeting")
    assert task.status == "completed" and told(desktop) == ["Hello"] and not desktop.at


def link(index, name, top, left=60, high=16):
    return Element(index, "Hyperlink", name, "", True, (left, top, left + 200, top + high))


def test_results_are_not_the_menu():
    menu = [link(1, "Home", 10), link(2, "News", 10, 150), link(3, "Sign in", 10, 240)]
    side = [link(10 + n, f"Category {n}", 60 + n * 20, 5) for n in range(8)]
    found = [e for n in range(4) for e in (link(20 + 3 * n, f"Result number {n}", 60 + n * 150, 220, 24), link(21 + 3 * n, "Homepage", 100 + n * 150, 220), link(22 + 3 * n, f"#tag{n}", 100 + n * 150, 300))]
    assert [e.name for e in surfing.results([*menu, *side, *found])] == [f"Result number {n}" for n in range(4)]
    assert [e.name for e in surfing.results([*menu, *side, *found], "category")] == [f"Category {n}" for n in range(8)]
    assert surfing.results([]) == []


def test_only_fields_that_are_there_are_filled_in():
    fields = [Element(1, "Edit", "First name"), Element(2, "Edit", "Last name"), Element(3, "Edit", "City")]
    assert [(f.name, t) for f, t in surfing.filled_in("first name: Jo, last name: Li and city is Bern", fields)] == [("First name", "Jo"), ("Last name", "Li"), ("City", "Bern")]
    assert surfing.filled_in("name Jo", fields) == []  # which of the two?
    assert surfing.filled_in("phone 123", fields) == []


def test_a_long_page_is_cut_to_what_the_question_is_about():
    page = "\n".join(["Page 'x':", *[f"Line {n} about nothing much at all" for n in range(300)], "Delivery takes 3 days", "The end"])
    cut = surfing.shorter(page, "how long does the delivery take", 600)
    assert "Delivery takes 3 days" in cut and len(cut) <= 600 and cut.startswith("Page 'x':")


def test_a_question_about_one_thing_in_a_list():
    page = "Page 'Kites':\nHome\nKite Swift\n18 euros\nDetails\nKite Falcon\n42 euros\nDetails\nKite Storm\n65 euros\nDetails\nThe end"
    assert surfing.to_the_point(page, "How much is the Kite Storm on shop.example.com?") == "Page 'Kites':\nKite Storm\n65 euros\nDetails"
    assert surfing.to_the_point(page, "How many kites are there?") == ""


def test_only_what_the_page_says_is_believed():
    page = "Bevy\n10,192,920 downloads\nVersion 0.20.1"
    assert surfing.believable("Bevy has 10192920 downloads.", page, "How many downloads?")
    assert not surfing.believable("It has 12 downloads.", page, "How many downloads?")
    assert not surfing.believable("The page does not contain information about that.", page, "Who made it?")
    assert not surfing.believable("", page, "Who made it?")
