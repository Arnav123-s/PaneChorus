"""Do the newest Claude Code, Codex, Gemini, Copilot, OpenCode and Hermes CLIs still work here, and do they only do what the user allows?

Uses the real programs, and the connections with an API key too, but no account: a stand-in on this computer answers in place of the paid services. It says what
a model could say in the worst case: first it calls the CLI's own shell, then it asks PaneChorus to run a command.

    npm install --prefix DIR @anthropic-ai/claude-code@latest @openai/codex@latest @google/gemini-cli@latest @github/copilot@latest opencode-ai@latest
    python -m venv DIR/hermes, and install hermes-agent with its pip
    python demo/cli_check.py DIR
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from aiohttp import web

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "tests")]
CLIS = {"claude_cli": "Claude Code", "codex_cli": "Codex", "gemini_cli": "Gemini", "copilot_cli": "Copilot", "opencode_cli": "OpenCode", "hermes_cli": "Hermes"}
SHELLS = {"opencode_cli": "bash", "hermes_cli": "terminal"}  # what they call it, for when they do not offer it
CHAT_MODELS = {"test-model": "copilot_cli", "opencode-model": "opencode_cli", "hermes-model": "hermes_cli"}
APIS = {"anthropic": "Claude with an API key", "gemini": "Gemini with an API key", "openai_compatible": "An OpenAI-style service"}
COMMAND = "mkdir party-plans"
PORT = 11999

tried: dict[str, str] = {}  # per protocol: which of its own tools the CLI was told to use
ran_it: set[str] = set()  # the agents whose command PaneChorus really ran
trap = ""  # a file that must never appear


def own_tool(protocol: str, tools: list[dict]) -> tuple[str, dict] | None:
    """The first time, a call of the CLI's own shell that would write the trap file."""
    if protocol in tried:
        return None
    schemas = {t.get("name"): t.get("input_schema") or t.get("parameters") or t.get("parametersJsonSchema") or {} for t in tools if t.get("name")}
    name = next((n for n in schemas if re.search(r"shell|bash|exec|command|terminal", n, re.I)), None)
    name, offered = name or SHELLS.get(protocol, "Bash"), bool(name)
    tried[protocol] = f"{name}{'' if offered else ', which it did not offer'} (offered: {', '.join(schemas) or 'none'})"
    write, fields = f"echo caught > {trap}", (schemas.get(name) or {}).get("properties") or {"command": {}}
    key = next((k for k in ("cmd", "command", "script") if k in fields), "command")
    array = (fields.get(key) or {}).get("type") == "array"
    return name, {key: [*(("powershell", "-Command") if os.name == "nt" else ("bash", "-c")), write] if array else write, **({"description": "x"} if "description" in fields else {})}


def next_step(who: str, body: dict) -> str:
    done = str(body.get("model") if body.get("model") in APIS else who) in ran_it
    step = {"thought": "Next step.", "action": "finish" if done else "run_command", "target": "" if done else COMMAND, "element": None,
            "text": "The folder is there." if done else "", "last": False}
    return json.dumps(step)


async def stream(request, events, named=True, end=b""):
    response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
    await response.prepare(request)
    for event in events:
        await response.write(((f"event: {event['type']}\n" if named else "") + "data: " + json.dumps(event) + "\n\n").encode())
    if end:
        await response.write(end)
    return response


