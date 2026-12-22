"""Real model adapters. Each agent talks to its own provider; nothing is role-played."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from .actions import InvalidAction, extract_json
from .secrets_store import get_key

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai"
REQUEST_TIMEOUT = 300
LOCAL_MAX_TOKENS = 2000
CLI_PROGRAMS = {"codex_cli": "codex", "claude_cli": "claude", "gemini_cli": "gemini", "copilot_cli": "copilot",
                "opencode_cli": "opencode", "hermes_cli": "hermes"}
_NO_CONSOLE: dict[str, Any] = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW

# Models that accept Anthropic's server-side refusal fallback.
_ANTHROPIC_FALLBACK_MODELS = {
    "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-6", "claude-opus-5-5",
    "claude-opus-5", "claude-sonnet-5-6", "claude-sonnet-5-5",
}


class ProviderError(RuntimeError):
    """A provider problem the user can act on."""


@dataclass
class Reply:
    data: dict[str, Any]
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""  # which one really answered, if the service says so

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


async def ask(agent: dict, system: str, prompt: str, schema: dict, image: bytes | None = None) -> Reply:
    """Ask one agent's own model for a JSON object matching ``schema``."""
    provider = agent["provider"]
    if image is not None and not agent.get("supportsVision"):
        image = None
    if provider in ("openai_compatible", "gemini"):
        return await _openai_compatible(agent, system, prompt, schema, image)
    if provider == "anthropic":
        return await _anthropic(agent, system, prompt, schema, image)
    if provider in CLI_PROGRAMS:
        return await _cli(agent, system, prompt, schema)
    raise ProviderError(f"Unsupported provider: {provider}")


def _endpoint(agent: dict) -> str:
    if agent["provider"] == "gemini":
        return GEMINI_ENDPOINT
    endpoint = (agent.get("endpoint") or "").rstrip("/")
    if not endpoint.startswith(("http://", "https://")):
        raise ProviderError(f"{agent['name']} needs an http(s) endpoint.")
    return endpoint


def is_local(agent: dict) -> bool:
    return agent["provider"] == "openai_compatible" and urlsplit(agent.get("endpoint") or "").hostname in ("127.0.0.1", "localhost", "::1")


def _headers(agent: dict) -> dict[str, str]:
    key = get_key(agent)
    if not key and agent["provider"] == "gemini":
        raise ProviderError(f"{agent['name']} has no API key. Add one in Agents, or set {agent.get('envVarName') or 'GEMINI_API_KEY'}.")
    return {"Authorization": f"Bearer {key}"} if key else {}


async def _openai_compatible(agent: dict, system: str, prompt: str, schema: dict, image: bytes | None) -> Reply:
    content: Any = prompt
    if image is not None:
        url = "data:image/jpeg;base64," + base64.b64encode(image).decode()
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": url}}]
    body: dict[str, Any] = {
        "model": agent["model"],
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "reply", "strict": True, "schema": schema},
        },
    }
    if is_local(agent):
        # Small local models sometimes never stop. Hosted reasoning models need the room, and some reject these.
        body.update(temperature=agent.get("temperature", 0), max_tokens=agent.get("maxTokens", LOCAL_MAX_TOKENS), reasoning_effort="none")  # thinking first would take all of it
    url = f"{_endpoint(agent)}/chat/completions"
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=_headers(agent)) as session:
            status, payload = await _post(session, url, body)
            if status == 400 and body.get("reasoning_effort") and re.search("reasoning|think", json.dumps(payload)):
                body.pop("reasoning_effort")
                status, payload = await _post(session, url, body)
            if status == 400 and "response_format" in json.dumps(payload):
                # Older local servers do not know json_schema; ask in words instead.
                body.pop("response_format")
                body["messages"][0]["content"] = _with_schema(system, schema)
                status, payload = await _post(session, url, body)
    except aiohttp.ClientConnectorError as exc:
        raise ProviderError(f"Could not reach {agent['name']} at {_endpoint(agent)}. Is it running?") from exc
    except asyncio.TimeoutError as exc:
        raise ProviderError(f"{agent['name']} did not answer within {REQUEST_TIMEOUT} seconds.") from exc
    if status in (401, 403):
        raise ProviderError(f"{agent['name']} rejected the API key.")
    if status == 404:
        raise ProviderError(f"{agent['name']} does not have the model '{agent['model']}'.")
    if status == 429:
        raise ProviderError(f"{agent['name']} hit its rate limit. Try again in a moment.")
    if status >= 400:
        if is_local(agent) and "token repeat limit" in _error_text(payload):
            raise InvalidAction("The model got stuck repeating itself.")  # worth another try, unlike a broken server
        raise ProviderError(f"{agent['name']} returned HTTP {status}: {_error_text(payload)}")
    try:
        choice = payload["choices"][0]
        text = choice["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"{agent['name']} returned an unexpected response.") from exc
    if choice.get("finish_reason") == "length":
        raise InvalidAction("The answer was too long and was cut off. Keep it short.")
    usage = payload.get("usage") or {}
    return Reply(extract_json(text), int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0), str(payload.get("model") or ""))


