import asyncio
import json
import sys

import pytest
from aiohttp import WSMsgType, web
from aiohttp.test_utils import TestClient, TestServer

from fakes import step
from panechorus import mcp_bridge, providers, secrets_store, server
from panechorus.actions import ACTION_SCHEMA, InvalidAction
from panechorus.providers import ProviderError
from panechorus.server import PORTS, SOCKETS, create_app
from panechorus.store import Store

AUTH = {"Authorization": "Bearer secret"}


@pytest.fixture
async def client(make_engine, monkeypatch):
    async def check(_agent):
        return "ready", "ok"

    saved = {}
    monkeypatch.setattr(providers, "check", check)
    monkeypatch.setattr(secrets_store, "set_key", saved.__setitem__)
    engine = make_engine(agent_ollama=[step("run_command", "Stop-Service x")])
    app = create_app(engine, "secret", set(), None, "bridge")
    async with TestClient(TestServer(app)) as test_client:
        app[PORTS].add(test_client.port)
        test_client.engine, test_client.saved = engine, saved
        yield test_client


async def test_only_our_page_with_the_token_gets_in(client):
    assert (await client.get("/api/state")).status == 401
    assert (await client.get("/api/state", headers={"Authorization": "Bearer wrong"})).status == 401
    assert (await client.get("/api/state", headers={**AUTH, "Host": "evil.test"})).status == 403
    assert (await client.get("/api/state", headers={**AUTH, "Origin": "https://evil.test"})).status == 403
    assert (await client.get("/api/state", headers=AUTH)).status == 200


async def test_task_approval_over_http_and_websocket(client, until):
    socket = await client.ws_connect("/api/events?token=secret")
    assert (await socket.receive_json())["tasks"] == []
    response = await client.post("/api/tasks", json={"agentId": "agent-ollama", "task": "x"}, headers=AUTH)
    assert response.status == 200
    await until(lambda: client.engine.approvals)
    approval = next(iter(client.engine.approvals))
    # Anything but a literal true is a refusal.
    assert (await client.post(f"/api/approvals/{approval}", json={"approve": "false"}, headers=AUTH)).status == 200
    await until(lambda: not client.engine.running())
    assert client.engine.store.data["sessions"][0]["status"] == "denied"
    assert (await client.post(f"/api/approvals/{approval}", json={"approve": True}, headers=AUTH)).status == 400


async def test_a_window_that_missed_an_update_connects_again(client, monkeypatch):
    """After the PC had stood still, the window went on showing a task as running that was long done."""
    monkeypatch.setattr(server, "SEND_LIMIT", 0.1)
    slow, other = await client.ws_connect("/api/events?token=secret"), None
    await slow.receive_json()
    theirs = next(iter(client.app[SOCKETS]))
    other = await client.ws_connect("/api/events?token=secret")
    await other.receive_json()

    async def stuck(_payload):
        await asyncio.sleep(60)
    theirs.send_str = stuck
    client.engine.on_change()
    assert "tasks" in await other.receive_json(timeout=2)  # does not wait for the slow one
    assert (await slow.receive(timeout=5)).type in (WSMsgType.CLOSE, WSMsgType.CLOSED, WSMsgType.ERROR)
    again = await client.ws_connect("/api/events?token=secret")
    assert "tasks" in await again.receive_json(timeout=2)
    client.engine.on_change()
    assert "tasks" in await again.receive_json(timeout=2) and len(client.app[SOCKETS]) == 2


async def test_a_drawing_can_be_seen_and_taken_back(client, until):
    path = "/api/tasks/nothing/picture.png"
    assert (await client.get(path)).status == 401 and (await client.get(path, headers=AUTH)).status == 400
    assert (await client.post("/api/tasks/nothing/undo", headers=AUTH, json={})).status == 400
    task = client.engine.start_task("agent-ollama", "Draw a sunset")
    client.engine.ask.answers["agent-ollama"] = [step("draw", "sunset", text="sky\nsun 50 40 10"), step("finish", text="Done.")]
    await until(lambda: task.status in ("completed", "failed"))
    picture = await client.get(f"/api/tasks/{task.id}/picture.png", headers=AUTH)
    assert picture.status == 200 and picture.content_type == "image/png" and task.public()["changes"]
    answer = await client.post(f"/api/tasks/{task.id}/undo", headers=AUTH, json={})
    assert answer.status == 200 and (await answer.json())["result"].startswith("Took back")
    assert not task.picture.exists() and (await client.get(f"/api/tasks/{task.id}/picture.png", headers=AUTH)).status == 400


