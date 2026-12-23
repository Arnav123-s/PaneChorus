"""Agents in a real browser window on Windows: a small website and Edge or Chrome."""

import ctypes
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

if sys.platform != "win32":
    pytest.skip("needs a real Windows desktop", allow_module_level=True)

from shop import Shop
from test_windows import USERS_WINDOW

from panechorus.desktop import DesktopError, NeedsInput
from panechorus.desktop import windows as windows_module
from panechorus.desktop.windows import WindowsDesktop, auto


@pytest.fixture
def shop():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Shop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    """A browser with nothing from other tests and without its welcome page."""
    program = windows_module._browser()
    monkeypatch.setattr(windows_module, "WHILE_COVERED", [*windows_module.WHILE_COVERED, f"--user-data-dir={tmp_path}\\profile", "--test-type"])
    desktop = WindowsDesktop()
    before = {w.handle for w in desktop.windows()}
    print("Browser:", program)
    yield desktop
    for window in desktop.windows():
        if window.handle not in before:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(windows_module._pid(window.handle))], capture_output=True)


def outline(window, most=2500):
    """What Windows says about the pages in a window, for when a test fails: each document and what is around it."""
    lines, stack, visited = [], [(auto.ControlFromHandle(window.handle), ())], 0
    while stack and visited < most:
        control, above = stack.pop()
        visited += 1
        try:
            children, box = control.GetChildren(), control.BoundingRectangle
            here = f"{control.ControlTypeName}:{control.ClassName[:30]}"
            if control.ControlTypeName == "DocumentControl" or "Render" in control.ClassName or "WebView" in control.ClassName:
                value = control.GetPattern(auto.PatternId.ValuePattern)
                lines.append(f"{control.Name[:50]!r} value={value.Value[:80] if value else None!r} at {box} away={control.IsOffscreen} children={[(c.ControlTypeName, c.Name[:20]) for c in children[:6]]} in {' > '.join((*above, here))}")
            stack.extend((child, (*above, here)) for child in reversed(children))
        except Exception as exc:
            lines.append(f"? {exc!r}")
    return "\n".join([f"{visited} controls", *lines])


class Fronts:
    """Which window was in front, and since which step."""

    def __init__(self):
        self.seen, self.step, self.on = [], "start", True
        self.eyes = threading.Thread(target=self._watch, daemon=True)
        self.eyes.start()

    def _watch(self):
        while self.on:
            if (now := windows_module._front()) and (not self.seen or self.seen[-1][1] != now):
                self.seen.append((self.step, now, windows_module._process_name(now)[1], windows_module._title(now)[:40]))
            time.sleep(0.002)

    def __str__(self):
        return "\n".join(map(str, self.seen))


def ways(desktop, shop, window):
    """Which way of pressing Enter works here, for when none did."""
    said = [f"In front: {windows_module._front()}, the browser: {window.handle}, page: {desktop._face(window.handle)}"]
    said += [f"{c.ControlTypeName} {c.Name!r} class={c.ClassName[:40]!r} focus={c.HasKeyboardFocus}" for c in [auto.GetFocusedControl(), desktop._wrote.get(window.handle)] if c]
    for way in ("_enter_by_keys", "_enter_by_button"):
        try:
            said.append(f"{way}: {getattr(desktop, way)(window.handle, desktop._wrote.get(window.handle))} -> {desktop._face(window.handle)}")
        except Exception as exc:
            said.append(f"{way}: {exc!r}")
    try:
        said.append(f"address bar: {desktop._go_to(window.handle, shop + '/search?q=bar')} -> {desktop._face(window.handle)}")
    except Exception as exc:
        said.append(f"address bar: {exc!r}")
    desktop._bring_to_front(window.handle)
    said.append(f"keys while really in front: {desktop._enter_by_keys(window.handle)} -> {desktop._face(window.handle)}")
    return "\n".join(said)


def see(desktop, window):
    return desktop.snapshot(window.handle, "t")


def names(desktop, window):
    return [e.name for e in see(desktop, window).elements]


def find(desktop, window, kind, name):
    elements = see(desktop, window).elements
    return next((e.index for e in elements if e.type == kind and e.name == name), None) or pytest.fail(f"No {kind} {name!r} in {[(e.type, e.name) for e in elements]}")


