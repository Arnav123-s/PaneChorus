"""Settings, agents, chat and history, saved as one JSON file for the current user."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

DEFAULT_PERMISSIONS = {
    "readScreen": True,
    "virtualInput": True,
    "proactiveSuggest": True,
    "groupDiscuss": True,
    "delegateTasks": False,
    "requireConfirmRisky": True,
    "messageAgents": True,
}

PROVIDERS = ("gemini", "anthropic", "openai_compatible", "codex_cli", "claude_cli", "gemini_cli", "copilot_cli", "opencode_cli", "hermes_cli")


def _agent(**values: Any) -> dict[str, Any]:
    base = {
        "accountLabel": "",
        "endpoint": "",
        "envVarName": "",
        "supportsVision": False,
        "isDefault": False,
        "added": False,  # only a suggestion for the setup, until the user connects or changes it
        "notes": "",
        "pet": "cat",
        "cursor": "pet",  # how it appears on the screen, see cursors.py
        "desktop": "mine",  # or "own" or "team": where its windows are, see desktop/rooms.py
        "rank": "helper",
        "permissions": dict(DEFAULT_PERMISSIONS),
        "lastStatus": "unknown",
        "lastMessage": "",
        "lastCheckedAt": None,
    }
    base.update(values)
    return base


DEFAULT_STATE: dict[str, Any] = {
    "version": 1,
    "agents": [
        _agent(
            id="agent-ollama",
            pet="bunny",
            name="Local Ollama",
            shortTag="Ollama",
            cursorColor="#7256A8",
            accountLabel="This PC",
            provider="openai_compatible",
            model="qwen2.5:1.5b",
            endpoint="http://127.0.0.1:11434/v1",
            isDefault=True,
            notes="Private: runs on your own hardware. Install Ollama and pull the model first.",
            permissions={**DEFAULT_PERMISSIONS, "delegateTasks": True},
        ),
        _agent(
            id="agent-gemini",
            pet="penguin",
            name="Gemini",
            shortTag="Gemini",
            cursorColor="#3B6EA5",
            accountLabel="API key",
            provider="gemini",
            model="gemini-3.8-flash",
            envVarName="GEMINI_API_KEY",
            supportsVision=True,
            notes="Google Gemini with your own API key.",
            permissions={**DEFAULT_PERMISSIONS, "delegateTasks": True},
        ),
        _agent(
            id="agent-claude",
            pet="cat",
            name="Claude",
            shortTag="Claude",
            cursorColor="#B4532A",
            accountLabel="API key",
            provider="anthropic",
            model="claude-opus-5-6",
            envVarName="ANTHROPIC_API_KEY",
            supportsVision=True,
            notes="Anthropic Claude with your own API key.",
            permissions={**DEFAULT_PERMISSIONS, "delegateTasks": True},
        ),
        _agent(
            id="agent-codex",
            pet="robot",
            name="Codex CLI",
            shortTag="Codex",
            cursorColor="#2F7F73",
            accountLabel="ChatGPT sign-in",
            provider="codex_cli",
            model="default",
            notes="Uses the official Codex CLI you are signed in to.",
        ),
        _agent(
            id="agent-claude-code",
            pet="dog",
            name="Claude Code CLI",
            shortTag="ClaudeCode",
            cursorColor="#A8324E",
            accountLabel="Claude sign-in",
            provider="claude_cli",
            model="default",
            notes="Uses the official Claude Code CLI you are signed in to.",
        ),
        _agent(
            id="agent-gemini-cli",
            pet="frog",
            name="Gemini CLI",
            shortTag="GeminiCLI",
            cursorColor="#5A5048",
            accountLabel="Google sign-in",
            provider="gemini_cli",
            model="default",
            notes="Uses the official Gemini CLI you are signed in to.",
        ),
        _agent(
            id="agent-copilot",
            pet="robot",
            name="Copilot CLI",
            shortTag="Copilot",
            cursorColor="#7256A8",
            accountLabel="GitHub sign-in",
            provider="copilot_cli",
            model="default",
            notes="Uses the official GitHub Copilot CLI you are signed in to.",
        ),
    ],
    "policy": {
        "confirmFileDelete": True,
        "confirmAdminShell": True,
        "confirmExternalMessage": True,
        "confirmSystemConfig": True,
        "overrideSensitivity": "medium",
        "defaultMode": "co_work",
        "voiceAutoSend": False,
    },
    "settings": {
        "snapshotMode": "ui_tree",
        "contextWindow": "compact",
        "maxGroupAutoTurns": 2,
        "allowAgentCrossTalk": True,
        "maxStepsPerTask": 20,
        "maxTokensPerTask": 200_000,
        "allowOtherApps": False,
        "maxAgentsAtOnce": 4,
        "showPointers": True,
        "byHand": True,  # open apps and write in a way that the user can follow
        "showModels": True,  # next to the name on the pointer
        # Which steps an agent of each rank may allow for agents below it. Everything else goes to the user.
        "rankPowers": {"submanager": [], "manager": ["system_config"], "head": ["system_config"]},
        # Off: no microphone button, nothing listens and nobody talks, until the user switches it on again.
        "voice": True,
        "voiceHears": "app",  # voice.py on this computer, "browser", or the id of an agent whose service does it
        "voiceSpeaks": "computer",  # or the id of an agent whose service does it
        "voiceOnlyMe": False,
        "lookForUpdates": True,  # once a day, see updates.py
        "notify": "all",  # messages of the system, see news.py. Or "questions" or "off"
        "knowsItGoesOn": False,  # the user has heard that PaneChorus goes on when they close its window
        "askStyle": "pet",  # or "card", "pointer" or "hidden", see companion.py
    },
    "routing": {"visionAgentId": "", "terminalAgentId": "", "safetyReviewAgentId": ""},
    "chats": [{"id": "all", "name": "Everyone", "members": []}],  # no members means every agent
    "messages": [],
    "sessions": [],
    "schedule": [],  # tasks for later, see schedule.py
}


def default_data_dir() -> Path:
    override = os.environ.get("PANECHORUS_HOME")
    return Path(override) if override else Path.home() / ".panechorus"


class Store:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or default_data_dir()
        self.path = self.directory / "state.json"
        self.data = copy.deepcopy(DEFAULT_STATE)
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # Keep the unreadable file for the user instead of overwriting it.
            self.path.replace(self.path.with_suffix(".corrupt.json"))
            return
        for key in ("policy", "settings", "routing"):
            self.data[key].update({k: v for k, v in saved.get(key, {}).items() if k in self.data[key]})
        for key in ("agents", "chats", "messages", "sessions", "schedule"):
            if isinstance(saved.get(key), list):
                self.data[key] = saved[key]
        for agent in self.data["agents"]:
            agent["permissions"] = {**DEFAULT_PERMISSIONS, **agent["permissions"]}
            agent.setdefault("added", self._was_used(agent))
        if not any(c["id"] == "all" for c in self.data["chats"]):
            self.data["chats"] = copy.deepcopy(DEFAULT_STATE["chats"]) + self.data["chats"]
        if not self.data["agents"]:
            self.data["agents"] = copy.deepcopy(DEFAULT_STATE["agents"])

    def _was_used(self, agent: dict[str, Any]) -> bool:
        """For data from before "added" was noted: everything but a suggestion that nobody ever touched."""
        fresh = next((a for a in DEFAULT_STATE["agents"] if a["id"] == agent["id"]), None)
        if not fresh or agent.get("lastStatus") == "ready" or agent.get("paidBy"):
            return True
        told = ("isDefault", "lastStatus", "lastMessage", "lastCheckedAt")
        return any(agent.get(k, v) != v for k, v in fresh.items() if k not in told) or agent["name"] in {s.get("agentName") for s in self.data["sessions"]}

    def save(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.directory, prefix="state-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    # -- agents -----------------------------------------------------------
    @property
    def agents(self) -> list[dict[str, Any]]:
        return self.data["agents"]

    def agent(self, agent_id: str) -> dict[str, Any] | None:
        return next((a for a in self.agents if a["id"] == agent_id), None)

    def default_agent(self) -> dict[str, Any]:
        return next((a for a in self.agents if a.get("isDefault")), self.agents[0])

    def add_agent(self, agent: dict[str, Any]) -> None:
        """From now on it is one of the user's agents. The first one becomes the default."""
        agent["added"] = True
        if not self.default_agent().get("added", True):
            for other in self.agents:
                other["isDefault"] = other is agent

    def add_message(self, message: dict[str, Any]) -> None:
        self.data["messages"] = (self.data["messages"] + [message])[-500:]
        self.save()

    def add_session(self, session: dict[str, Any]) -> None:
        self.data["sessions"] = ([session] + self.data["sessions"])[:100]
        self.save()