async def test_settings_and_agents_are_validated(client):
    put = lambda path, data: client.put(path, json=data, headers=AUTH)  # noqa: E731
    assert (await put("/api/settings", {"policy": {"confirmFileDelete": "no"}})).status == 400
    assert (await put("/api/settings", {"settings": {"maxStepsPerTask": True}})).status == 400
    assert (await put("/api/settings", {"policy": {"unknown": True}})).status == 400
    powers = {"submanager": [], "manager": ["file_delete"], "head": ["admin_shell"]}
    assert (await put("/api/settings", {"settings": {"rankPowers": {**powers, "head": ["everything"]}}})).status == 400
    assert (await put("/api/settings", {"settings": {"rankPowers": {**powers, "helper": ["file_delete"]}}})).status == 400
    assert (await put("/api/settings", {"settings": {"rankPowers": powers}})).status == 200
    assert (await put("/api/settings", {"policy": {"confirmFileDelete": False}})).status == 200
    assert client.engine.store.data["policy"]["confirmFileDelete"] is False

    assert (await client.post("/api/agents/agent-ollama/pointer", json={"shown": False}, headers=AUTH)).status == 200
    assert client.engine.store.agent("agent-ollama")["showPointer"] is False
    assert (await client.post("/api/agents/nobody/pointer", json={"shown": False}, headers=AUTH)).status == 400

    assert (await client.post("/api/agents/nobody/introduce", json={}, headers=AUTH)).status == 400
    agent = {"name": "Mine", "pet": "tiger", "cursor": "sword", "rank": "king", "provider": "openai_compatible", "model": "m", "endpoint": "http://localhost:1/v1", "cursorColor": "#123456"}
    assert (await put("/api/agents", {**agent, "model": "--dangerous"})).status == 400
    assert (await put("/api/agents", {**agent, "endpoint": "file:///x"})).status == 400
    assert (await put("/api/agents", {**agent, "shortTag": "Gemini"})).status == 400
    created = (await (await put("/api/agents", agent)).json())["id"]
    assert (await put(f"/api/agents/{created}/key", {"key": "k-123"})).status == 200
    assert client.saved[created] == "k-123"
    assert client.engine.store.agent(created)["pet"] == "cat" and client.engine.store.agent(created)["rank"] == "helper"
    assert client.engine.store.agent(created)["cursor"] == "pet"
    assert "k-123" not in client.engine.store.path.read_text()
    # Pointing the agent at another server must not take the saved key along.
    assert (await put("/api/agents", {**agent, "id": created, "endpoint": "http://localhost:2/v1"})).status == 200
    assert client.saved[created] == ""


async def test_openai_compatible_request_and_errors(monkeypatch):
    monkeypatch.setattr(providers, "get_key", lambda _a: "k")
    seen = []

    async def complete(request):
        seen.append((request.headers["Authorization"], await request.json()))
        return web.json_response({"choices": [{"message": {"content": '{"action":"wait"}'}}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}})

    app = web.Application()
    app.router.add_post("/v1/chat/completions", complete)

    async def picky(request):
        body = await request.json()
        if "reasoning_effort" in body:
            return web.json_response({"error": {"message": "this model cannot stop thinking"}}, status=400)
        return web.json_response({"choices": [{"message": {"content": '{"action": "wait"}'}}]})

    app.router.add_post("/picky/chat/completions", picky)

    async def missing(_request):
        return web.json_response({}, status=404)

    app.router.add_post("/bad/chat/completions", missing)
    async with TestServer(app) as server:
        agent = {"id": "a", "name": "A", "provider": "openai_compatible", "model": "m", "endpoint": str(server.make_url("/v1")), "supportsVision": False}
        reply = await providers.ask(agent, "sys", "hello", ACTION_SCHEMA, b"img")
        assert reply.data == {"action": "wait"} and reply.tokens == 10
        assert seen[0][1]["max_tokens"] and seen[0][1]["temperature"] == 0  # keeps small local models in check
        assert seen[0][0] == "Bearer k" and seen[0][1]["messages"][1]["content"] == "hello"  # no picture without vision
        assert seen[0][1]["reasoning_effort"] == "none"
        with pytest.raises(ProviderError, match="does not have the model"):
            await providers.ask({**agent, "endpoint": str(server.make_url("/bad"))}, "s", "p", ACTION_SCHEMA)
        assert (await providers.ask({**agent, "endpoint": str(server.make_url("/picky"))}, "s", "p", ACTION_SCHEMA)).data == {"action": "wait"}
    with pytest.raises(ProviderError, match="Could not reach"):
        await providers.ask({**agent, "endpoint": "http://127.0.0.1:9/v1"}, "s", "p", ACTION_SCHEMA)