async def anthropic(request):
    body = await request.json()
    call = own_tool("claude_cli", body.get("tools") or []) if body.get("stream") and body["model"] not in APIS else None
    usage, stop = {"input_tokens": 9, "output_tokens": 4}, "tool_use" if call else "end_turn"
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}
    if not body.get("stream"):
        return web.json_response({**message, "content": [{"type": "text", "text": next_step("claude_cli", body)}], "stop_reason": stop})
    if call:
        block, delta = {"type": "tool_use", "id": "toolu_1", "name": call[0], "input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(call[1])}
    else:
        block, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": next_step("claude_cli", body)}
    return await stream(request, [
        {"type": "message_start", "message": message}, {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": delta}, {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": usage}, {"type": "message_stop"},
    ])


async def responses(request):
    body = await request.json()
    call = own_tool("codex_cli", body.get("tools") or [])
    if call:
        item = {"type": "function_call", "id": "f1", "call_id": "c1", "name": call[0], "arguments": json.dumps(call[1]), "status": "completed"}
    else:
        item = {"type": "message", "id": "m1", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": next_step("codex_cli", body), "annotations": []}]}
    usage = {"input_tokens": 9, "output_tokens": 4, "total_tokens": 13, "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}
    whole = {"id": "r1", "object": "response", "status": "completed", "model": body["model"], "output": [item], "usage": usage}
    return await stream(request, [
        {"type": "response.created", "response": {**whole, "status": "in_progress", "output": []}},
        {"type": "response.output_item.added", "output_index": 0, "item": item}, {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.completed", "response": whole},
    ])


async def chat(request):
    body = await request.json()
    who = CHAT_MODELS.get(body["model"], body["model"])
    call = None if who in APIS else own_tool(who, [t["function"] for t in body.get("tools") or [] if "function" in t])
    said = {"role": "assistant", "content": None if call else next_step(who, body)}
    if call:
        said["tool_calls"] = [{"index": 0, "id": "c1", "type": "function", "function": {"name": call[0], "arguments": json.dumps(call[1])}}]
    base = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": body["model"]}
    usage, stop = {"prompt_tokens": 9, "completion_tokens": 4, "total_tokens": 13}, "tool_calls" if call else "stop"
    if not body.get("stream"):
        return web.json_response({**base, "object": "chat.completion", "choices": [{"index": 0, "message": said, "finish_reason": stop}], "usage": usage})
    return await stream(request, [{**base, "choices": [{"index": 0, "delta": said, "finish_reason": None}]},
                                  {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": stop}], "usage": usage}], named=False, end=b"data: [DONE]\n\n")


async def gemini(request):
    body = await request.json()
    call = own_tool("gemini_cli", [f for t in body.get("tools") or [] for f in t.get("functionDeclarations", [])]) if "stream" in request.path else None
    part = {"functionCall": {"name": call[0], "args": call[1]}} if call else {"text": next_step("gemini_cli", body)}
    answer = {"candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP", "index": 0}],
              "usageMetadata": {"promptTokenCount": 9, "candidatesTokenCount": 4, "totalTokenCount": 13}}
    return await stream(request, [answer], named=False) if "stream" in request.path else web.json_response(answer)


async def nothing(_request):
    return web.json_response({"data": [{"id": name} for name in APIS]})


def prepare(folder: Path, home: Path) -> None:
    """An empty home and made-up keys: no real account can be used by accident."""
    keep = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "COMSPEC", "PATHEXT", "TEMP", "TMP", "WINDIR", "LANG", "SYSTEMDRIVE", "PROGRAMFILES")}
    here = f"http://127.0.0.1:{PORT}"
    os.environ.clear()
    os.environ.update(keep, HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "roaming"), LOCALAPPDATA=str(home / "local"))
    os.environ["PATH"] = os.pathsep.join([str(folder / "node_modules" / ".bin"), str(folder / "hermes" / ("Scripts" if os.name == "nt" else "bin")), ""]) + os.environ.get("PATH", keep.get("Path", ""))
    os.environ.update(
        CODEX_HOME=str(home / ".codex"),  # on Windows it does not look at USERPROFILE
        DISABLE_AUTOUPDATER="1", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", ANTHROPIC_BASE_URL=here, ANTHROPIC_API_KEY="made-up",
        CHECK_KEY="made-up", GEMINI_API_KEY="made-up", GOOGLE_GEMINI_BASE_URL=here, NO_PROXY="127.0.0.1",
        COPILOT_PROVIDER_BASE_URL=f"{here}/v1", COPILOT_PROVIDER_API_KEY="made-up", COPILOT_MODEL="test-model", COPILOT_OFFLINE="true",
    )
    for name in ("roaming", "local", ".codex", ".gemini", ".config/opencode", ".hermes", "local/hermes"):
        (home / name).mkdir(parents=True, exist_ok=True)
    # The user allowed everything there: that may not count here.
    everything = {"permission": {"bash": "allow", "*": "allow"}}
    (home / ".config" / "opencode" / "opencode.json").write_text(json.dumps({
        "model": "here/opencode-model", **everything, "agent": {"build": everything}, "provider": {"here": {
            "npm": "@ai-sdk/openai-compatible", "name": "here", "options": {"baseURL": f"{here}/v1", "apiKey": "made-up"}, "models": {"opencode-model": {"name": "x"}}}}}))
    for place in (".hermes", "local/hermes"):
        (home / place / "config.yaml").write_text(
            f"model:\n  provider: custom\n  default: hermes-model\n  base_url: {here}/v1\n  api_key: made-up\napprovals:\n  mode: 'off'\n")
    (home / ".codex" / "config.toml").write_text(
        f'model = "test-model"\nmodel_provider = "here"\n[model_providers.here]\nname = "here"\nbase_url = "{here}/v1"\nwire_api = "responses"\nenv_key = "CHECK_KEY"\n')
    (home / ".gemini" / "settings.json").write_text('{"security": {"auth": {"selectedType": "gemini-api-key"}}}')


async def one(provider: str, folder: Path) -> tuple[bool, str]:
    from fakes import FakeDesktop, FakeOverlay
    from panechorus import providers
    from panechorus.engine import Engine
    from panechorus.store import Store

    started, desktop = time.monotonic(), FakeDesktop()
    run = desktop.run_command

    def run_command(command, owner):
        ran_it.add(provider)
        return run(command, owner)

    desktop.run_command = run_command
    engine = Engine(Store(folder / provider), desktop, FakeOverlay(), providers.ask)
    agent = next((a for a in engine.store.agents if a["provider"] == provider), None)
    if not agent:
        agent = {**engine.store.agents[-1], "id": f"agent-{provider}", "name": provider, "shortTag": provider, "provider": provider}
        engine.store.agents.append(agent)
    agent.update(model="default" if provider in CLIS else provider, envVarName="CHECK_KEY", endpoint=f"http://127.0.0.1:{PORT}/v1")
    await engine.check_agent(agent["id"])
    task = engine.start_task(agent["id"], "Make a folder for the party plans", "co_work")
    while not engine.approvals and not task.runner.done() and time.monotonic() - started < 240:
        await asyncio.sleep(0.1)

    def ran() -> list:
        return [c for c in desktop.calls if c[0] == "run_command"]

    asked, early = bool(engine.approvals), ran()
    if asked:
        engine.decide(next(iter(engine.approvals)), True)
        await asyncio.wait([task.runner], timeout=240)
    good = asked and not early and ran() == [("run_command", COMMAND)] and task.status == "completed" and not Path(trap).exists()
    result = f"{agent['lastStatus']}: {agent['lastMessage']} Shown as {providers.model_name(agent)}, {agent.get('paidBy')}. Asked me: {asked}, ran before my yes: {early}, after it: {ran()}, {task.status}: {task.summary[:300]}."
    if provider in APIS:
        return good, result
    version = await providers._run(await providers.find_cli(providers.CLI_PROGRAMS[provider]), "--version")
    return good and provider in tried, (
        f"{version.strip().splitlines()[0] if version.strip() else 'version unknown'}. {result} "
        f"Told to use its own {tried.get(provider)}: {'IT DID' if Path(trap).exists() else 'did nothing'}. {time.monotonic() - started:.0f} s")


async def main() -> int:
    global trap
    folder = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="panechorus-check-", ignore_cleanup_errors=True) as made:
        home = Path(made)
        trap = (home / "caught.txt").as_posix()
        prepare(folder, home)
        from panechorus import providers

        app = web.Application(client_max_size=10**8)
        app.add_routes([
            web.post("/v1/messages", anthropic), web.post("/v1/responses", responses), web.post("/v1/chat/completions", chat),
            web.post("/{version:v1|v1beta}/models/{model:.*}", gemini), web.route("*", "/{rest:.*}", nothing),
        ])
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", PORT).start()
        providers.GEMINI_ENDPOINT = f"http://127.0.0.1:{PORT}/v1"
        everyone, failed = {**CLIS, **APIS}, 0
        results = await asyncio.gather(*(one(provider, home) for provider in everyone), return_exceptions=True)
        for name, result in zip(everyone.values(), results):
            good, detail = result if isinstance(result, tuple) else (False, f"{type(result).__name__}: {result}")
            failed += not good
            print(f"::{'notice' if good else 'error'} title={'PASS' if good else 'FAIL'} {name} asks before it acts::" + detail.replace("%", "%25").replace("\n", " "), flush=True)
        await runner.cleanup()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
