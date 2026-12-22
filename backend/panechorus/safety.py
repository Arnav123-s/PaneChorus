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

# Windows programs end in .exe, the others are Linux programs, and those of a Mac are in the last line of each.
BROWSERS = {
    "msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe",
    "firefox", "firefox-bin", "firefox-esr", "chrome", "chromium", "chromium-browser", "brave", "msedge", "opera", "vivaldi-bin", "epiphany",
    "safari", "google chrome", "google chrome for testing", "microsoft edge", "brave browser", "vivaldi", "arc",
}
TERMINALS = {"cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe"} | {
    "gnome-terminal-server", "gnome-terminal", "gnome-console", "kgx", "ptyxis", "konsole", "yakuake", "xterm", "uxterm", "urxvt", "rxvt", "xfce4-terminal",
    "mate-terminal", "lxterminal", "qterminal", "tilix", "terminator", "kitty", "alacritty", "foot", "wezterm-gui", "ghostty", "st",
    "terminal", "iterm2", "warp", "hyper", "script editor",
}
SETTINGS = {"systemsettings.exe", "control.exe", "mmc.exe", "regedit.exe"} | {
    "gnome-control-center", "gnome-tweaks", "systemsettings", "cinnamon-settings", "cinnamon-settings.py", "xfce4-settings-manager", "mate-control-center",
    "dconf-editor", "gnome-software", "plasma-discover", "synaptic", "update-manager",
    "system settings", "system preferences", "app store", "installer", "disk utility", "keychain access",
}
FILE_MANAGERS = {"explorer.exe", "nautilus", "dolphin", "nemo", "thunar", "caja", "pcmanfm", "pcmanfm-qt", "finder"}
MAIL_AND_CHAT = {"outlook.exe", "olk.exe", "teams.exe", "ms-teams.exe", "slack.exe", "discord.exe", "whatsapp.exe",
                 "chatgpt.exe", "codex.exe", "claude.exe", "gemini.exe", "copilot.exe", "m365copilot.exe", "cursor.exe", "opencode.exe", "hermes.exe"} | {
    "thunderbird", "thunderbird-bin", "evolution", "geary", "kmail", "slack", "discord", "telegram-desktop", "signal-desktop", "teams-for-linux", "element-desktop", "claude-desktop",
    "cursor", "opencode", "hermes",
    "mail", "messages", "facetime", "telegram", "signal", "whatsapp", "microsoft outlook", "microsoft teams", "msteams", "zoom.us", "chatgpt", "codex", "claude",
}

_DELETE = re.compile(
    r"\b(delete|remove|erase|discard|empty (?:recycle bin|trash)|move to trash|trash|don.?t save|overwrite|replace|clear all)\b", re.I
)
_SEND = re.compile(
    r"\b(send|submit|post|publish|reply|share|upload|pay|buy|purchase|order|checkout|check out|sign in|log ?in|call)\b", re.I
)
_SYSTEM = re.compile(
    r"\b(install|uninstall|allow|enable|disable|turn o(?:n|ff)|restart|shut ?down|reset|run anyway|unblock|apply)\b", re.I
)

_SEARCH = re.compile(r"\b(?:search|find|filter|look up)\b", re.I)


def is_search(name: str) -> bool:
    """A field that only looks for something."""
    return bool(_SEARCH.search(name) and not _SEND.search(name))


_LOOKS = re.compile(r"^\W*(?:search|find|go|submit|look up)\b(?! (?:back|home|to|up|down|for)\b)", re.I)


def is_search_button(name: str) -> bool:
    """The button right after such a field that does the same as Enter in it."""
    return bool(_LOOKS.search(name))


_RUN = re.compile(r"^(run|execute|start as)\b", re.I)
# Buttons that say nothing by themselves: what they do is in the dialog around them.
_CONFIRM = re.compile(r"^&?(yes|yes to all|ok|continue|next|finish|confirm|proceed|accept|agree|i agree|open)$", re.I)

# Read-only cmdlets that may run without asking. Everything else is reviewed.
_READ_ONLY = {
    "get-childitem", "get-date", "get-volume", "get-psdrive", "get-process", "get-service",
    "get-hotfix", "get-location", "get-computerinfo", "test-path", "measure-object",
    "sort-object", "select-object", "format-table", "format-list", "out-string",
}
# The same for Linux and the Mac: each command with the only kinds of arguments that cannot change, run or print anything else.
_FLAGS, _PATH = r"-[A-Za-z0-9]+", r"[\w.~/][\w./~ -]*"
_READ_ONLY_BASH = {
    "date": r"-u|-R|-I|\+[%\w:./-]+", "ls": rf"{_FLAGS}|{_PATH}", "df": rf"{_FLAGS}|{_PATH}", "du": rf"-[abcdhkmsx0-9]+|--max-depth=\d+|{_PATH}",
    "free": _FLAGS, "sw_vers": "", "vm_stat": "", "uptime": _FLAGS, "uname": _FLAGS, "lscpu": "", "lsblk": "", "nproc": "", "pwd": "", "whoami": "", "id": "", "hostname": "",
    "ps": r"-e|-A|-eo|(?:pid|ppid|user|comm|%cpu|%mem|rss|etime|stat|,)+|--sort=-?(?:%cpu|%mem|rss|pid)",  # not "e" or "args", which can print secrets
}
_FILTERS_BASH = {"head": r"-n|-?\d+|-n\d+", "tail": r"-n|-?\d+|-n\d+", "wc": r"-[lwcm]+", "sort": r"-[bdfghinMrRuV]*k?\d*(?:,\d+)?|\d+"}  # never a file
_READ_ONLY_ENV = re.compile(r"\$env:(?:temp|userprofile)\b", re.I)