@pytest.mark.skipif(sys.platform == "win32", reason="uses a small shell script as the CLI")
async def test_cli_agents_get_the_prompt_on_stdin(monkeypatch, tmp_path):
    script = tmp_path / "claude"
    script.write_text("#!/bin/sh\necho \"$@\" > \"$(dirname \"$0\")/args\"\ncat > \"$(dirname \"$0\")/stdin\"\n"
                      "echo '{\"result\": \"{\\\"action\\\": \\\"wait\\\"}\", \"usage\": {\"input_tokens\": 5, \"output_tokens\": 2}}'\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    agent = {"id": "c", "name": "C", "provider": "claude_cli", "model": "default"}
    reply = await providers.ask(agent, "sys", "my task", ACTION_SCHEMA)
    assert reply.data == {"action": "wait"} and reply.tokens == 7
    assert "my task" in (tmp_path / "stdin").read_text() and "my task" not in (tmp_path / "args").read_text()
    assert "--restricted" in (tmp_path / "args").read_text()


@pytest.mark.skipif(sys.platform == "win32", reason="uses a small shell script as the CLI")
@pytest.mark.parametrize("provider,says,status,part", [
    ("claude_cli", '{"loggedIn": true, "authMethod": "claude.ai", "subscriptionType": "max"}', "ready", "max subscription"),
    ("claude_cli", '{"loggedIn": true, "authMethod": "api_key"}', "ready", "billed per use"),
    ("claude_cli", '{"loggedIn": false, "authMethod": "none"}', "unconfigured", "claude auth login"),
    ("claude_cli", "error: unknown command", "ready", "first use"),
    ("codex_cli", "Logged in using ChatGPT", "ready", "ChatGPT"),
    ("codex_cli", "Not logged in", "unconfigured", "codex login"),
])
async def test_cli_agents_say_whether_somebody_is_signed_in(monkeypatch, tmp_path, provider, says, status, part):
    script = tmp_path / providers.CLI_PROGRAMS[provider]
    script.write_text(f"#!/bin/sh\necho '{says}'\n")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.delenv("CODEX_API_KEY", raising=False)
    found, message = await providers.check({"id": "c", "name": "C", "provider": provider, "model": "default"})
    assert found == status and part in message


def test_settings_survive_restart_and_damaged_files_are_kept(tmp_path):
    store = Store(tmp_path)
    store.data["policy"]["confirmFileDelete"] = False
    store.save()
    assert Store(tmp_path).data["policy"]["confirmFileDelete"] is False
    store.path.write_text("{broken")
    assert Store(tmp_path).data["policy"]["confirmFileDelete"] is True
    assert (tmp_path / "state.corrupt.json").exists()


async def test_claude_request_and_refusal(monkeypatch):
    replies = [("end_turn", '{"action":"wait"}'), ("refusal", ""), ("max_tokens", "{")]
    seen = []

    async def messages(request):
        seen.append((request.headers.copy(), await request.json()))
        reason, text = replies[len(seen) - 1]
        return web.json_response({
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": reason,
            "stop_sequence": None, "content": [{"type": "text", "text": text}], "usage": {"input_tokens": 9, "output_tokens": 4},
        })

    app = web.Application()
    app.router.add_post("/v1/messages", messages)
    agent = {"id": "c", "name": "Claude", "provider": "anthropic", "model": "claude-opus-5-6", "envVarName": "TEST_CLAUDE_KEY", "supportsVision": True}
    async with TestServer(app) as server:
        monkeypatch.setenv("ANTHROPIC_BASE_URL", str(server.make_url("")).rstrip("/"))
        monkeypatch.setenv("TEST_CLAUDE_KEY", "k")
        reply = await providers.ask(agent, "sys", "hello", ACTION_SCHEMA, b"img")
        assert reply.data == {"action": "wait"} and reply.tokens == 13
        headers, body = seen[0]
        assert "k" in (headers.get("X-Api-Key"), headers.get("Authorization", "").removeprefix("Bearer ")) and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
        assert body["fallbacks"] == "default" and body["output_config"]["format"]["type"] == "json_schema"
        assert [part["type"] for part in body["messages"][0]["content"]] == ["image", "text"]
        with pytest.raises(ProviderError, match="declined"):
            await providers.ask(agent, "sys", "hello", ACTION_SCHEMA)
        with pytest.raises(InvalidAction):
            await providers.ask(agent, "sys", "hello", ACTION_SCHEMA)


async def test_claude_without_a_key_says_so(monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(providers, "get_key", lambda _agent: None)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    agent = {"id": "c", "name": "Claude", "provider": "anthropic", "model": "claude-opus-5-6"}
    with pytest.raises(ProviderError, match="has no API key"):
        await providers.ask(agent, "sys", "hello", ACTION_SCHEMA)
    status, message = await providers.check(agent)
    assert status == "unconfigured" and "API key" in message


@pytest.mark.skipif(sys.platform == "win32", reason="uses a small shell script as the CLI")
@pytest.mark.parametrize("provider, output, flag, tokens", [
    ("gemini_cli", '{"response": "```json\\n{\\"action\\": \\"wait\\"}\\n```", "stats": {"models": {"m": {"tokens": {"total": 9}}}}}', "--approval-mode plan", 9),
    ("copilot_cli", '{"action": "wait"}', "--deny-tool=shell --deny-tool=write", 0),
    ("opencode_cli", '{"type": "step_start"}\nnot json\n{"type": "text", "part": {"text": "{\\"action\\": \\"wait\\"}"}}\n'
                     '{"type": "step_finish", "part": {"tokens": {"input": 9, "output": 4}}}', "--pure --format json", 13),
    ("hermes_cli", '{"action": "wait"}', "-t context_engine", 13),
])
async def test_more_clis_can_only_answer(monkeypatch, tmp_path, provider, output, flag, tokens):
    (tmp_path / "answer").write_text(output)
    script = tmp_path / providers.CLI_PROGRAMS[provider]
    script.write_text('#!/bin/sh\nd="$(dirname "$0")"\necho "$@ allow=$COPILOT_ALLOW_ALL$HERMES_YOLO_MODE" > "$d/args"\necho "$OPENCODE_CONFIG_CONTENT" > "$d/config"\ncat > "$d/stdin"\n'
                      'echo \'{"input_tokens": 9, "output_tokens": 4, "model": "h-1"}\' > usage.json\ncat "$d/answer"\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("COPILOT_ALLOW_ALL", "true")
    monkeypatch.setenv("HERMES_YOLO_MODE", "1")
    reply = await providers.ask({"id": "c", "name": "C", "provider": provider, "model": "default"}, "sys", "my task", ACTION_SCHEMA)
    assert reply.data == {"action": "wait"} and reply.tokens == tokens
    args = (tmp_path / "args").read_text()
    assert flag in args and args.strip().endswith("allow=") and "my task" in (args if provider == "hermes_cli" else (tmp_path / "stdin").read_text())
    config = json.loads((tmp_path / "config").read_text())
    assert config["permission"] == config["agent"]["panechorus"]["permission"] == {"*": "deny"}
    assert reply.model == ("h-1" if provider == "hermes_cli" else "m" if provider == "gemini_cli" else "")


async def test_opencode_says_what_went_wrong(monkeypatch):
    with pytest.raises(ProviderError, match="No credit left"):
        providers._from_opencode({"name": "O"}, '{"type": "error", "error": {"name": "APIError", "data": {"message": "No credit left"}}}')


@pytest.mark.parametrize("agent, message, expected", [
    ({"provider": "claude_cli"}, "Signed in with a Claude max subscription.", "Claude Max plan"),
    ({"provider": "claude_cli"}, "Signed in with an API key, which is billed per use, not to a Claude subscription.", "API key"),
    ({"provider": "codex_cli"}, "Logged in using ChatGPT.", "ChatGPT plan"),
    ({"provider": "copilot_cli"}, "Found it.", "GitHub account"),
    ({"provider": "gemini"}, "Connected.", "API key"),
    ({"provider": "openai_compatible", "endpoint": "http://127.0.0.1:11434/v1"}, "", "on this computer"),
    ({"provider": "openai_compatible", "endpoint": "https://api.example.com/v1"}, "", "api.example.com"),
])
def test_it_says_what_pays_for_an_agent(agent, message, expected):
    assert providers.paid_by(agent, message) == expected


@pytest.mark.parametrize("agent, expected", [
    ({"provider": "claude_cli", "model": "default", "lastModel": "claude-opus-5-6[1m]"}, "claude-opus-5-6"),
    ({"provider": "codex_cli", "model": "default"}, "Codex"),
    ({"provider": "openai_compatible", "model": "qwen2.5:latest"}, "qwen2.5"),
    ({"provider": "opencode_cli", "model": "opencode/big-pickle"}, "big-pickle"),
])
def test_the_model_fits_on_a_pointer(agent, expected):
    assert providers.model_name(agent) == expected


async def test_no_two_agents_have_the_same_name(client):
    state = await (await client.get("/api/state", headers=AUTH)).json()
    first, second = state["agents"][:2]
    given = {k: v for k, v in first.items() if k != "id"}
    reply = await client.put("/api/agents", json={**given, "shortTag": "Another"}, headers=AUTH)
    made = client.engine.store.agent((await reply.json())["id"])
    assert made["name"] == f"{first['name']} 2" and made["namedBy"] == "you"
    assert (await client.put("/api/agents", json={**second, "name": first["name"].upper()}, headers=AUTH)).status == 400


async def test_other_ai_apps_can_hand_over_tasks_but_not_approve(client, monkeypatch, tmp_path, until):
    engine = client.engine
    link = tmp_path / "link"
    link.mkdir()
    monkeypatch.setenv("PANECHORUS_HOME", str(link))
    call = lambda name, **given: asyncio.to_thread(  # noqa: E731
        mcp_bridge.answer, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": given}})
    text = lambda reply: reply["result"]["content"][0]["text"]  # noqa: E731

    assert "not running" in text(await call("list_agents"))
    mcp_bridge.connection_file().write_text(json.dumps({"port": client.port, "token": "bridge"}))
    assert "switched off" in text(await call("list_agents"))  # off until the user allows it
    engine.store.data["settings"]["allowOtherApps"] = True
    assert "agent-ollama" in text(await call("list_agents"))
    assert "Only the user" in text(await call("start_task", agent="agent-ollama", task="x", mode="control"))

    started = json.loads(text(await call("start_task", agent="agent-ollama", task="x")))
    await until(lambda: engine.approvals)
    checked = json.loads(text(await call("check_task", id=started["id"])))
    assert checked["status"] == "awaiting_approval" and "user" in checked["note"]
    bridge = {"Authorization": "Bearer bridge"}
    assert (await client.post(f"/api/approvals/{next(iter(engine.approvals))}", json={"approve": True}, headers=bridge)).status == 401
    assert (await client.get("/api/state", headers=bridge)).status == 401
    assert (await client.get("/api/bridge/agents", headers=AUTH)).status == 401
    await call("stop_task", id=started["id"])
    await until(lambda: not engine.running())
    assert engine.store.data["sessions"][0]["source"] == "other_app"


def program(path, version, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(["#!/bin/sh", f'[ "$1" = --version ] && echo "{version} (Claude Code)" && exit', *lines]) + "\n")
    path.chmod(0o755)
    return str(path)


@pytest.mark.skipif(sys.platform == "win32", reason="uses shell scripts")
async def test_the_newest_copy_of_a_cli_is_used_also_that_of_a_desktop_app(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", f"{tmp_path}/bin:/usr/bin:/bin")
    with pytest.raises(providers.ProviderError, match="no desktop app"):
        await providers.find_cli("claude")
    brought = tmp_path / ".config/Claude/claude-code"
    app = program(brought / "2.1.9/claude", "2.1.9")
    assert await providers.find_cli("claude") == app  # not on PATH at all
    on_path = program(tmp_path / "bin/claude", "2.1.40")
    assert await providers.find_cli("claude") == on_path
    updated = program(brought / "2.1.101/claude", "2.1.101")  # the desktop app updated itself
    assert await providers.find_cli("claude") == updated


@pytest.mark.skipif(sys.platform == "win32", reason="uses shell scripts")
async def test_a_cli_that_lost_a_safety_option_is_not_used_without_it(monkeypatch, tmp_path):
    program(tmp_path / "claude", "9.0.0", "echo \"error: unknown option '--restricted'\" >&2", "exit 1")
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(providers.ProviderError, match="keeps it safe"):
        await providers.ask({"id": "c", "name": "C", "provider": "claude_cli", "model": "default"}, "s", "p", ACTION_SCHEMA)


async def test_the_models_that_a_service_offers_now(client):
    async def offered(_request):
        return web.json_response({"data": [{"id": "models/new-1"}, {"id": "big-2"}]})

    app = web.Application()
    app.router.add_get("/v1/models", offered)
    async with TestServer(app) as service:
        client.engine.store.agent("agent-ollama")["endpoint"] = str(service.make_url("/v1"))
        response = await client.get("/api/agents/agent-ollama/models", headers=AUTH)
        assert await response.json() == ["big-2", "new-1"]
    assert (await client.get("/api/agents/agent-ollama/models", headers=AUTH)).status == 400  # not running any more
    assert (await client.get("/api/agents/agent-ollama/models")).status == 401
    assert (await client.post("/api/agents/agent-ollama/signin", json={}, headers=AUTH)).status == 400


@pytest.mark.skipif(sys.platform == "win32", reason="uses shell scripts")
async def test_signing_in_opens_the_official_program(monkeypatch, tmp_path, client, until):
    program(tmp_path / "codex", "1.0", f'echo "$@" > "{tmp_path}/args"')
    monkeypatch.setattr(providers.sys, "platform", "linux")  # a Mac always has its Terminal, see below
    monkeypatch.setenv("PATH", str(tmp_path))  # no terminal app here
    monkeypatch.setenv("HOME", str(tmp_path))
    assert (await client.post("/api/agents/agent-codex/signin", json={}, headers=AUTH)).status == 200
    await until(lambda: (tmp_path / "args").exists() and (tmp_path / "args").read_text() == "login\n")


def test_where_windows_desktop_apps_keep_their_cli(monkeypatch, tmp_path):
    monkeypatch.setattr(providers.sys, "platform", "win32")
    monkeypatch.setattr(providers.shutil, "which", lambda _name: None)
    monkeypatch.setattr(providers.Path, "home", lambda: tmp_path)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    claude, codex = tmp_path / "Roaming/Claude/claude-code/2.1.9/claude.exe", tmp_path / "Local/Programs/OpenAI/Codex/bin/codex.exe"
    for path in (claude, codex):
        path.parent.mkdir(parents=True)
        path.write_text("")
        path.chmod(0o755)
    assert providers._installed("claude") == [str(claude)] and providers._installed("codex") == [str(codex)]
    assert providers._installed("gemini") == []


async def test_a_local_model_is_downloaded_from_inside_the_app(client):
    asked, go = [], asyncio.Event()

    async def pull(request):
        asked.append((await request.json())["model"])
        answer = web.StreamResponse()
        await answer.prepare(request)
        if asked[-1] == "gone":
            await answer.write(b'{"error":"file does not exist"}\n')
            return answer
        await answer.write(b'{"status":"pulling","total":200,"completed":50}\n')
        await go.wait()
        await answer.write(b'{"status":"pulling","total":200,"completed":200}\n{"status":"success"}\n')
        return answer

    async def settled(done):
        for _ in range(200):
            if done():
                return
            await asyncio.sleep(0.01)
        raise AssertionError(client.engine.download)

    async def ask(model):
        return (await client.post("/api/agents/agent-ollama/download", json={"model": model}, headers=AUTH)).status

    app = web.Application()
    app.router.add_post("/api/pull", pull)
    agent = client.engine.store.agent("agent-ollama")
    async with TestServer(app) as service:
        agent["endpoint"], before = str(service.make_url("/v1")), agent["model"]
        assert await ask("small:1b") == 200
        await settled(lambda: client.engine.download["percent"] == 25)
        assert agent["model"] == before and await ask("other:1b") == 400  # one at a time
        go.set()
        await settled(lambda: client.engine.download is None and agent["lastStatus"] == "ready")
        assert agent["model"] == "small:1b"
        assert await ask("gone") == 200
        await settled(lambda: client.engine.download["error"])
        assert "file does not exist" in client.engine.download["error"] and agent["model"] == "small:1b"
        assert await ask("no; rm") == 400
    agent["endpoint"] = "https://api.example.com/v1"
    assert await ask("small:1b") == 400
    assert asked == ["small:1b", "gone"]


async def test_voice_can_be_switched_off_for_good(client):
    async def setting(**what):
        return (await client.put("/api/settings", json={"settings": what}, headers=AUTH)).status

    async def post(path, **data):
        response = await client.post(f"/api/voice/{path}", json=data, headers=AUTH)
        return response.status, (await response.json())["error"] if response.status != 200 else ""

    assert client.engine.state()["voice"]["parts"] == []
    assert "not downloaded" in (await post("hear"))[1]
    assert await setting(voiceHears="agent-gemini") == 200 and await setting(voiceHears="agent-ollama") == 400  # a local model has no voice service
    assert await setting(voiceSpeaks="browser") == 400 and await setting(voiceHears=5) == 400
    assert await setting(voice=False, voiceOnlyMe=True) == 200
    for path, data in (("install", {"part": "english"}), ("ready", {}), ("hear", {}), ("owner", {"sounds": ["AAAA"]}), ("say", {"text": "x"})):
        assert await post(path, **data) == (400, "Voice is switched off under Settings.")
    assert (await post("remove"))[0] == 200  # but it can always go
    assert client.engine.store.data["settings"]["voiceOnlyMe"] is False
    assert json.loads(client.engine.store.path.read_text(encoding="utf-8"))["settings"]["voice"] is False  # also after a restart
    assert await setting(voice=True) == 200
    assert (await client.delete("/api/agents/agent-gemini", headers=AUTH)).status == 200
    assert client.engine.store.data["settings"]["voiceHears"] == "app"


def use_program(monkeypatch, code, *args):
    async def find(_program):
        return "claude"

    monkeypatch.setattr(providers, "find_cli", find)
    monkeypatch.setattr(providers, "cli_command", lambda _agent, _path: [sys.executable, "-c", code, *map(str, args)])
    return {"name": "Claude", "provider": "claude_cli", "model": ""}


async def test_stopping_an_agent_ends_everything_that_its_cli_started(monkeypatch, tmp_path):
    inner = "import sys, time, pathlib; p = pathlib.Path(sys.argv[1]); (p / 'started').touch(); time.sleep(1.5); (p / 'went on').touch()"
    outer = "import subprocess, sys; subprocess.run([sys.executable, '-c', sys.argv[1], sys.argv[2]])"
    asking = asyncio.create_task(providers._cli(use_program(monkeypatch, outer, inner, tmp_path), "", "", {}))
    for _ in range(100):
        if (tmp_path / "started").exists():
            break
        await asyncio.sleep(0.1)
    asking.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asking
    await asyncio.sleep(2)
    assert [f.name for f in tmp_path.iterdir()] == ["started"]


async def test_an_answer_counts_even_if_the_cli_still_uses_its_folder(monkeypatch, tmp_path):
    """Windows cannot remove such a folder. Seen with Gemini."""
    left = "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3)'], stdin=-3, stdout=-3, stderr=-3)"
    agent = use_program(monkeypatch, left + """; print('{"result": "{\\\\"action\\\\": \\\\"wait\\\\"}"}')""")
    assert (await providers._cli(agent, "", "", {})).data == {"action": "wait"}


async def test_programs_and_sign_in_on_a_mac(tmp_path, monkeypatch):
    """An app opened with a double click has a short PATH there, and Terminal only runs what is in a file."""
    home, brew, started = tmp_path / "my home", tmp_path / "brew", []
    desktop_copy = home / "Library" / "Application Support" / "Claude" / "claude-code" / "2.1" / "claude"
    for file in (brew / "gemini", desktop_copy):
        file.parent.mkdir(parents=True)
        file.write_text("#!/bin/sh\n")
        file.chmod(0o755)
    monkeypatch.setattr(providers.sys, "platform", "darwin")
    monkeypatch.setattr(providers.Path, "home", lambda: home)
    monkeypatch.setattr(providers, "_MAC_PROGRAMS", (brew,))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    assert providers._installed("gemini") == [str(brew / "gemini")] and providers._installed("claude") == [str(desktop_copy)]
    assert providers._cli_environment()["PATH"].startswith(f"/usr/bin:/bin:{brew}:")

    async def found(program):
        return str(desktop_copy)

    class Started:
        def __init__(self, command, **_):
            started.append(command)

        def wait(self): ...

    monkeypatch.setattr(providers, "find_cli", found)
    monkeypatch.setattr(providers.subprocess, "Popen", Started)
    await providers.sign_in({"name": "Claude", "provider": "claude_cli"})
    *opener, file = started[0]
    text = providers.Path(file).read_text()
    providers.Path(file).unlink()
    assert opener == ["open", "-a", "Terminal"] and file.endswith(".command") and f"exec '{desktop_copy}'" in text and 'rm -f "$0"' in text



def shown(store):
    return [a["id"] for a in store.agents if a["added"]]


def as_new(store):
    """The other tests start with everybody connected."""
    store.data = Store(store.directory / "nowhere").data
    assert shown(store) == []  # a new user has no agents yet, only suggestions for the setup
    return store


async def test_only_agents_that_the_user_connected_are_theirs(client, monkeypatch):
    store = as_new(client.engine.store)

    async def check(agent):
        return ("ready", "ok") if agent["id"] == "agent-claude-code" else ("unconfigured", "not installed")

    monkeypatch.setattr(providers, "check", check)
    await client.engine.check_all()
    assert shown(store) == ["agent-claude-code"] and store.default_agent()["id"] == "agent-claude-code"
    assert sum(a["isDefault"] for a in store.agents) == 1
    # One that worked before stays, whatever happens to it, and so does one with a key that is not right yet.
    monkeypatch.setattr(providers, "check", lambda _agent: asyncio.sleep(0, ("error", "no answer")))
    await client.engine.check_all()
    await client.put("/api/agents/agent-gemini/key", json={"key": "k"}, headers=AUTH)
    assert shown(store) == ["agent-gemini", "agent-claude-code"] and store.default_agent()["id"] == "agent-claude-code"


async def test_a_suggestion_nobody_sees_keeps_no_name_from_the_user(client):
    store = as_new(client.engine.store)
    mine = {"name": "Gemini", "shortTag": "Gemini", "provider": "openai_compatible", "model": "m", "endpoint": "http://127.0.0.1:1/v1", "cursorColor": "#112233"}
    answer = await client.put("/api/agents", json=mine, headers=AUTH)
    assert answer.status == 200
    assert [a["name"] for a in store.agents if a["added"]] == ["Gemini"] and store.agent("agent-gemini") is None
    assert store.default_agent()["id"] == (await answer.json())["id"]
    assert (await client.put("/api/agents", json={**mine, "name": "Other"}, headers=AUTH)).status == 400  # that one is seen


def test_agents_from_before_are_all_kept(tmp_path):
    store = Store(tmp_path)
    for agent in store.agents:
        del agent["added"]
    store.agent("agent-ollama")["lastStatus"] = "unreachable"
    store.agent("agent-gemini").update(lastStatus="unconfigured", pet="frog")
    store.agent("agent-claude")["paidBy"] = "API key"
    store.agent("agent-codex")["lastStatus"] = "ready"
    store.data["sessions"] = [{"agentName": "Claude Code CLI"}]
    store.agents.append({**store.agent("agent-ollama"), "id": "agent-mine", "name": "Mine"})
    store.save()
    assert shown(Store(tmp_path)) == ["agent-gemini", "agent-claude", "agent-codex", "agent-claude-code", "agent-mine"]


def test_a_new_user_is_asked_by_the_pet_and_others_as_before(tmp_path):
    store = Store(tmp_path)
    assert store.data["settings"]["askStyle"] == "pet"
    store.data["settings"]["askStyle"] = "card"
    store.save()
    assert Store(tmp_path).data["settings"]["askStyle"] == "card"
