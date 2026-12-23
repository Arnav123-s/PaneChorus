"""What the user is told while they look at something else, and the icon that tells it."""

import asyncio
import sys
import threading
import time

import pytest

from fakes import step
from panechorus import news, tray
from panechorus.news import News
from panechorus.server import NEWS, PORTS, create_app
from panechorus.store import Store


class FakeTray:
    there = True

    def __init__(self):
        self.states, self.messages, self.taken_back = [], [], []

    def state(self, *now):
        self.states.append(now)

    def notify(self, key, title, text, agent):
        self.messages.append((title, text))
        assert agent.get("pet") or key == "goes-on"

    def forget(self, key):
        self.taken_back.append(key)

    def close(self): ...


@pytest.fixture
def tell(make_engine, monkeypatch):
    """An engine with news. A question is told after a moment instead of 20 seconds."""
    def make(**answers):
        monkeypatch.setattr(news, "PATIENCE", 0.05)
        engine = make_engine(**answers)
        found = News(engine, FakeTray())
        engine.on_change = found.look
        return engine, found, found.tray

    return make


async def test_it_says_when_an_agent_is_done(tell, until):
    engine, its, icon = tell(agent_ollama=[step("wait"), step("finish", text="Done.")])
    task = engine.start_task("agent-ollama", "Tidy  my\ndesk.")
    await until(lambda: not engine.running())
    engine.on_change()
    assert icon.messages == [(f"{task.name} is done", "Tidy my desk.")]
    assert icon.states[0] == ("1 agent is working", False, False) and icon.states[-1] == ("No agent is working", False, False)
    engine.on_change()
    assert len(icon.messages) == 1
    its.seen("the window")
    its.seen("the window")
    assert icon.taken_back == [task.id]


async def test_it_is_quiet_when_there_is_no_news(tell, until):
    engine, its, icon = tell(agent_ollama=[step("finish", text="Done.")], agent_gemini=[step("wait")] * 9)
    its.looking.add("the window")  # the user sees it there
    engine.start_task("agent-ollama", "One")
    await until(lambda: not engine.running())
    engine.on_change()
    its.looking.clear()
    engine.start_task("agent-gemini", "Two")
    await until(lambda: engine.ask.prompts[-1][0] == "agent-gemini")
    engine.stop_all()  # they did it themselves
    await until(lambda: not engine.running())
    engine.on_change()
    engine.store.data["settings"]["notify"] = "questions"
    engine.start_task("agent-ollama", "Three")
    await until(lambda: not engine.running())
    engine.on_change()
    assert icon.messages == []


async def test_a_question_is_told_when_nobody_answers_and_taken_back(tell, until, desktop):
    engine, its, icon = tell(agent_ollama=[step("run_command", "Stop-Service x")])
    engine.start_task("agent-ollama", "Stop it")
    await until(lambda: engine.approvals)
    question, asked = next(iter(engine.approvals.items()))
    assert icon.messages == [] and icon.states[-1][1]  # the pet asks first, and the icon has its dot
    await until(lambda: icon.messages)
    assert icon.messages == [(f"{asked['agentName']} needs your OK", asked["title"])]
    engine.decide(question, False)
    await until(lambda: not engine.running())
    engine.on_change()
    assert icon.taken_back == [question] and len(icon.messages) == 1  # the user said no, so the end is no news


async def test_an_answered_question_is_never_told(tell, until):
    engine, its, icon = tell(agent_ollama=[step("run_command", "Stop-Service x")])
    engine.start_task("agent-ollama", "Stop it")
    await until(lambda: engine.approvals)
    engine.decide(next(iter(engine.approvals)), False)
    await asyncio.sleep(0.2)
    engine.on_change()
    assert icon.messages == [] and icon.taken_back == []


async def test_a_team_is_one_message(tell, until):
    engine, its, icon = tell(agent_ollama=[step("finish", text="Done.")], agent_gemini=[step("wait"), step("wait"), step("finish", text="Done.")])
    for agent in ("agent-ollama", "agent-gemini"):
        engine.start_task(agent, "A part", "co_work", "team", "team-1", "Plan the party")
    await until(lambda: not engine.running())
    engine.on_change()
    assert icon.messages == [("Your team is done", "Plan the party")]


