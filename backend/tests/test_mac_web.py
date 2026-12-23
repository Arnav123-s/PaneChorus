"""Agents in real browser windows on a Mac: a small website, Chrome and Safari, and a user who goes on typing."""

import os
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from shop import Shop
from test_mac import Typing, desktop, element, plain_apps, user, wait_for  # noqa: F401  (skips this file as well where there is no Mac)

from panechorus.desktop import DesktopError
from panechorus.desktop import mac as mac_module
from panechorus.desktop import mac_system as mac

BROWSERS = {"chrome": ["Google Chrome"], "safari": ["Safari"]}


@pytest.fixture
def shop():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(params=BROWSERS)
def browser(request, monkeypatch):
    names = BROWSERS[request.param]
    if not mac_module._bundle(names):
        assert not os.environ.get("PANECHORUS_MUST_HAVE_DESKTOP"), f"{names[0]} is missing."
        pytest.skip(f"needs {names[0]}")
    monkeypatch.setitem(mac_module.APPS, "browser", names)
    yield request.param
    program = f"/{names[0]}.app/Contents/MacOS/{names[0]}"
    subprocess.run(["pkill", "-TERM", "-f", program], capture_output=True)  # it quits like when a user quits it
    if not wait_for(lambda: subprocess.run(["pgrep", "-f", program], capture_output=True).returncode, 8):
        subprocess.run(["pkill", "-9", "-f", program], capture_output=True)
    time.sleep(1)


def see(desktop, window):
    return desktop.snapshot(window.handle, "t")


def find(desktop, window, kind, name):
    elements = see(desktop, window).elements
    return next((e.index for e in elements if e.type == kind and e.name == name), None) or pytest.fail(f"No {kind} {name!r} in {[(e.type, e.name) for e in elements]}")


def go_through_the_shop(desktop, window, shop):
    """Search, scroll, open a result, go back, go to an address, as an agent does it."""
    desktop.write_text("t", find(desktop, window, "Edit", "Search"), "red kite")
    desktop.press_keys(window.handle, "enter")
    first = see(desktop, window)
    names = [e.name for e in first.elements]
    assert first.window.title.startswith("red kite by price") and "red kite number 1" in names and "red kite number 60" not in names, (first.window, names)
    assert first.below and not first.above

    desktop.scroll(window.handle, "down")
    second = [e.name for e in see(desktop, window).elements]
    assert "red kite number 1" not in second and any("number" in n for n in second), second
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


@pytest.mark.parametrize("place", ["beside", "minimized"])
def test_an_agent_uses_a_website_while_the_user_types(desktop, user, browser, shop, place):
    letter, path = user
    window = desktop.open_url(shop)
    assert window.process in ("google chrome", "safari")
    if place == "minimized":
        mac.put(desktop._frames[window.handle][1], "AXMinimized", True)
        time.sleep(1.5)
    desktop._bring_to_front(letter.handle)
    mac.move(5, 400)
    typing = Typing(0.05)
    try:
        go_through_the_shop(desktop, window, shop)
    finally:
        typed = typing.stop()
    assert len(typed) > 40 and wait_for(lambda: path.read_text() == typed), (path.read_text(), typed, typing.fronts)
    assert mac.pointer() == (5, 400) and mac_module._focus()[1] == letter.handle
    assert bool(mac.ask(desktop._frames[window.handle][1], "AXMinimized", False)) == (place == "minimized")


def test_keys_reach_a_minimized_browser(desktop, user, browser, shop, monkeypatch):
    """Without the button that does the same as Enter."""
    letter, path = user
    window = desktop.open_url(shop)
    frame = desktop._frames[window.handle][1]
    place = mac.ask(frame, "AXPosition")
    mac.put(frame, "AXMinimized", True)
    time.sleep(1.5)
    desktop._bring_to_front(letter.handle)
    monkeypatch.setattr(desktop, "_enter", lambda *_: False)
    typing = Typing(0.05)
    try:
        desktop.write_text("t", find(desktop, window, "Edit", "Search"), "red kite")
        desktop.press_keys(window.handle, "enter")
        assert see(desktop, window).window.title.startswith("red kite by price")
    finally:
        typed = typing.stop()
    assert wait_for(lambda: path.read_text() == typed), (path.read_text(), typed, typing.fronts)
    assert mac.ask(frame, "AXMinimized") and mac.ask(frame, "AXPosition") == place


