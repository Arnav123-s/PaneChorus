"""What Linux and the Mac have in common: commands in a shell."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path

from . import DesktopError


class Commands:
    def __init__(self) -> None:
        self._commands: dict[subprocess.Popen, str] = {}

    def run_command(self, command: str, owner: str) -> str:
        process = subprocess.Popen(["bash", "-c", command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   cwd=str(Path.home()), env=_clean_env(), start_new_session=True)
        self._commands[process] = owner
        try:
            out, _ = process.communicate(timeout=60)
        except subprocess.TimeoutExpired as exc:
            self._kill_tree(process)
            raise DesktopError("The command was stopped after 60 seconds.") from exc
        finally:
            self._commands.pop(process, None)
        text = out.decode("utf-8", "replace").strip()
        if process.returncode:
            raise DesktopError(f"The command failed (exit code {process.returncode}): {text[-1500:]}")
        return text[:4000] or "(the command finished with no output)"

    @staticmethod
    def _kill_tree(process: subprocess.Popen) -> None:
        try:
            os.killpg(process.pid, signal.SIGKILL)  # it is the leader of its own group
        except ProcessLookupError:
            pass

    def kill_commands(self, owner: str | None = None) -> None:
        for process, started_by in list(self._commands.items()):
            if owner is None or started_by == owner:
                self._kill_tree(process)


def _clean_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("PANECHORUS_")}


def _normal(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
