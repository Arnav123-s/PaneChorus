import asyncio
import json
import sys

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from fakes import step
from panechorus import mcp_bridge, providers, secrets_store
from panechorus.actions import ACTION_SCHEMA, InvalidAction
from panechorus.providers import ProviderError
from panechorus.server import PORTS, create_app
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


async def test_settings_and_agents_are_validated(client):
    put = lambda path, data: client.put(path, json=data, headers=AUTH)  # noqa: E731
    assert (await put("/api/settings", {"policy": {"confirmFileDelete": "no"}})).status == 400
    assert (await put("/api/settings", {"settings": {"maxStepsPerTask": True}})).status == 400
    assert (await put("/api/settings", {"policy": {"unknown": True}})).status == 400
    assert (await put("/api/settings", {"policy": {"confirmFileDelete": False}})).status == 200
    assert client.engine.store.data["policy"]["confirmFileDelete"] is False

    assert (await client.post("/api/agents/agent-ollama/pointer", json={"shown": False}, headers=AUTH)).status == 200
    assert client.engine.store.agent("agent-ollama")["showPointer"] is False
    assert (await client.post("/api/agents/nobody/pointer", json={"shown": False}, headers=AUTH)).status == 400

    agent = {"name": "Mine", "provider": "openai_compatible", "model": "m", "endpoint": "http://localhost:1/v1", "cursorColor": "#123456"}
    assert (await put("/api/agents", {**agent, "model": "--dangerous"})).status == 400
    assert (await put("/api/agents", {**agent, "endpoint": "file:///x"})).status == 400
    assert (await put("/api/agents", {**agent, "shortTag": "Gemini"})).status == 400
    created = (await (await put("/api/agents", agent)).json())["id"]
    assert (await put(f"/api/agents/{created}/key", {"key": "k-123"})).status == 200
    assert client.saved[created] == "k-123"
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

    async def missing(_request):
        return web.json_response({}, status=404)

    app.router.add_post("/bad/chat/completions", missing)
    async with TestServer(app) as server:
        agent = {"id": "a", "name": "A", "provider": "openai_compatible", "model": "m", "endpoint": str(server.make_url("/v1")), "supportsVision": False}
        reply = await providers.ask(agent, "sys", "hello", ACTION_SCHEMA, b"img")
        assert reply.data == {"action": "wait"} and reply.tokens == 10
        assert seen[0][1]["max_tokens"] and seen[0][1]["temperature"] == 0  # keeps small local models in check
        assert seen[0][0] == "Bearer k" and seen[0][1]["messages"][1]["content"] == "hello"  # no picture without vision
        with pytest.raises(ProviderError, match="does not have the model"):
            await providers.ask({**agent, "endpoint": str(server.make_url("/bad"))}, "s", "p", ACTION_SCHEMA)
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
])
async def test_more_clis_can_only_answer(monkeypatch, tmp_path, provider, output, flag, tokens):
    (tmp_path / "answer").write_text(output)
    script = tmp_path / providers.CLI_PROGRAMS[provider]
    script.write_text('#!/bin/sh\nd="$(dirname "$0")"\necho "$@ allow=$COPILOT_ALLOW_ALL" > "$d/args"\ncat > "$d/stdin"\ncat "$d/answer"\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    monkeypatch.setenv("COPILOT_ALLOW_ALL", "true")
    reply = await providers.ask({"id": "c", "name": "C", "provider": provider, "model": "default"}, "sys", "my task", ACTION_SCHEMA)
    assert reply.data == {"action": "wait"} and reply.tokens == tokens
    args = (tmp_path / "args").read_text()
    assert flag in args and args.strip().endswith("allow=") and "my task" in (tmp_path / "stdin").read_text()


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