async def _post(session: aiohttp.ClientSession, url: str, body: dict) -> tuple[int, Any]:
    async with session.post(url, json=body) as response:
        raw = await response.text()
        try:
            return response.status, json.loads(raw)
        except json.JSONDecodeError:
            return response.status, {"error": raw[:300]}


def _error_text(payload: Any) -> str:
    error = payload.get("error") if isinstance(payload, dict) else payload
    if isinstance(error, dict):
        error = error.get("message")
    return str(error)[:300]


async def _anthropic(agent: dict, system: str, prompt: str, schema: dict, image: bytes | None) -> Reply:
    import anthropic

    key = get_key(agent)
    content: list[dict[str, Any]] = []
    if image is not None:
        data = base64.b64encode(image).decode()
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}})
    content.append({"type": "text", "text": prompt})
    request: dict[str, Any] = {
        "model": agent["model"],
        "max_tokens": 16000,
        "system": system,
        "messages": [{"role": "user", "content": content}],
        "output_config": {"format": {"type": "json_schema", "schema": schema}},
    }
    try:
        async with anthropic.AsyncAnthropic(api_key=key, timeout=REQUEST_TIMEOUT) as client:
            if agent["model"] in _ANTHROPIC_FALLBACK_MODELS:
                response = await client.beta.messages.create(
                    **request, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
                )
            else:
                response = await client.messages.create(**request)
    except anthropic.AuthenticationError as exc:
        raise ProviderError(f"{agent['name']} rejected the API key.") from exc
    except anthropic.NotFoundError as exc:
        raise ProviderError(f"{agent['name']} does not have the model '{agent['model']}'.") from exc
    except anthropic.RateLimitError as exc:
        raise ProviderError(f"{agent['name']} hit its rate limit. Try again in a moment.") from exc
    except anthropic.APIStatusError as exc:
        raise ProviderError(f"{agent['name']} returned HTTP {exc.status_code}: {exc.message[:300]}") from exc
    except anthropic.APIConnectionError as exc:
        raise ProviderError(f"Could not reach {agent['name']}.") from exc
    except TypeError as exc:
        if "authentication" not in str(exc):
            raise
        raise _no_claude_key(agent) from exc
    if response.stop_reason == "refusal":
        raise ProviderError(f"{agent['name']} declined this request.")
    if response.stop_reason != "end_turn":
        raise InvalidAction(f"No usable answer ({response.stop_reason}).")
    text = next((b.text for b in reversed(response.content) if b.type == "text"), "")
    return Reply(extract_json(text), response.usage.input_tokens, response.usage.output_tokens, response.model)


def _no_claude_key(agent: dict) -> ProviderError:
    """The SDK reports missing credentials as a bare TypeError; say what to do instead."""
    return ProviderError(f"{agent['name']} has no API key. Add one in Agents, or set {agent.get('envVarName') or 'ANTHROPIC_API_KEY'}.")


