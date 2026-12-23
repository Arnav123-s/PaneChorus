"""Lets AI apps such as Claude Desktop hand tasks to PaneChorus: ``PaneChorus.exe --mcp``.

The AI app starts this small program and talks to it over stdin and stdout with
the Model Context Protocol. It passes requests on to the running PaneChorus,
with a token that can only list agents and start, follow and stop tasks. It can
never approve a risky step: that stays with the user, in PaneChorus.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__
from .store import default_data_dir

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def _tool(name: str, description: str, read_only: bool, **fields: tuple[str, str]) -> dict:
    required = [key for key in fields if key != "mode"]
    return {
        "name": name, "description": description,
        "inputSchema": {
            "type": "object", "required": required, "additionalProperties": False,
            "properties": {k: {"type": kind, "description": text} for k, (kind, text) in fields.items()},
        },
        "annotations": {"readOnlyHint": read_only},
    }


TOOLS = [
    _tool("list_agents", "List the PaneChorus desktop agents on this PC, and which are ready and free.", True),
    _tool(
        "start_task",
        "Give one desktop agent a task on this PC. It works in its own window, next to the user. Risky steps wait until the "
        "user approves them in PaneChorus. Several agents can work at the same time. Returns a task id for check_task.", False,
        agent=("string", "Agent id from list_agents, or 'auto'."),
        task=("string", "The complete instruction, for example: Open Notepad and write a shopping list with milk and eggs."),
        mode=("string", "co_work (default): the agent does it. guide: it shows the user each step."),
    ),
    _tool("check_task", "Wait up to 20 seconds for a task, then return its status, real steps and results.", True,
          id=("string", "The task id.")),
    _tool("stop_task", "Stop a running task.", False, id=("string", "The task id.")),
]


def connection_file(folder: Path | None = None) -> Path:
    return (folder or default_data_dir()) / "connection.json"


def show_window(port: int) -> bool:
    """Whether PaneChorus already runs at this port and now shows its window."""
    try:
        return json.loads(connection_file().read_text(encoding="utf-8"))["port"] == port and bool(_call("POST", "/window", {}))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return False


def _call(method: str, path: str, body: dict | None = None) -> Any:
    try:
        link = json.loads(connection_file().read_text(encoding="utf-8"))
        request = urllib.request.Request(
            f"http://127.0.0.1:{int(link['port'])}/api/bridge{path}", method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {link['token']}", "Content-Type": "application/json"},
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # this PC only, never a proxy
        with opener.open(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            message = json.load(exc).get("error")
        except (ValueError, AttributeError):
            message = None
        raise RuntimeError(message or f"PaneChorus answered HTTP {exc.code}.") from exc
    except (OSError, ValueError, KeyError) as exc:
        raise RuntimeError("PaneChorus is not running on this PC. Ask the user to open it.") from exc


def _use(name: str, given: dict) -> Any:
    if name == "list_agents":
        return _call("GET", "/agents")
    if name == "start_task":
        return _call("POST", "/tasks", {"agentId": given.get("agent"), "task": given.get("task"), "mode": given.get("mode") or "co_work"})
    task = urllib.request.quote(str(given.get("id") or ""), safe="")
    if name == "check_task":
        return _call("GET", f"/tasks/{task}")
    if name == "stop_task":
        return _call("POST", f"/tasks/{task}/stop", {})
    raise LookupError(name)


def answer(message: Any) -> dict | None:
    """One JSON-RPC request in, one answer out. Notifications get no answer."""
    if not isinstance(message, dict) or "method" not in message or "id" not in message:
        return None
    reply: dict[str, Any] = {"jsonrpc": "2.0", "id": message["id"]}
    method, params = message["method"], message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        reply["result"] = {
            "protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "panechorus", "title": "PaneChorus", "version": __version__},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            text, failed = json.dumps(_use(params.get("name"), params.get("arguments") or {}), ensure_ascii=False), False
        except LookupError:
            reply["error"] = {"code": -32602, "message": f"Unknown tool: {params.get('name')}"}
            return reply
        except RuntimeError as exc:
            text, failed = str(exc), True
        reply["result"] = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        reply["error"] = {"code": -32601, "message": f"Unknown method: {method}"}
    return reply


def serve() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            reply = answer(json.loads(line))
        except json.JSONDecodeError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON."}}
        if reply:
            print(json.dumps(reply, ensure_ascii=False), flush=True)
