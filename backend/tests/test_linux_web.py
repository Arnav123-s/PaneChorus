"""Agents in a real browser window on Linux: a small website, Chrome, and a user who goes on typing."""

import asyncio
import os
import shutil
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from shop import Shop
from test_linux import close, desktop, user, wait_for  # noqa: F401  (skips this file as well where there is no desktop)

from panechorus.desktop import DesktopError, Window
from panechorus.desktop.linux import _Screen
from panechorus.providers import Reply

CHROME = next((path for name in ("google-chrome", "chromium", "chromium-browser") if (path := shutil.which(name))), None)
if not CHROME:
    assert not os.environ.get("PANECHORUS_MUST_HAVE_DESKTOP"), "Chrome is missing."
    pytest.skip("needs Chrome or Chromium", allow_module_level=True)

@pytest.fixture
def shop():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def chrome(tmp_path, monkeypatch):
    """A browser without questions about itself, and with nothing from other tests."""
    start = tmp_path / "bin" / "google-chrome"
    start.parent.mkdir()
    root = "--no-sandbox" if os.getuid() == 0 else ""
    start.write_text(f'#!/bin/sh\nexec {CHROME} --user-data-dir={tmp_path}/profile --no-first-run --no-default-browser-check --test-type --window-size=900,700 {root} "$@"\n')
    start.chmod(0o755)
    monkeypatch.setenv("PATH", f"{start.parent}:/usr/bin:/bin")
    monkeypatch.setattr("panechorus.desktop.linux.APPS", {"browser": [["google-chrome", "--new-window", "--force-renderer-accessibility"]]})
    return start


def see(desktop, window):
    return desktop.snapshot(window.handle, "t")


def find(desktop, window, kind, name):
    elements = see(desktop, window).elements
    return next((e.index for e in elements if e.type == kind and e.name == name), None) or pytest.fail(f"No {kind} {name!r} in {[(e.type, e.name) for e in elements]}")


class Typing:
    """The user types with the real keyboard all the time."""

    def __init__(self, pause=0.05):
        self.typed, self.on, self.pause = "", True, pause
        self.hands = threading.Thread(target=self._work, daemon=True)
        self.hands.start()

    def _work(self):
        screen = _Screen()
        while self.on:
            for char in "my own words ":
                screen.type(char)
                self.typed += char
                time.sleep(self.pause)

    def stop(self):
        self.on = False
        self.hands.join()
        time.sleep(0.4)
        return self.typed


def go_through_the_shop(desktop, window, shop):
    """Search, scroll, open a result, go back, go to an address, as an agent does it."""
    desktop.write_text("t", find(desktop, window, "Edit", "Search"), "red kite")
    desktop.press_keys(window.handle, "enter")
    first = see(desktop, window)
    names = [e.name for e in first.elements]
    assert first.window.title.startswith("red kite by price") and "red kite number 1" in names and "red kite number 60" not in names
    assert first.below and not first.above

    desktop.scroll(window.handle, "down")
    second = [e.name for e in see(desktop, window).elements]
    assert "red kite number 1" not in second and not {n for n in names if "number" in n and n in second} - {names[-3], names[-2], names[-1]}
    desktop.scroll(window.handle, "down", "kite number 40")
    assert "red kite number 40" in [e.name for e in see(desktop, window).elements]
    with pytest.raises(DesktopError, match="not on this page"):
        desktop.scroll(window.handle, "down", "blue whale")
    desktop.scroll(window.handle, "bottom")
    last = see(desktop, window)
    assert last.above and not last.below and "end of the page" in desktop.scroll(window.handle, "down")

    desktop.click("t", find(desktop, window, "Hyperlink", "red kite number 60"), False, 28)
    assert "All about red kite 60" in [e.name for e in see(desktop, window).elements]
    desktop.press_keys(window.handle, "alt+left")
    assert see(desktop, window).window.title.startswith("red kite by price")

    before = {w.handle for w in desktop.windows()}
    assert desktop.open_url(f"{shop}/search?q=big%20ball&sort=size", frozenset(), window.handle).handle == window.handle
    assert see(desktop, window).window.title.startswith("big ball by size") and {w.handle for w in desktop.windows()} == before