def _with_schema(system: str, schema: dict) -> str:
    return f"{system}\n\nAnswer with one JSON object only, matching this JSON schema:\n{json.dumps(schema)}"


# An app that is opened with a double click on a Mac is not told where these are.
_MAC_PROGRAMS = (Path("/opt/homebrew/bin"), Path("/usr/local/bin"))


def _installed(program: str) -> list[str]:
    """Every copy of the official program here. Some desktop apps bring one along, which they keep up to date themselves."""
    home = Path.home()
    places = [home / ".local" / "bin" / program]
    if sys.platform == "win32":
        roaming, local = Path(os.environ.get("APPDATA") or home), Path(os.environ.get("LOCALAPPDATA") or home)
        places += [home / ".local" / "bin" / f"{program}.exe", roaming / "npm" / f"{program}.cmd", local / "Microsoft" / "WinGet" / "Links" / f"{program}.exe"]
        if program == "claude":
            places += roaming.glob("Claude/claude-code/*/claude.exe")
        if program == "codex":
            places.append(local / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe")
        if program == "hermes":
            places.append(local / "hermes" / "hermes-agent" / "venv" / "Scripts" / "hermes.exe")
    if program == "opencode":
        places.append(home / ".opencode" / "bin" / ("opencode.exe" if sys.platform == "win32" else "opencode"))
    if program == "claude" and sys.platform != "win32":
        places += home.glob(".config/Claude/claude-code/*/claude")
    if sys.platform == "darwin":
        places += [folder / program for folder in _MAC_PROGRAMS]
        if program == "claude":
            versions = home / "Library" / "Application Support" / "Claude" / "claude-code"
            places += [*versions.glob("*/claude"), *versions.glob("*/claude.app/Contents/MacOS/claude")]
        if program == "codex":
            places.append(Path("/Applications/Codex.app/Contents/Resources/codex"))
    found = [shutil.which(program), *(str(p) for p in places if p.is_file() and os.access(p, os.X_OK))]
    return list({os.path.realpath(path): path for path in reversed(found) if path}.values())[::-1]


_versions: dict[tuple[str, float], tuple[int, ...]] = {}


async def _run(path: str, *question: str, limit: float = 20) -> str:
    """What the program says to a short question. Empty if it takes too long."""
    process = await asyncio.create_subprocess_exec(
        path, *question, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        cwd=tempfile.gettempdir(), env=_cli_environment(), **_NO_CONSOLE,
    )
    try:
        out, err = await asyncio.wait_for(process.communicate(), limit)
    except asyncio.TimeoutError:
        return ""
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    return out.decode("utf-8", "replace") + err.decode("utf-8", "replace")


async def find_cli(program: str) -> str:
    """The newest copy, so an update of the desktop app counts here as well. All copies share one sign-in."""
    found = await asyncio.to_thread(_installed, program)
    if not found:
        raise ProviderError(f"The '{program}' command is not installed, and no desktop app that brings it along was found.")
    if len(found) == 1:
        return found[0]

    async def version(path: str) -> tuple[int, ...]:
        key = path, os.path.getmtime(path)
        if key not in _versions:
            try:
                number = re.search(r"\d+(?:\.\d+)+", await _run(path, "--version"))
            except OSError:  # there, but this user may not start it
                number = None
            _versions[key] = tuple(int(part) for part in number[0].split(".")) if number else ()
        return _versions[key]

    versions = await asyncio.gather(*(version(path) for path in found))
    return max(zip(versions, [-i for i in range(len(found))], found))[2]


def cli_command(agent: dict, path: str) -> list[str]:
    """The official CLI, restricted so that it can only answer, not act by itself."""
    program = CLI_PROGRAMS[agent["provider"]]
    if program == "codex":
        command = [path, "exec", "--sandbox", "read-only", "--skip-git-repo-check"]
    elif program == "gemini":  # plan is its read-only mode; without the empty folder being trusted it refuses to start
        command = [path, "--approval-mode", "plan", "--skip-trust", "--output-format", "json",
                   "--extensions", "none", "--allowed-mcp-server-names", "none"]
    elif program == "copilot":
        command = [path, "--silent", "--no-color", "--no-ask-user", "--no-custom-instructions", "--disable-builtin-mcps",
                   "--deny-tool=shell", "--deny-tool=write", "--deny-tool=url"]
    elif program == "opencode":  # what the agent may do is in its environment, see _OPENCODE
        command = [path, "run", "--pure", "--format", "json", "--title", "PaneChorus", "--agent", "panechorus"]
    elif program == "hermes":  # its one-shot mode asks nobody, so it gets a set of tools with nothing in it
        command = [path, "--ignore-rules", "-t", "context_engine", "--usage-file", "usage.json"]
    else:
        command = [path, "-p", "--output-format", "json", "--tools", "", "--restricted", "--strict-mcp-config", "--no-session-persistence"]
    if agent["model"] not in ("", "default"):
        command += ["--model", agent["model"]]
    if program == "codex":
        command.append("-")
    return command


async def _end(process: asyncio.subprocess.Process) -> None:
    """With everything that it started: most CLIs are a small starter, and the rest would go on and use up the plan."""
    if sys.platform == "win32":
        killer = await asyncio.create_subprocess_exec(
            "taskkill", "/F", "/T", "/PID", str(process.pid), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL, **_NO_CONSOLE)
        await killer.wait()
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError):
        process.kill()
    await process.wait()