async def test_the_icon_says_that_all_are_paused(tell):
    engine, its, icon = tell()
    engine.pause_agent("all", True)
    assert icon.states[-1] == ("All agents are paused", False, True)
    engine.pause_agent("all", False)
    assert icon.states[-1] == ("No agent is working", False, False)


async def test_closing_the_window_is_explained_once(make_engine, monkeypatch, until):
    from aiohttp.test_utils import TestClient, TestServer

    monkeypatch.setattr(news, "GONE", 0.1)
    engine = make_engine()
    app = create_app(engine, "secret", set(), None)
    icon = app[NEWS].tray = FakeTray()
    async with TestClient(TestServer(app)) as client:
        app[PORTS].add(client.port)
        for time_ in range(2):
            window = await client.ws_connect("/api/events?token=secret")
            await window.send_str("looking")
            await until(lambda: app[NEWS].looking)
            await window.send_str("away")
            await until(lambda: not app[NEWS].looking)
            await window.send_str("looking")
            await window.close()
            again = await client.ws_connect("/api/events?token=secret")  # it was only loaded again
            await asyncio.sleep(0.15)
            assert len(icon.messages) == time_
            await again.close()
            await until(lambda: icon.messages)
            await asyncio.sleep(0.15)
            assert not app[NEWS].looking
        assert [title for title, _ in icon.messages] == ["PaneChorus is still here"]
        assert Store(engine.store.directory).data["settings"]["knowsItGoesOn"]


def test_the_picture_shows_what_is_going_on():
    plain, asks, paused = tray.picture(32), tray.picture(32, asks=True), tray.picture(32, paused=True)
    assert plain.size == (32, 32) and plain.getchannel("A").getextrema() == (0, 255)
    assert asks.getpixel((24, 24))[:3] == (245, 158, 11) != plain.getpixel((24, 24))[:3]
    assert paused.getchannel("A").getextrema()[1] < 140
    assert tray.portrait({"pet": "frog", "cursorColor": "#be123c"}, 64).size == (64, 64)
    assert [does for _, does in tray.menu("x", True) if does] == ["open", "resume", "stop", "quit"]


