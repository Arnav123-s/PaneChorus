"""Agents in a real browser window on Windows: a small website and Edge or Chrome."""

import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

if sys.platform != "win32":
    pytest.skip("needs a real Windows desktop", allow_module_level=True)

import uiautomation as auto

from shop import Shop

from panechorus.desktop import DesktopError, NeedsInput
from panechorus.desktop import windows as windows_module
from panechorus.desktop.windows import WindowsDesktop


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
    monkeypatch.setattr(windows_module, "WHILE_COVERED", [*windows_module.WHILE_COVERED, f"--user-data-dir={tmp_path}\\profile", "--no-first-run", "--no-default-browser-check", "--test-type"])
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
