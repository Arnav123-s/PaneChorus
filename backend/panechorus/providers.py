"""Real model adapters. Each agent talks to its own provider; nothing is role-played."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from .actions import InvalidAction, extract_json
from .secrets_store import get_key

GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai"
REQUEST_TIMEOUT = 300
LOCAL_MAX_TOKENS = 2000
CLI_PROGRAMS = {"codex_cli": "codex", "claude_cli": "claude", "gemini_cli": "gemini", "copilot_cli": "copilot"}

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
        body.update(temperature=0, max_tokens=LOCAL_MAX_TOKENS)
    url = f"{_endpoint(agent)}/chat/completions"
    timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
    try:
        async with aiohttp.ClientSession(timeout=timeout, headers=_headers(agent)) as session:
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
        raise InvalidAction("The answer was too long and was cut off.")
    usage = payload.get("usage") or {}
    return Reply(extract_json(text), int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0))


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
    return Reply(extract_json(text), response.usage.input_tokens, response.usage.output_tokens)


def _no_claude_key(agent: dict) -> ProviderError:
    """The SDK reports missing credentials as a bare TypeError; say what to do instead."""
    return ProviderError(f"{agent['name']} has no API key. Add one in Agents, or set {agent.get('envVarName') or 'ANTHROPIC_API_KEY'}.")


def _with_schema(system: str, schema: dict) -> str:
    return f"{system}\n\nAnswer with one JSON object only, matching this JSON schema:\n{json.dumps(schema)}"


def cli_command(agent: dict) -> list[str]:
    """The official CLI, restricted so that it can only answer, not act by itself."""
    program = CLI_PROGRAMS[agent["provider"]]
    path = shutil.which(program)
    if not path:
        raise ProviderError(f"The '{program}' command is not installed, or not on PATH.")
    if program == "codex":
        command = [path, "exec", "--sandbox", "read-only", "--skip-git-repo-check"]
    elif program == "gemini":  # plan is its read-only mode; without the empty folder being trusted it refuses to start
        command = [path, "--approval-mode", "plan", "--skip-trust", "--output-format", "json",
                   "--extensions", "none", "--allowed-mcp-server-names", "none"]
    elif program == "copilot":
        command = [path, "--silent", "--no-color", "--no-ask-user", "--no-custom-instructions", "--disable-builtin-mcps",
                   "--deny-tool=shell", "--deny-tool=write", "--deny-tool=url"]
    else:
        command = [path, "-p", "--output-format", "json", "--tools", "", "--restricted", "--strict-mcp-config", "--no-session-persistence"]
    if agent["model"] not in ("", "default"):
        command += ["--model", agent["model"]]
    if program == "codex":
        command.append("-")
    return command


async def _cli(agent: dict, system: str, prompt: str, schema: dict) -> Reply:
    command = cli_command(agent)
    flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # CREATE_NO_WINDOW
    unsafe = {"COPILOT_ALLOW_ALL", "COPILOT_ASSISTED_APPROVAL"}  # would let the CLI act by itself
    env = {k: v for k, v in os.environ.items() if not k.startswith("PANECHORUS_") and k not in unsafe}
    with tempfile.TemporaryDirectory(prefix="panechorus-cli-") as cwd:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            env=env,
            **flags,
        )
        full_prompt = f"{_with_schema(system, schema)}\n\n{prompt}"
        try:
            out, err = await asyncio.wait_for(process.communicate(full_prompt.encode()), REQUEST_TIMEOUT)
        except asyncio.TimeoutError as exc:
            raise ProviderError(f"{agent['name']} did not answer within {REQUEST_TIMEOUT} seconds.") from exc
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    text = out.decode("utf-8", "replace")
    if process.returncode:
        detail = (err.decode("utf-8", "replace") or text).strip()[-300:]
        raise ProviderError(f"{agent['name']} exited with code {process.returncode}: {detail}")
    if agent["provider"] == "claude_cli":
        envelope = extract_json(text)
        usage = envelope.get("usage") or {}
        return Reply(
            extract_json(str(envelope.get("result", ""))),
            int(usage.get("input_tokens") or 0),
            int(usage.get("output_tokens") or 0),
        )
    if agent["provider"] == "gemini_cli":
        envelope = extract_json(text)
        models = ((envelope.get("stats") or {}).get("models") or {}).values()
        used = sum(int((m.get("tokens") or {}).get("total") or 0) for m in models)
        return Reply(extract_json(str(envelope.get("response") or "")), used)
    return Reply(extract_json(text))


async def check(agent: dict) -> tuple[str, str]:
    """Really test an agent: does the service answer, and does it have this model?"""
    try:
        if agent["provider"] in CLI_PROGRAMS:
            command = cli_command(agent)
            return "ready", f"Found {command[0]}. Sign-in is checked on first use."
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
        return "error", f"Connected, but '{wanted}' is not available there."
    except ProviderError as exc:
        return "unconfigured", str(exc)
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return "offline", "Could not connect. Is the service running?"
    except Exception as exc:  # SDK errors, reported instead of hidden
        return "error", str(exc)[:200]
