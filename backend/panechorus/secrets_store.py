"""API keys: an environment variable, or Windows Credential Manager through ``keyring``.

Keys are never written to state.json, never logged and never sent to the UI.
"""

from __future__ import annotations

import os

SERVICE = "PaneChorus"


def get_key(agent: dict) -> str | None:
    env_name = (agent.get("envVarName") or "").strip()
    if env_name and os.environ.get(env_name, "").strip():
        return os.environ[env_name].strip()
    try:
        import keyring

        return keyring.get_password(SERVICE, agent["id"]) or None
    except Exception:  # no usable credential store on this machine
        return None


def set_key(agent_id: str, value: str) -> None:
    import keyring

    if value:
        keyring.set_password(SERVICE, agent_id, value)
        return
    try:
        keyring.delete_password(SERVICE, agent_id)
    except keyring.errors.PasswordDeleteError:
        pass