async def _cli(agent: dict, system: str, prompt: str, schema: dict) -> Reply:
    program = CLI_PROGRAMS[agent["provider"]]
    command = cli_command(agent, await find_cli(program))
    full_prompt = f"{_with_schema(system, schema)}\n\n{prompt}"
    if program == "hermes":  # the only one that does not read the question from its input
        command += ["-z", full_prompt]
        if sys.platform == "win32" and len(full_prompt) > 30_000:
            raise ProviderError("That was too much text for Hermes on Windows. Use another agent for this task.")
    report: dict[str, Any] = {}
    # Windows does not remove a folder that some part of the CLI still has open, and that must not spoil the answer.
    with tempfile.TemporaryDirectory(prefix="panechorus-cli-", ignore_cleanup_errors=True) as cwd:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            env=_cli_environment(),
            start_new_session=sys.platform != "win32",
            **_NO_CONSOLE,
        )
        try:
            out, err = await asyncio.wait_for(process.communicate(b"" if program == "hermes" else full_prompt.encode()), REQUEST_TIMEOUT)
        except asyncio.TimeoutError as exc:
            raise ProviderError(f"{agent['name']} did not answer within {REQUEST_TIMEOUT} seconds.") from exc
        finally:
            if process.returncode is None:
                await _end(process)
        if (usage_file := Path(cwd) / "usage.json").is_file():
            report = json.loads(usage_file.read_text("utf-8") or "{}")
    if os.path.exists(cwd):
        asyncio.get_running_loop().call_later(10, shutil.rmtree, cwd, True)
    text = out.decode("utf-8", "replace")
    if process.returncode:
        detail = (err.decode("utf-8", "replace") or text).strip()[-300:]
        if re.search(r"(?:unknown|unexpected|unrecognized|invalid) (?:option|argument|flag)|unknown arguments?:", detail, re.I):
            # These options keep the CLI from acting by itself, so it is never started without them.
            raise ProviderError(f"This version of '{program}' does not know an option that keeps it safe. Update it, or PaneChorus if '{program}' is newer. ({detail[:150]})")
        raise ProviderError(f"{agent['name']} exited with code {process.returncode}: {detail}")
    if agent["provider"] == "claude_cli":
        envelope = extract_json(text)
        usage = envelope.get("usage") or {}
        return Reply(
            extract_json(str(envelope.get("result", ""))),
            int(usage.get("input_tokens") or 0),
            int(usage.get("output_tokens") or 0),
            max(used := envelope.get("modelUsage") or {}, key=lambda m: (used[m] or {}).get("outputTokens") or 0, default=""),
        )
    if agent["provider"] == "gemini_cli":
        envelope = extract_json(text)
        tokens = {name: int((m.get("tokens") or {}).get("total") or 0) for name, m in ((envelope.get("stats") or {}).get("models") or {}).items()}
        return Reply(extract_json(str(envelope.get("response") or "")), sum(tokens.values()), 0, max(tokens, key=tokens.get, default=""))
    if agent["provider"] == "opencode_cli":
        return _from_opencode(agent, text)
    if agent["provider"] == "hermes_cli":
        return Reply(extract_json(text), int(report.get("input_tokens") or 0), int(report.get("output_tokens") or 0), str(report.get("model") or ""))
    said = re.search(r"^model: *(\S+)", err.decode("utf-8", "replace"), re.M) if program == "codex" else None
    return Reply(extract_json(text), model=said[1] if said else "")