@pytest.mark.parametrize("covered", [False, True])
def test_an_agent_uses_a_website(desktop, shop, covered, capsys):
    window = desktop.open_url(shop)
    seen = [(e.type, e.name) for e in see(desktop, window).elements]
    if ("Edit", "Search") not in seen:
        first = outline(window)
        time.sleep(8)
        later = [(e.type, e.name) for e in see(desktop, window).elements]
        pytest.fail(f"Seen: {seen}\n8 seconds later: {later}\nFace: {desktop._face(window.handle)}\n{first}")
    assert ("Edit", "Search") in seen and ("Button", "Go") in seen and ("Text", "We sell kites: from 12 €") in seen
    cover, fronts = None, Fronts()
    try:
        if covered:
            cover = subprocess.Popen([sys.executable, "-c", "import tkinter; r = tkinter.Tk(); r.title('Cover'); r.state('zoomed'); r.attributes('-topmost', True); r.after(300, r.focus_force); r.mainloop()"])
            deadline = time.monotonic() + 10
            while windows_module._title(windows_module._front()) != "Cover" and time.monotonic() < deadline:
                time.sleep(0.1)
        front = windows_module._front()
        assert not covered or windows_module._title(front) == "Cover", f"The user is not in the window that covers the browser:\n{fronts}"

        def now(step):
            time.sleep(0.3)
            assert not covered or windows_module._front() == front, f"Before {step!r}, the user's window is not in front any more:\n{fronts}"
            fronts.step = step

        now("write")
        desktop.write_text("t", find(desktop, window, "Edit", "Search"), "red kite")
        now("enter")
        try:
            desktop.press_keys(window.handle, "enter")
        except NeedsInput:
            pytest.fail(ways(desktop, shop, window))
        now("scroll")
        first = see(desktop, window)
        shown = [e.name for e in first.elements]
        assert first.window.title.startswith("red kite by price") and "red kite number 1" in shown and "red kite number 60" not in shown
        assert first.below and not first.above
        desktop.scroll(window.handle, "down")
        assert "red kite number 1" not in names(desktop, window)
        now("scroll to words")
        desktop.scroll(window.handle, "down", "kite number 40")
        assert "red kite number 40" in names(desktop, window)
        with pytest.raises(DesktopError, match="not on this page"):
            desktop.scroll(window.handle, "down", "blue whale")
        now("scroll to the end")
        desktop.scroll(window.handle, "bottom")
        last = see(desktop, window)
        assert last.above and not last.below and "end of the page" in desktop.scroll(window.handle, "down")
        now("click")
        desktop.click("t", find(desktop, window, "Hyperlink", "red kite number 60"), False, 28)
        assert "All about red kite 60" in names(desktop, window)
        now("go back")
        desktop.press_keys(window.handle, "alt+left")
        assert see(desktop, window).window.title.startswith("red kite by price")
        now("go to an address")
        took = []
        for what in ("big ball", "blue hat", "green cup", "red kite", "big ball"):
            began = time.monotonic()
            again = desktop.open_url(f"{shop}/search?q={what.replace(' ', '%20')}&sort=size", frozenset(), window.handle)
            took.append(round(time.monotonic() - began, 1))
            title = see(desktop, again).window.title
            assert title.startswith(f"{what} by size") and again.handle == window.handle, f"{what}: {title!r}, in the same window: {again.handle == window.handle}, seconds: {took}\n{fronts}"
            now(f"after {what}")
        with capsys.disabled():
            print(f"\n::notice title=Browser on Windows, covered={covered}::Seconds to go to an address: {took}. In front: {'; '.join(map(str, fronts.seen))}")
    finally:
        fronts.on = False
        if cover:
            cover.kill()


def test_only_plain_addresses_open(desktop):
    for address in ("javascript:alert(1)", "file:///C:/Windows/system32/calc.exe", "https://a.example/\nx", 'https://a.example/"x', "https://user:word@a.example/"):
        with pytest.raises(DesktopError, match="plain"):
            desktop.open_url(address)