@pytest.mark.parametrize("installed, used", [({"firefox", "google-chrome"}, "google-chrome"), ({"firefox", "chromium"}, "chromium"), ({"firefox"}, "firefox")])
def test_agents_use_a_browser_that_they_can_work_in(desktop, monkeypatch, installed, used):
    started = []
    monkeypatch.setattr("panechorus.desktop.linux.shutil.which", lambda name: f"/usr/bin/{name}" if name in installed else None)
    monkeypatch.setattr(desktop, "_launch", lambda command, agents: started.append(command) or desktop.windows()[0])
    monkeypatch.setattr(desktop, "windows", lambda: [Window(1, "x", "x", (0, 0, 1, 1))])
    monkeypatch.setattr(desktop, "_window", lambda handle: desktop.windows()[0])
    monkeypatch.setattr(desktop, "_in_browser", lambda handle: False)
    desktop.open_url("https://shop.example.com")
    assert started[0][0] == used


@pytest.mark.parametrize("place", ["beside", "covered", "minimized"])
def test_an_agent_uses_a_website_while_the_user_types(desktop, user, chrome, shop, place):
    letter, path = user
    window = desktop.open_url(shop)
    screen = _Screen()
    assert window.process in ("chrome", "chromium", "chromium-browser")
    if place == "covered":
        left, top, right, bottom = desktop._window(window.handle).rect
        subprocess.run(["xdotool", "windowsize", "--sync", str(letter.handle), str(right - left + 40), str(bottom - top + 60), "windowmove", str(letter.handle), str(max(left - 20, 0)), str(max(top - 40, 0))], check=True)
        time.sleep(0.5)
    if place == "minimized":
        subprocess.run(["xdotool", "windowminimize", str(window.handle)], check=True)
        assert wait_for(lambda: screen.minimized(window.handle))
    screen.activate(letter.handle)
    assert wait_for(lambda: screen.front() == letter.handle)
    screen.move(3, 3)
    typing = Typing()
    try:
        go_through_the_shop(desktop, window, shop)
    finally:
        typed = typing.stop()
    assert len(typed) > 60 and path.read_text() == typed
    assert screen.pointer() == (3, 3) and screen.front() == letter.handle
    if place != "beside":
        assert screen.stack()[-1] == window.handle or place == "covered"


@pytest.mark.parametrize("moment", ["before", "between"])
def test_a_browser_that_loses_the_focus_meanwhile_gets_the_text_again(desktop, user, chrome, shop, moment, monkeypatch):
    """The news that it is not the active window can reach a busy browser late, while an agent writes."""
    letter, _ = user
    window = desktop.open_url(shop)
    field = find(desktop, window, "Edit", "Search")
    screen, late = desktop._screen, [1]
    screen.activate(letter.handle)
    assert wait_for(lambda: screen.front() == letter.handle)
    real = screen.keys if moment == "before" else screen.type

    def busy(what, handle=None):
        if late and handle:
            late.pop()
            screen.tell_focus(handle, False)
            time.sleep(0.05)
        real(what, handle)

    monkeypatch.setattr(screen, "keys" if moment == "before" else "type", busy)
    desktop.write_text("t", field, "red kite")
    assert not late and next(e.value for e in desktop.snapshot(window.handle, "t").elements if e.name == "Search") == "red kite"
    assert screen.front() == letter.handle