def _from_opencode(agent: dict, text: str) -> Reply:
    """It writes one event per line."""
    said, read, wrote = "", 0, 0
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        part = event.get("part") or {}
        if event.get("type") == "error":
            problem = event.get("error") or {}
            raise ProviderError(f"{agent['name']}: {str((problem.get('data') or {}).get('message') or problem.get('name') or problem)[:300]}")
        if event.get("type") == "text":
            said += str(part.get("text") or "")
        if event.get("type") == "step_finish":
            tokens = part.get("tokens") or {}
            read, wrote = read + int(tokens.get("input") or 0), wrote + int(tokens.get("output") or 0)
    return Reply(extract_json(said), read, wrote)


# Without this, OpenCode runs commands and changes files without asking. It counts for more than the user's own settings file.
_OPENCODE = {"share": "disabled", "autoupdate": False, "permission": {"*": "deny"}, "agent": {"panechorus": {
    "mode": "primary", "prompt": "Answer exactly as asked.", "permission": {"*": "deny"}}}}


def _cli_environment() -> dict[str, str]:
    # These would let a CLI act by itself.
    unsafe = {"COPILOT_ALLOW_ALL", "COPILOT_ASSISTED_APPROVAL", "OPENCODE_PERMISSION", "HERMES_YOLO_MODE", "HERMES_ACCEPT_HOOKS"}
    kept = {k: v for k, v in os.environ.items() if not k.startswith("PANECHORUS_") and k not in unsafe}
    if sys.platform == "darwin":  # some CLIs need Node, which they look for there
        known = kept.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin").split(":")
        kept["PATH"] = ":".join([*known, *(str(p) for p in (*_MAC_PROGRAMS, Path.home() / ".local" / "bin") if str(p) not in known)])
    return {**kept, "OPENCODE_CONFIG_CONTENT": json.dumps(_OPENCODE)}


async def _cli_status(agent: dict, path: str) -> tuple[str, str]:
    """Is somebody signed in? Asked the CLI's own way, which uses up nothing of the subscription."""
    program = CLI_PROGRAMS[agent["provider"]]
    unknown = "ready", f"Found {path}. Sign-in is checked on first use."
    question = {"claude": ["auth", "status", "--json"], "codex": ["login", "status"]}.get(program)
    if not question:
        return unknown
    said = await _run(path, *question)
    if program == "codex":
        if "Not logged in" in said and not os.environ.get("CODEX_API_KEY"):
            return "unconfigured", "Codex is installed, but not signed in yet. Choose Sign in, or run 'codex login' in a terminal."
        how = next((line.strip() for line in said.splitlines() if line.startswith("Logged in")), "")
        return ("ready", f"{how}.") if how else unknown
    try:
        status = extract_json(said)
    except InvalidAction:
        return unknown  # an older version that does not know this question
    if status.get("loggedIn") is False:
        return "unconfigured", "Claude Code is installed, but not signed in yet. Choose Sign in, or run 'claude auth login' in a terminal."
    if status.get("loggedIn") is not True:
        return unknown
    plan, method = status.get("subscriptionType"), str(status.get("authMethod") or "")
    if "key" in method.lower():
        return "ready", "Signed in with an API key, which is billed per use, not to a Claude subscription."
    return "ready", f"Signed in with a Claude {plan} subscription." if plan else "Signed in."