def wait_for(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux")
def test_the_icon_on_linux_with_a_panel_that_starts_later():
    from jeepney import DBusAddress, HeaderFields, MessageType, message_bus, new_method_call, new_method_return, new_signal
    from jeepney.io.threading import open_dbus_connection

    from panechorus.tray_linux import ITEM, MENU, PROPERTIES, LinuxTray

    try:
        panel = open_dbus_connection()
    except (KeyError, OSError):
        pytest.skip("no desktop session")
    chosen, calls, answers = [], [], {}
    icon = LinuxTray(chosen.append)
    try:
        def serve():
            while True:
                try:
                    message = panel.receive()
                except Exception:
                    return
                fields = message.header.fields
                if message.header.message_type == MessageType.method_call:
                    calls.append((fields[HeaderFields.member], fields[HeaderFields.sender], message.body))
                    panel.send(new_method_return(message, *(("u", (7,)) if fields[HeaderFields.member] == "Notify" else ("", ()))))
                elif HeaderFields.reply_serial in fields:
                    answers[fields[HeaderFields.reply_serial]] = message

        def ask(path, interface, member, signature=None, body=()):
            serial = next(panel.outgoing_serial)
            panel.send(new_method_call(DBusAddress(path, calls[0][1], interface), member, signature, body), serial=serial)
            assert wait_for(lambda: serial in answers)
            return answers[serial]

        assert not icon.there  # no panel yet
        threading.Thread(target=serve, daemon=True).start()
        for name in ("org.kde.StatusNotifierWatcher", "org.freedesktop.Notifications"):
            panel.send(message_bus.RequestName(name))
        assert wait_for(lambda: icon.there) and calls[0][0] == "RegisterStatusNotifierItem" and calls[0][2] == ("/StatusNotifierItem",)

        icon.state("Mochi_2 has a question for you", True, False)
        about = ask("/StatusNotifierItem", PROPERTIES, "GetAll", "s", (ITEM,)).body[0]
        assert about["ToolTip"][1][3] == "Mochi_2 has a question for you"
        assert [(wide, high, len(data)) for wide, high, data in about["IconPixmap"][1]] == [(n, n, n * n * 4) for n in (22, 32, 48)]
        assert ask("/StatusNotifierItem", PROPERTIES, "Get", "ss", (ITEM, "Menu")).body[0] == ("o", "/Menu")
        rows = ask("/Menu", MENU, "GetLayout", "iias", (0, -1, [])).body[1][2]
        labels = {row[1][1]["label"][1]: row[1][0] for row in rows if "label" in row[1][1]}
        assert list(labels) == ["Mochi__2 has a question for you", "Open PaneChorus", "Pause all agents", "Stop all agents", "Quit PaneChorus"]
        for label in ("Mochi__2 has a question for you", "Pause all agents"):  # the first one only says something
            ask("/Menu", MENU, "Event", "isvu", (labels[label], "clicked", ("s", ""), 0))
        ask("/StatusNotifierItem", ITEM, "Activate", "ii", (5, 5))
        assert chosen == ["pause", "open"]
        assert ask("/Menu", MENU, "Nonsense").header.message_type == MessageType.error

        icon.notify("a", "Mochi needs your OK", "Write <b> & go", {"pet": "dog", "cursorColor": "#be123c"})
        assert wait_for(lambda: icon._messages == {"a": 7})
        sent = next(body for name, _, body in calls if name == "Notify")
        assert sent[3:5] == ("Mochi needs your OK", "Write &lt;b&gt; &amp; go")
        messages = DBusAddress("/org/freedesktop/Notifications", interface="org.freedesktop.Notifications")
        panel.send(new_signal(messages, "ActionInvoked", "us", (7, "default")))
        assert wait_for(lambda: chosen == ["pause", "open", "open"])
        icon.notify("b", "Mochi is done", "All of it", {})
        assert wait_for(lambda: icon._messages == {"b": 7})
        icon.forget("b")
        assert wait_for(lambda: calls[-1][0] == "CloseNotification" and calls[-1][2] == (7,))
    finally:
        icon.close()
        panel.close()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_the_icon_on_windows():
    from panechorus import tray_windows as its

    chosen = []
    icon = its.WindowsTray(chosen.append)
    try:
        assert wait_for(lambda: icon.there)
        icon.state("Mochi has a question for you", True, False)
        icon.notify("a", "Mochi needs your OK", "Write in Notepad", {"pet": "dog", "cursorColor": "#be123c"})
        time.sleep(1)
        assert icon._line == "Mochi has a question for you" and all(icon._pictures)
        icon.forget("a")
        assert wait_for(lambda: icon._last == "")
        front = its.user32.GetForegroundWindow()
        its.user32.PostMessageW(icon.handle, its.EVENT, 0, its.SELECT)
        assert wait_for(lambda: chosen == ["open"])
        its.user32.PostMessageW(icon.handle, its.EVENT, 300 | 300 << 16, its.CONTEXT_MENU)
        menu = lambda: its.user32.FindWindowExW(None, None, "#32768", None)  # noqa: E731
        assert wait_for(lambda: menu() and its.user32.IsWindowVisible(menu()))
        for key in (0x28, 0x28, 0x0D):  # down, down, Enter: the line at the top cannot be chosen
            its.user32.PostMessageW(menu(), 0x100, key, 0)
            time.sleep(0.2)
        assert wait_for(lambda: len(chosen) == 2) and chosen[1] in ("open", "pause"), chosen
        assert front is not None
        icon._later(icon._message, icon.handle, icon._again, 0, 0)  # as after a change of the screen's scaling: the icon is still there
        icon.state("All agents are paused", False, True)
        assert wait_for(lambda: icon.there and icon._paused)
    finally:
        icon.close()
    assert not icon._thread.is_alive()