def test_the_user_types_in_the_same_browser(desktop, chrome, shop):
    """Both windows belong to one browser, which has only one idea of who has the keyboard."""
    mine, agents = desktop.open_url(shop), desktop.open_url(shop)
    assert mine.handle != agents.handle
    screen = _Screen()
    screen.activate(mine.handle)
    assert wait_for(lambda: screen.front() == mine.handle)
    note = desktop._control("u", next(e.index for e in desktop.snapshot(mine.handle, "u").elements if e.name == "Note"))[1]
    desktop._bus.call(note, "org.a11y.atspi.Component", "GrabFocus")
    time.sleep(0.3)
    typing = Typing()
    try:
        go_through_the_shop(desktop, agents, shop)
    finally:
        typed = typing.stop()
    assert len(typed) > 60 and desktop._bus.text(note) == typed


def test_texts_of_a_page_are_read_like_a_person_reads_them(desktop, chrome, shop):
    window = desktop.open_url(shop)
    names = [(e.type, e.name) for e in see(desktop, window).elements]
    assert ("Text", "We sell kites: from 12 €") in names and ("Button", "Go") in names
    assert not [n for kind, n in names if kind == "Button" and n in ("Reload", "Minimize", "Back")]  # those of the browser only cost tokens


def test_text_with_several_lines_does_not_send_a_form(desktop, chrome, shop):
    window = desktop.open_url(shop)
    text = "Dear shop,\nünïcode ✓ and {braces}\nBye"
    desktop.write_text("t", find(desktop, window, "Edit", "Note"), text)
    after = see(desktop, window)
    assert next(e.value for e in after.elements if e.name == "Note") == text and after.window.title.startswith("Little shop")


def test_the_address_bar_is_not_a_field_for_agents(desktop, chrome, shop):
    window = desktop.open_url(shop)
    assert [e.name for e in see(desktop, window).elements if e.type in ("Edit", "Document")] == ["Search", "Note"]
    for address in ("javascript:alert(1)", "file:///etc/passwd", "https://a.example/\nx", 'https://a.example/"x', "https://user:word@a.example/", "chrome://settings"):
        with pytest.raises(DesktopError, match="plain"):
            desktop.open_url(address, frozenset(), window.handle)


def test_typing_leaves_the_keyboard_map_alone(desktop, user):
    """Each change of it keeps the window manager busy, so that it answers seconds late."""
    from Xlib import X, display

    letter, path = user
    screen, other = _Screen(), display.Display()
    screen.activate(letter.handle)
    assert wait_for(lambda: screen.front() == letter.handle)

    def changes(text):
        other.sync()
        while other.pending_events():
            other.next_event()
        for char in text:
            screen.type(char)
        time.sleep(0.3)
        other.sync()
        return sum(other.next_event().type == X.MappingNotify for _ in range(other.pending_events()))

    changes("My ")  # the first key says once that this keyboard is in use now
    assert changes("own words") == 0
    assert changes("\u0416") == 2  # a letter that this keyboard does not have: borrowed and given back
    assert wait_for(lambda: path.read_text() == "My own words\u0416")


def test_bringing_a_browser_back_costs_the_user_no_letter(desktop, user, chrome, shop):
    letter, path = user
    window, screen = desktop.open_url(shop), _Screen()
    screen.activate(letter.handle)
    assert wait_for(lambda: screen.front() == letter.handle)
    typing = Typing(0.02)
    try:
        for _ in range(8):
            subprocess.run(["xdotool", "windowminimize", str(window.handle)], check=True)
            assert wait_for(lambda: screen.minimized(window.handle))
            assert desktop._lay_behind(window.handle)
    finally:
        typed = typing.stop()
    assert len(typed) > 60 and path.read_text() == typed


def test_no_letter_is_lost_while_browsers_open(desktop, user, chrome, shop):
    letter, path = user
    screen = _Screen()
    typing = Typing(0.01)
    try:
        for _ in range(3):
            desktop.open_url(shop)
    finally:
        typed = typing.stop()
    assert len(typed) > 60 and path.read_text() == typed and screen.front() == letter.handle


