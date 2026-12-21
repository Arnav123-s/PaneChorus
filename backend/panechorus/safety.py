"""Risk classification and approval rules.

This code decides how risky an action is. The model's own opinion is never
used to lower the risk, so text on screen cannot talk an agent past it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from .actions import Action

RISK_POLICY_KEYS = {
    "file_delete": "confirmFileDelete",
    "admin_shell": "confirmAdminShell",
    "external_message": "confirmExternalMessage",
    "system_config": "confirmSystemConfig",
}

BROWSERS = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe"}
TERMINALS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe"}
SETTINGS = {"systemsettings.exe", "control.exe", "mmc.exe", "regedit.exe"}
MAIL_AND_CHAT = {"outlook.exe", "olk.exe", "teams.exe", "ms-teams.exe", "slack.exe", "discord.exe", "whatsapp.exe"}

_DELETE = re.compile(
    r"\b(delete|remove|erase|discard|empty recycle bin|don.?t save|overwrite|replace|clear all)\b", re.I
)
_SEND = re.compile(
    r"\b(send|submit|post|publish|reply|share|upload|pay|buy|purchase|order|checkout|check out|sign in|log ?in|call)\b", re.I
)
_SYSTEM = re.compile(
    r"\b(install|uninstall|allow|enable|disable|turn o(?:n|ff)|restart|shut ?down|reset|run anyway|unblock|apply)\b", re.I
)

_RUN = re.compile(r"^(run|execute|start as)\b", re.I)
# Buttons that say nothing by themselves: what they do is in the dialog around them.
_CONFIRM = re.compile(r"^&?(yes|yes to all|ok|continue|next|finish|confirm|proceed|accept|agree|i agree|open)$", re.I)

# Read-only cmdlets that may run without asking. Everything else is reviewed.
_READ_ONLY = {
    "get-childitem", "get-date", "get-volume", "get-psdrive", "get-process", "get-service",
    "get-hotfix", "get-location", "get-computerinfo", "test-path", "measure-object",
    "sort-object", "select-object", "format-table", "format-list", "out-string",
}
_READ_ONLY_ENV = re.compile(r"\$env:(?:temp|userprofile)\b", re.I)


@dataclass(frozen=True)
class Risk:
    category: str
    reason: str


SAFE = Risk("none", "")


def is_read_only_powershell(command: str) -> bool:
    """True only for a plain pipeline of allow-listed cmdlets.

    Deliberately strict: any variable, sub-expression, script block, redirect,
    separator, network path or extra environment lookup means "ask first".
    """
    reduced = _READ_ONLY_ENV.sub("ENVPATH", command)
    if re.search(r"[;&(){}\[\]`$<>@\r\n]", reduced) or "\\\\" in reduced or "//" in reduced:
        return False
    if re.search(r"\b(env|cert|variable|function|alias|wsman)\s*:", reduced, re.I):
        return False
    segments = [part.strip() for part in reduced.split("|")]
    return all(part and part.split()[0].lower() in _READ_ONLY for part in segments)


def _by_words(text: str, verb: str) -> Risk:
    shown = text if len(text) <= 160 else text[:160] + "..."
    if _DELETE.search(text):
        return Risk("file_delete", f'{verb} "{shown}".')
    if _SEND.search(text):
        return Risk("external_message", f'{verb} "{shown}".')
    if _SYSTEM.search(text):
        return Risk("system_config", f'{verb} "{shown}".')
    return SAFE


def classify(
    action: Action,
    *,
    process: str = "",
    element_name: str = "",
    element_type: str = "",
    task_text: str = "",
    window_text: str = "",
) -> Risk:
    """Classify an action using what is actually on screen, not what the model says.

    ``window_text`` is the static text of the window, which explains buttons such as "Yes".
    """
    process = process.lower()
    name = element_name.strip()

    if action.action == "run_powershell":
        if is_read_only_powershell(action.target):
            return SAFE
        if re.search(r"\b(remove-item|rm|del|rmdir|rd|erase|clear-recyclebin|clear-content|format-volume)\b", action.target, re.I):
            return Risk("file_delete", "This command can delete files.")
        return Risk("admin_shell", "This PowerShell command is not on the read-only list.")

    if action.action == "open_url":
        host = (urlsplit(action.target).hostname or "").lower()
        bare = host.removeprefix("www.")
        if bare and re.search(rf"(?<![\w.-]){re.escape(bare)}(?![\w-])", task_text.lower()):
            return SAFE
        return Risk("external_message", "Opens a site you did not mention, which can send data out.")

    if action.action == "press_keys":
        keys = action.target.lower().replace(" ", "")
        parts = set(keys.split("+"))
        if process in TERMINALS:
            return Risk("admin_shell", "Types into a terminal window.")
        if "delete" in parts or "del" in parts:
            return Risk("file_delete", "Presses Delete.")
        if "win" in parts or "f4" in parts:
            return Risk("system_config", "Uses a Windows or close-window shortcut.")
        if "enter" in parts or "return" in parts:
            if process in BROWSERS | MAIL_AND_CHAT:
                return Risk("external_message", "Enter can submit a form or send a message here.")
            if process == "explorer.exe":
                return Risk("admin_shell", "Enter can open or run a file in Explorer.")
            return _by_words(window_text, "Confirms")
        if parts == {"alt", "y"}:
            return _by_words(window_text, "Confirms")
        return SAFE

    if action.action == "write_text":
        if process in TERMINALS:
            return Risk("admin_shell", "Types into a terminal window.")
        if process in SETTINGS:
            return Risk("system_config", "Edits a Windows setting.")
        return SAFE

    if action.action == "click":
        if process == "explorer.exe":
            if element_type == "ListItem":
                return Risk("admin_shell", f'Clicking "{name}" in Explorer can open or run it.')
            if _CONFIRM.search(name) or re.match(r"format\b", name, re.I):
                return Risk("admin_shell", f'Clicks "{name}" in a Windows dialog.')
        if _RUN.search(name):
            return Risk("admin_shell", f'Clicks "{name}".')
        by_name = _by_words(name, "Clicks")
        if by_name is not SAFE:
            return by_name
        if _CONFIRM.search(name):
            by_dialog = _by_words(window_text, f'Clicks "{name}" on')
            if by_dialog is not SAFE:
                return by_dialog
        if process in SETTINGS and element_type not in ("ListItem", "TabItem", "TreeItem", "Text"):
            return Risk("system_config", "Clicks a control in Windows settings.")
        return SAFE

    return SAFE


def needs_approval(risk: Risk, policy: dict, permissions: dict) -> bool:
    """A risky step waits if either the global rule or the agent's own rule asks for it."""
    if risk.category == "none":
        return False
    return bool(policy.get(RISK_POLICY_KEYS[risk.category], True) or permissions.get("requireConfirmRisky", True))
