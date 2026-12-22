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
    "scroll",
    "run_command",
    "message_agent",
    "list_folder",
    "read_file",
    "save_file",
    "make_folder",
    "move_file",
    "copy_file",
    "sort_folder",
    "delete_file",
    "draw",
    "set_wallpaper",
    "look_up",
    "read_page",
    "wait",
    "finish",
    "fail",
)

CAN_BE_LAST = ("click", "write_text", "press_keys", "open_app", "open_url", "save_file", "make_folder", "move_file", "copy_file", "sort_folder", "delete_file", "draw", "set_wallpaper")  # their result needs no answer

ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "thought": {"type": "string", "description": "One short sentence: why this is the next step. Also facts from the screen that you need later."},
        "action": {"type": "string", "enum": list(ACTIONS)},
        "target": {
            "type": "string",
            "description": "App name, window id, URL, keys, command or agent. Empty if unused.",
        },
        "element": {"type": "integer", "description": "Element number from the screen, or 0 if unused."},
        "text": {"type": "string", "description": "Text to write, folder to open, or the final summary. Empty if unused."},
        "last": {"type": "boolean", "description": "True only if the whole task is done once this step has worked."},
    },
    "required": ["thought", "action", "target", "element", "text", "last"],
    "additionalProperties": False,
}


def schema_for(actions: list[str]) -> dict[str, Any]:
    """The schema limited to what is possible right now, so a model cannot pick a dead end."""
    properties = {**ACTION_SCHEMA["properties"], "action": {"type": "string", "enum": actions}}
    return {**ACTION_SCHEMA, "properties": properties}


def exact_schema(actions: list[str], apps: list[str], windows: list[int], agents: list[str], fields: list[str], elements: list[str], command: str = "") -> dict[str, Any]:
    """One shape per action, listing every valid target.

    Local servers turn this into a grammar, so a small model cannot leave out a
    target or invent an element. Elements are chosen by label, because small
    models mix up "button 7" and "element 7". ``command`` is one that the user
    spelled out, so that it is not copied with mistakes. Hosted services do not
    accept schemas like this.
    """
    some = {"type": "string", "minLength": 1}
    shapes: dict[str, dict[str, Any]] = {
        "open_app": {"target": {"type": "string", "enum": apps}},
        "focus_window": {"target": {"type": "string", "enum": [f"w{n}" for n in windows]}},
        "message_agent": {"target": {"type": "string", "enum": agents}, "text": some},
        "click": {"element": {"type": "string", "enum": elements}},
        "write_text": {"element": {"type": "string", "enum": fields}, "text": some},
        "open_url": {"target": some}, "press_keys": {"target": some}, "scroll": {"target": {"type": "string", "enum": ["down", "up", "top", "bottom"]}, "text": {"type": "string"}}, "run_command": {"target": {"type": "string", "enum": [command]} if command else some},
        "finish": {"text": some}, "fail": {"text": some},
        **{name: {"target": some} for name in ("list_folder", "read_file", "make_folder", "delete_file", "set_wallpaper", "look_up", "read_page")},
        **{name: {"target": some, "text": some} for name in ("save_file", "move_file", "copy_file", "draw")},
        "sort_folder": {"target": some, "text": {"type": "string", "enum": ["type", "month"]}},
    }
    variants = []
    for name in actions:
        shape = shapes.get(name, {})
        if any(v.get("enum") == [] for v in shape.values()):
            continue
        properties = {
            "thought": {"type": "string"}, "action": {"type": "string", "enum": [name]},
            "target": {"type": "string", "enum": [""]}, "element": {"type": "integer", "enum": [0]},
            "text": {"type": "string"} if name == "open_app" else {"type": "string", "enum": [""]},
            "last": {"type": "boolean"} if name in CAN_BE_LAST else {"type": "boolean", "enum": [False]},
            **shape,
        }
        variants.append({"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False})
    if not variants and actions != ["wait"]:  # such as while a window is still empty
        return exact_schema(["wait"], [], [], [], [], [])
    return {"anyOf": variants}


FINISHED_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"parts": {"type": "array", "minItems": 1, "maxItems": 5, "items": {
        "type": "object",
        "properties": {"part": {"type": "string", "maxLength": 160}, "done": {"type": "boolean"}},
        "required": ["part", "done"],
        "additionalProperties": False,
    }}},
    "required": ["parts"],
    "additionalProperties": False,
}


class InvalidAction(ValueError):
    """The model answered with something that is not a usable action."""


@dataclass
class Action:
    action: str
    thought: str = ""
    target: str = ""
    element: int = 0
    text: str = ""
    last: bool = False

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
        thought=str(data.get("thought") or "").strip()[:600],
        target=str(data.get("target") or "").strip(),
        element=element,
        text=str(data.get("text") or ""),
        last=data.get("last") is True and name in CAN_BE_LAST,
    )
    if name == "run_command" and not action.target and action.text.strip():
        action.target, action.text = action.text.strip(), ""  # common small-model slip
    if name == "scroll":
        where = action.target.lower()
        if where not in ("down", "up", "top", "bottom"):  # the words can be in either place
            action.text, where = action.text.strip() or (action.target if where not in ("find", "to", "page") else ""), "down"
        action.target = where
    if name == "draw" and not action.target:
        action.target = "drawing"
    if name not in ("click", "write_text", "wait", "finish", "fail") and not action.target:
        raise InvalidAction(f"'{name}' needs a 'target'.")
    if name in ("click", "write_text") and action.element <= 0:
        raise InvalidAction(f"'{name}' needs an 'element' number from the screen list.")
    if len(action.text) > 20_000 or len(action.target) > 4_000:
        raise InvalidAction("The action is too long.")
    return action