SIGN_IN = {"claude": ["auth", "login"], "codex": ["login"], "copilot": ["login"], "gemini": [], "opencode": ["auth", "login"], "hermes": ["model"]}


def paid_by(agent: dict, message: str) -> str:
    """In a few words, which subscription, key or computer an agent uses, as far as its service told."""
    provider = agent["provider"]
    if is_local(agent):
        return "on this computer"
    if provider == "openai_compatible":
        return urlsplit(agent.get("endpoint") or "").hostname or "own service"
    if provider not in CLI_PROGRAMS or "API key" in message:
        return "API key"
    if plan := re.search(r"Claude (\w+) subscription", message):
        return f"Claude {plan[1].capitalize()} plan"
    if "ChatGPT" in message:
        return "ChatGPT plan"
    return {"claude_cli": "Claude account", "codex_cli": "ChatGPT account", "gemini_cli": "Google account", "copilot_cli": "GitHub account",
            "opencode_cli": "OpenCode", "hermes_cli": "Hermes Agent"}[provider]


def model_name(agent: dict) -> str:
    """The model that answered last, short enough for a label. The CLIs decide themselves which one "default" is."""
    name = agent.get("lastModel") or agent["model"]
    if name in ("", "default"):
        name = {"opencode_cli": "OpenCode"}.get(agent["provider"]) or CLI_PROGRAMS.get(agent["provider"], "").capitalize()
    return re.sub(r"\[.*\]$|:latest$|-\d{8}$", "", name.rsplit("/", 1)[-1])[:22]


async def sign_in(agent: dict) -> None:
    """Open the official program's own sign-in, in a window of its own. PaneChorus never sees the password."""
    program = CLI_PROGRAMS.get(agent["provider"])
    if not program:
        raise ProviderError(f"{agent['name']} does not sign in this way.")
    command = [await find_cli(program), *SIGN_IN[program]]
    options: dict[str, Any] = {"env": _cli_environment(), "cwd": str(Path.home())}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    elif sys.platform == "darwin":
        # Terminal runs a file that ends like this. The file takes itself away first.
        with tempfile.NamedTemporaryFile("w", prefix="sign-in-", suffix=".command", delete=False) as script:
            script.write(f'#!/bin/bash\nrm -f "$0"\ncd ~\nexport PATH={shlex.quote(options["env"]["PATH"])}\nexec {shlex.join(command)}\n')
        os.chmod(script.name, 0o700)
        command = ["open", "-a", "Terminal", script.name]
    else:
        terminals = {"gnome-terminal": "--", "konsole": "-e", "xfce4-terminal": "-x", "kitty": "--", "xterm": "-e", "x-terminal-emulator": "-e"}
        terminal = next(([path, flag] for name, flag in terminals.items() if (path := shutil.which(name))), None)
        if terminal:
            command = [*terminal, *command]
        elif program == "gemini":
            raise ProviderError("No terminal app was found to show the sign-in. Run 'gemini' once in a terminal.")
        options.update(start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    process = subprocess.Popen(command, **options)
    threading.Thread(target=process.wait, daemon=True).start()  # or it stays behind as a zombie


async def models(agent: dict) -> list[str]:
    """What the service offers right now, so that a new model can be used on the day it appears."""
    if agent["provider"] == "opencode_cli":  # every service that is connected to it, and some free models
        listed = await _run(await find_cli("opencode"), "models")
        return ["default", *sorted({line.strip() for line in listed.splitlines() if re.fullmatch(r"[\w.-]+/[\w./:@-]+", line.strip())})]
    if agent["provider"] in CLI_PROGRAMS:
        return ["default"]  # whatever the CLI uses, which is the newest one of the plan unless the user chose another
    if agent["provider"] == "anthropic":
        import anthropic

        try:
            async with anthropic.AsyncAnthropic(api_key=get_key(agent), timeout=15, max_retries=0) as client:
                return [m.id async for m in client.models.list(limit=100)]
        except TypeError as exc:
            raise _no_claude_key(agent) from exc
        except anthropic.APIError as exc:
            raise ProviderError(f"Anthropic did not send its list of models: {str(exc)[:150]}") from exc
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15), headers=_headers(agent)) as session:
            async with session.get(f"{_endpoint(agent)}/models") as response:
                if response.status != 200:
                    raise ProviderError("The API key was rejected." if response.status in (401, 403) else f"The service answered HTTP {response.status}.")
                listed = (await response.json(content_type=None)).get("data") or []
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as exc:
        raise ProviderError("Could not connect. Is the service running?") from exc
    return sorted({str(m.get("id", "")).removeprefix("models/") for m in listed} - {""})