@dataclass(frozen=True)
class Risk:
    category: str
    reason: str
    repeats: bool = False  # the user may allow it for the rest of the task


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


def is_read_only_bash(command: str) -> bool:
    """The same for Linux and the Mac, just as strict."""
    if not re.fullmatch(r"[\w .,:%+=|~/-]+", command):
        return False
    for place, part in enumerate(command.split("|")):
        name, *arguments = part.split() or [""]
        allowed = (_FILTERS_BASH if place else _READ_ONLY_BASH).get(name)
        if allowed is None or not all(re.fullmatch(allowed, a) for a in arguments):
            return False
    return True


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
    system: str = "windows",
) -> Risk:
    """Classify an action using what is actually on screen, not what the model says.

    ``window_text`` is the static text of the window, which explains buttons such as "Yes".
    """
    process = process.lower()
    name = element_name.strip()

    if action.action == "run_command":
        if (is_read_only_powershell if system == "windows" else is_read_only_bash)(action.target):
            return SAFE
        if re.search(r"\b(remove-item|rm|del|rmdir|rd|erase|clear-recyclebin|clear-content|format-volume|unlink|shred|truncate|mkfs\S*|dd)\b|\s-delete\b", action.target, re.I):
            return Risk("file_delete", "This command can delete files.")
        return Risk("admin_shell", "This command is not on the read-only list.")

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
        if system == "mac" and "ctrl" in parts:
            parts = parts - {"ctrl"} | {"cmd"}  # what it is pressed as there
        if "delete" in parts or "del" in parts or (process == "finder" and "backspace" in parts):
            return Risk("file_delete", "Presses Delete.")
        if process == "finder" and parts & {"cmd", "command"} and parts & {"o", "down"}:
            return Risk("admin_shell", "Can open or run a file here.")
        if parts & {"win", "super", "f4"} or (parts & {"cmd", "command"} and parts & {"q", "w", "tab", "space", "ctrl", "control", "alt", "option"}) or {"alt", "f2"} <= parts or ("alt" in parts and parts & {"ctrl", "control"}):
            return Risk("system_config", "Uses a system or close-window shortcut.")
        if "enter" in parts or "return" in parts:
            if process in BROWSERS and is_search(name):
                return SAFE  # ``name`` is the field that it just wrote into
            if process in BROWSERS | MAIL_AND_CHAT:
                return Risk("external_message", "Enter can submit a form or send a message here.")
            if process in FILE_MANAGERS:
                return Risk("admin_shell", "Enter can open or run a file here.")
            return _by_words(window_text, "Confirms")
        if parts == {"alt", "y"}:
            return _by_words(window_text, "Confirms")
        return SAFE

    if action.action == "write_text":
        if process in TERMINALS:
            return Risk("admin_shell", "Types into a terminal window.")
        if process in SETTINGS:
            return Risk("system_config", "Edits a system setting.", repeats=True)
        return SAFE

    if action.action == "click":
        if process in FILE_MANAGERS:
            if element_type == "ListItem":
                return Risk("admin_shell", f'Clicking "{name}" here can open or run it.')
            if _CONFIRM.search(name) or re.match(r"format\b", name, re.I):
                return Risk("admin_shell", f'Clicks "{name}" in a system dialog.')
        if _RUN.search(name):
            return Risk("admin_shell", f'Clicks "{name}".')
        by_name = _by_words(name, "Clicks")
        if element_type == "Hyperlink" and process in BROWSERS and by_name is not SAFE and _by_words(re.sub(r"\binstall\b", "", name, flags=re.I), "Clicks") is SAFE:
            by_name = SAFE  # a page about how to install something. Nothing runs from there without asking
        if by_name is not SAFE:
            return by_name
        if _CONFIRM.search(name):
            by_dialog = _by_words(window_text, f'Clicks "{name}" on')
            if by_dialog is not SAFE:
                return by_dialog
        if process in SETTINGS and element_type not in ("ListItem", "TabItem", "TreeItem", "Text"):
            return Risk("system_config", "Clicks a control in the system settings.", repeats=True)
        return SAFE

    return SAFE


# From the lowest to the highest. Only the user gives them out.
RANKS = ("helper", "submanager", "manager", "head")
# Money, accounts and the app's own files always go to the user, whatever an agent is trusted with.
_USER_ONLY = re.compile(r"\b(pay|payment|buy|purchase|order|check ?out|sign ?in|log ?in|password|passwd)\b|panechorus", re.I)


def may_answer(boss: dict, agent: dict, risk: Risk, content: str, powers: dict) -> bool:
    """Whether ``boss`` may say yes or no to this step of ``agent`` in place of the user."""
    rank = boss.get("rank", "helper")
    return (
        RANKS.index(rank) > RANKS.index(agent.get("rank", "helper"))
        and risk.category in powers.get(rank, ())
        and len(content) <= 3000  # nobody approves what they cannot read in full
        and not _USER_ONLY.search(f"{content} {risk.reason}")
    )


def needs_approval(risk: Risk, policy: dict, permissions: dict) -> bool:
    """A risky step waits if either the global rule or the agent's own rule asks for it."""
    if risk.category == "none":
        return False
    return bool(policy.get(RISK_POLICY_KEYS[risk.category], True) or permissions.get("requireConfirmRisky", True))