def test_a_minimized_browser_that_does_not_take_text_at_once(desktop, user, browser, shop, monkeypatch):
    letter, path = user
    window = desktop.open_url(shop)
    frame = desktop._frames[window.handle][1]
    mac.put(frame, "AXMinimized", True)
    time.sleep(1.5)
    desktop._bring_to_front(letter.handle)
    field, quiet, tries = find(desktop, window, "Edit", "Search"), desktop._holds, []
    monkeypatch.setattr(desktop, "_holds", lambda ref, wanted: tries.append(wanted) or (len(tries) > 2 and quiet(ref, wanted)))
    typing = Typing(0.05)
    try:
        assert "read them back" in desktop.write_text("t", field, "red kite")
    finally:
        typed = typing.stop()
    assert wait_for(lambda: path.read_text() == typed), (path.read_text(), typed, typing.fronts)
    assert len(tries) > 2 and mac.ask(frame, "AXMinimized")


def test_the_user_types_in_the_same_browser(desktop, browser, shop):
    """Both windows belong to one browser, which has only one idea of who has the keyboard."""
    mine, agents = desktop.open_url(shop), desktop.open_url(shop)
    assert mine.handle != agents.handle
    desktop._bring_to_front(mine.handle)
    note = desktop._control("u", next(e.index for e in desktop.snapshot(mine.handle, "u").elements if e.name == "Note"))[1]
    mac.put(note, "AXFocused", True)
    time.sleep(0.5)
    typing = Typing(0.05)
    try:
        go_through_the_shop(desktop, agents, shop)
    finally:
        typed = typing.stop()
    assert len(typed) > 60 and mac.ask(note, "AXValue") == typed, (mac.ask(note, "AXValue"), typed)


def test_texts_of_a_page_are_read_like_a_person_reads_them(desktop, browser, shop):
    window = desktop.open_url(shop)
    names = [(e.type, e.name) for e in see(desktop, window).elements]
    assert ("Text", "We sell kites: from 12 €") in names and ("Button", "Go") in names, names
    assert not [n for kind, n in names if kind == "Button" and n in ("Reload", "Minimize", "Back", "Close")]  # those of the browser only cost tokens


def test_text_with_several_lines_does_not_send_a_form(desktop, browser, shop):
    window = desktop.open_url(shop)
    text = "Dear shop,\nünïcode ✓ and {braces}\nBye"
    desktop.write_text("t", find(desktop, window, "Edit", "Note"), text)
    after = see(desktop, window)
    assert next(e.value for e in after.elements if e.name == "Note") == text and after.window.title.startswith("Little shop")


def test_the_address_bar_is_not_a_field_for_agents(desktop, browser, shop):
    window = desktop.open_url(shop)
    assert [e.name for e in see(desktop, window).elements if e.type == "Edit"] == ["Search", "Note"]
    for address in ("javascript:alert(1)", "file:///etc/passwd", "https://a.example/\nx", "chrome://settings"):
        with pytest.raises(DesktopError, match="plain"):
            desktop.open_url(address, frozenset(), window.handle)


def test_no_letter_is_lost_while_browsers_open(desktop, user, browser, shop):
    letter, path = user
    typing = Typing(0.01)
    try:
        for _ in range(3):
            desktop.open_url(shop)
    finally:
        typed = typing.stop()
    assert len(typed) > 40 and wait_for(lambda: path.read_text() == typed), (path.read_text(), typed, typing.fronts)
    assert mac_module._focus()[1] == letter.handle