def test_two_agents_use_one_browser_while_the_user_types(desktop, shop, tmp_path):
    """One scrolls and one follows links, in two windows of the same browser. Either can have the focus for a moment just when the other one begins."""
    user32, saved = ctypes.windll.user32, tmp_path / "typed.txt"
    windows = [desktop.open_url(f"{shop}/search?q=kite&sort=size") for _ in "ab"]
    mine = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(saved)])
    typed, trouble, done, begun = [], [], threading.Event(), time.monotonic()
    fronts, steps = Fronts(), []

    def work(owner, window, steps_of):
        try:
            while not done.is_set():
                for name, step in steps_of:
                    fronts.step = f"{owner}: {name}"
                    steps.append((round(time.monotonic() - begun, 2), owner, name))
                    step(owner, window)
        except Exception as exc:
            trouble.append(f"{owner}: {exc!r}")

    def follow(owner, window):
        links = [e.index for e in desktop.snapshot(window.handle, owner).elements if e.type == "Hyperlink"]
        if links:
            desktop.click(owner, links[0], False, 28)

    agents = [
        threading.Thread(target=work, args=("scrolls", windows[0], [(way, lambda o, w, way=way: desktop.scroll(w.handle, way)) for way in ("down", "down", "top")])),
        threading.Thread(target=work, args=("reads", windows[1], [("link", follow), ("back", lambda o, w: desktop.press_keys(w.handle, "alt+left"))])),
    ]
    try:
        until = time.monotonic() + 15
        while windows_module._title(windows_module._front()) != "My own work" and time.monotonic() < until:
            time.sleep(0.05)
        time.sleep(0.5)
        users, stolen = windows_module._front(), []
        assert windows_module._title(users) == "My own work"
        for agent in agents:
            agent.start()
        until = time.monotonic() + 15
        while time.monotonic() < until:
            letter = "the user types "[len(typed) % 15]
            if windows_module._front() != users:
                stolen.append((round(time.monotonic() - begun, 2), windows_module._title(windows_module._front())[:30]))
            key = 0x20 if letter == " " else ord(letter.upper())
            user32.keybd_event(key, 0, 0, 0)
            user32.keybd_event(key, 0, 2, 0)
            typed.append(letter)
            time.sleep(0.03)
        done.set()
        for agent in agents:
            agent.join()
        time.sleep(0.5)
        detail = f"In front instead {len(stolen)} times: {stolen[:4]} ... {stolen[-2:]}\nSteps: {[s for s in steps if stolen and abs(s[0] - stolen[0][0]) < 3]}\n{len(steps)} steps in all"
        assert not trouble, trouble
        assert windows_module._front() == users, detail
        until = time.monotonic() + 20  # a busy computer shows them later
        while len(saved.read_text()) < len(typed) and time.monotonic() < until:
            time.sleep(0.2)
        assert not stolen and len(saved.read_text()) == len(typed), f"{len(saved.read_text())} of {len(typed)} letters arrived. {detail}"
    finally:
        done.set()
        fronts.on = False
        mine.kill()


def test_an_agent_that_begins_while_another_one_has_the_keyboard_gives_it_back_to_the_user(desktop, shop, tmp_path, monkeypatch):
    a, b = (desktop.open_url(shop).handle for _ in "ab")
    mine = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(tmp_path / "typed.txt")])
    keeps, real = windows_module._user_keeps_focus, windows_module._front
    try:
        until = time.monotonic() + 15
        while windows_module._title(real()) != "My own work" and time.monotonic() < until:
            time.sleep(0.05)
        time.sleep(0.5)
        users, me = real(), threading.get_ident()
        assert windows_module._title(users) == "My own work"
        with keeps(lambda front: front == a):
            monkeypatch.setattr(windows_module, "_front", lambda: a if threading.get_ident() == me else real())  # for these few milliseconds
            second = keeps(lambda front: front == b)
            second.__enter__()
            monkeypatch.setattr(windows_module, "_front", real)
        fronts = []
        try:
            for _ in range(3):
                auto.ControlFromHandle(b).SetFocus()  # brings that window to the front
                time.sleep(0.3)
                fronts.append(windows_module._title(real()))
        finally:
            second.__exit__(None, None, None)
        assert fronts == ["My own work"] * 3
        assert real() == users
    finally:
        mine.kill()