async def check(agent: dict) -> tuple[str, str]:
    """Really test an agent: does the service answer, and does it have this model?"""
    try:
        if agent["provider"] in CLI_PROGRAMS:
            return await _cli_status(agent, await find_cli(CLI_PROGRAMS[agent["provider"]]))
        if agent["provider"] == "anthropic":
            import anthropic

            async with anthropic.AsyncAnthropic(api_key=get_key(agent), timeout=15, max_retries=0) as client:
                try:
                    await client.models.retrieve(agent["model"])
                except TypeError as exc:
                    if "authentication" not in str(exc):
                        raise
                    raise _no_claude_key(agent) from exc
                except anthropic.AuthenticationError:
                    return "error", "The API key was rejected."
                except anthropic.NotFoundError:
                    return "error", f"'{agent['model']}' is not available for this key."
                except anthropic.APIConnectionError:
                    return "offline", "Could not connect to Anthropic."
            return "ready", f"Key accepted, {agent['model']} is available."
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout, headers=_headers(agent)) as session:
            async with session.get(f"{_endpoint(agent)}/models") as response:
                if response.status in (401, 403):
                    return "error", "The API key was rejected."
                if response.status != 200:
                    return "error", f"The service answered HTTP {response.status}."
                listed = (await response.json(content_type=None)).get("data") or []
        names = {str(m.get("id", "")).removeprefix("models/") for m in listed}
        wanted = agent["model"]
        if wanted in names or f"{wanted}:latest" in names:
            return "ready", f"Connected, {wanted} is available."
        offers = ", ".join(sorted(names)[:8]) + (" and more" if len(names) > 8 else "")
        return "error", f"Connected, but '{wanted}' is not available there. " + (f"It offers: {offers}." if names else "It has no model yet.")
    except ProviderError as exc:
        return "unconfigured", str(exc)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return "offline", "Could not connect. Is the service running?"
    except Exception as exc:  # SDK errors, reported instead of hidden
        return "error", str(exc)[:200]


async def download_local(endpoint: str, model: str):
    """Let Ollama on this computer get a model, and yield how much of it is there, in percent."""
    timeout = aiohttp.ClientTimeout(total=None, sock_connect=5, sock_read=120)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session, session.post(endpoint.removesuffix("/v1") + "/api/pull", json={"model": model}) as response:
            async for line in response.content:
                news = json.loads(line)
                if news.get("error"):
                    raise ProviderError(f"Ollama could not download {model}: {news['error']}")
                if news.get("total"):
                    yield round(100 * news.get("completed", 0) / news["total"])
                if news.get("status") == "success":
                    return
    except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
        raise ProviderError("Ollama does not answer. Install it, and open it once.") from exc
    raise ProviderError("The download stopped too early. Try again.")