async def test_a_small_model_finds_its_way_on_a_real_page(desktop, user, chrome, shop, make_engine):
    """Search, open a result, go back, open another one and scroll, with two short questions to the model."""
    letter, path = user
    engine, asked = make_engine(), []
    engine.shortcuts = True

    async def ask(agent, system, prompt, schema, image=None):
        asked.append(prompt)
        assert "on_page" in schema.get("properties", {}), f"Asked about the whole screen: {prompt[:600]}"
        return Reply({"on_page": "All about red kite 3" in prompt, "answer": "It is about red kite 3."}, 10, 5)

    engine.ask = ask
    typing = Typing(0.05)
    try:
        task = engine.start_task("agent-ollama", f"Open {shop} and search for red kite, then scroll to number 40, scroll to the top, open the second result, go back, open the third result and tell me what it is about")
        for _ in range(900):
            for approval in list(engine.approvals):
                engine.decide(approval, True)
            if task.status in ("completed", "failed", "denied", "stopped"):
                break
            await asyncio.sleep(0.05)
    finally:
        typed = typing.stop()
        await engine.close()
    assert task.status == "completed" and task.summary == "It is about red kite 3.", [(s["title"], s["status"], s["result"][:80]) for s in task.steps]
    assert len(asked) == 1 and "All about red kite 2" not in asked[0]
    assert path.read_text() == typed


def test_two_agents_use_one_browser_while_the_user_types(desktop, user, chrome, shop):
    """One scrolls and one follows links, in two windows of the same browser. Either can have the focus for a moment just when the other one begins."""
    letter, path = user
    windows, screen = [desktop.open_url(f"{shop}/search?q=kite&sort=size") for _ in "ab"], _Screen()
    screen.activate(letter.handle)
    assert wait_for(lambda: screen.front() == letter.handle)
    done, trouble, steps = threading.Event(), [], []

    def follow(owner, window):
        links = [e.index for e in desktop.snapshot(window.handle, owner).elements if e.type == "Hyperlink"]
        if links:
            desktop.click(owner, links[0], False, 28)

    def work(owner, window, steps_of):
        try:
            while not done.is_set():
                for step in steps_of:
                    step(owner, window)
                    steps.append(owner)
        except Exception as exc:
            trouble.append(f"{owner}: {exc!r}")

    agents = [
        threading.Thread(target=work, args=("scrolls", windows[0], [lambda o, w, way=way: desktop.scroll(w.handle, way) for way in ("down", "down", "top")])),
        threading.Thread(target=work, args=("reads", windows[1], [follow, lambda o, w: desktop.press_keys(w.handle, "alt+left")])),
    ]
    typing = Typing()
    try:
        for agent in agents:
            agent.start()
        time.sleep(12)
    finally:
        done.set()
        for agent in agents:
            agent.join()
        typed = typing.stop()
    assert not trouble and steps.count("scrolls") > 3 < steps.count("reads"), (trouble, steps)
    assert screen.front() == letter.handle and path.read_text() == typed, (screen.title(screen.front()), len(path.read_text()), len(typed), len(steps))


def test_an_agent_that_begins_while_another_one_has_the_keyboard_gives_it_back_to_the_user(desktop, user, chrome, shop, monkeypatch):
    letter, _ = user
    a, b = (desktop.open_url(shop).handle for _ in "ab")
    screen, mine = _Screen(), desktop._screen
    screen.activate(letter.handle)
    assert wait_for(lambda: screen.front() == letter.handle)
    with desktop._user_keeps_focus(lambda front: front == a, lambda _pid: False):
        real = mine.front
        monkeypatch.setattr(mine, "front", lambda: a)  # for these few milliseconds
        second = desktop._user_keeps_focus(lambda front: front == b, lambda _pid: False)
        second.__enter__()
        try:
            monkeypatch.setattr(mine, "front", real)
            screen.activate(b)
            time.sleep(0.5)
            front = screen.front()
        finally:
            second.__exit__(None, None, None)
    assert front == letter.handle == screen.front()
