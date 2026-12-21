"""The one action format every model must answer with, and its validation.

Models never get to run code or touch the desktop directly. They return one of
these actions, it is validated here, classified in ``safety.py`` and only then
executed by the engine.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

ACTIONS = (
    "open_app",
    "open_url",
    "focus_window",
    "click",
    "write_text",
    "press_keys",
    "run_powershell",
    "wait",
    "finish",
    "fail",
)

ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "thought": {"type": "string", "description": "One short sentence: why this is the next step."},
        "action": {"type": "string", "enum": list(ACTIONS)},
        "target": {
            "type": "string",
            "description": "App name, window id, URL, keys or PowerShell command. Empty if unused.",
        },
        "element": {"type": "integer", "description": "Element number from the screen, or 0 if unused."},
        "text": {"type": "string", "description": "Text to write, folder to open, or the final summary. Empty if unused."},
    },
    "required": ["thought", "action", "target", "element", "text"],
    "additionalProperties": False,
}


def schema_for(actions: list[str]) -> dict[str, Any]:
    """The schema limited to what is possible right now, so a model cannot pick a dead end."""
    properties = {**ACTION_SCHEMA["properties"], "action": {"type": "string", "enum": actions}}
    return {**ACTION_SCHEMA, "properties": properties}


class InvalidAction(ValueError):
    """The model answered with something that is not a usable action."""


@dataclass
class Action:
    action: str
    thought: str = ""
    target: str = ""
    element: int = 0
    text: str = ""

    def signature(self) -> tuple[str, str, int, str]:
        return (self.action, self.target, self.element, self.text)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_json(raw: str) -> dict[str, Any]:
    """Return the first JSON object in ``raw`` (CLIs like to wrap it in prose or fences)."""
    decoder = json.JSONDecoder()
    start = raw.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(raw[start:])
        except json.JSONDecodeError:
            start = raw.find("{", start + 1)
            continue
        if isinstance(value, dict):
            return value
        start = raw.find("{", start + 1)
    raise InvalidAction("The model did not return a JSON object.")


def parse_action(data: dict[str, Any]) -> Action:
    name = str(data.get("action", "")).strip()
    if name not in ACTIONS:
        raise InvalidAction(f"Unknown action {name!r}. Use one of: {', '.join(ACTIONS)}.")
    try:
        element = int(data.get("element") or 0)
    except (TypeError, ValueError) as exc:
        raise InvalidAction("'element' must be a number from the screen list.") from exc

    action = Action(
        action=name,
        thought=str(data.get("thought") or "").strip()[:300],
        target=str(data.get("target") or "").strip(),
        element=element,
        text=str(data.get("text") or ""),
    )
    if name == "run_powershell" and not action.target and action.text.strip():
        action.target, action.text = action.text.strip(), ""  # common small-model slip
    if name in ("open_app", "open_url", "focus_window", "press_keys", "run_powershell") and not action.target:
        raise InvalidAction(f"'{name}' needs a 'target'.")
    if name in ("click", "write_text") and action.element <= 0:
        raise InvalidAction(f"'{name}' needs an 'element' number from the screen list.")
    if len(action.text) > 20_000 or len(action.target) > 4_000:
        raise InvalidAction("The action is too long.")
    return action
