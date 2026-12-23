"""The picture behind the windows. What was there before is remembered, so it can be undone."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit


class WallpaperError(RuntimeError):
    """It cannot be changed here; the text says why."""


def _run(*command: str) -> str:
    from .desktop.linux import _clean_env

    done = subprocess.run(command, capture_output=True, text=True, timeout=15, env=_clean_env())
    if done.returncode:
        raise WallpaperError(f"The wallpaper could not be changed: {(done.stderr or done.stdout).strip()[:200] or command[0]}")
    return done.stdout.strip()


# Desktop, the setting and its keys. Most Linux desktops keep it in such a setting.
SETTINGS = (
    (("gnome", "unity", "budgie", "pantheon"), "org.gnome.desktop.background", ("picture-uri", "picture-uri-dark"), True),
    (("cinnamon",), "org.cinnamon.desktop.background", ("picture-uri",), True),
    (("mate",), "org.mate.background", ("picture-filename",), False),
)


def _desktop() -> str:
    return os.environ.get("XDG_CURRENT_DESKTOP", "").lower()


def _setting() -> tuple | None:
    return next((s for s in SETTINGS if any(name in _desktop() for name in s[0]) and shutil.which("gsettings")), None)


def _xfce() -> list[str]:
    if not shutil.which("xfconf-query"):
        return []
    try:
        return [p for p in _run("xfconf-query", "-c", "xfce4-desktop", "-l").splitlines() if p.endswith("/last-image")]
    except WallpaperError:
        return []


def current() -> str:
    """The picture that is there now, or an empty text if that is not known."""
    try:
        if sys.platform == "win32":
            import ctypes

            path = ctypes.create_unicode_buffer(1024)
            ctypes.windll.user32.SystemParametersInfoW(0x0073, 1024, path, 0)
            return path.value
        if sys.platform == "darwin":
            import AppKit

            picture = AppKit.NSWorkspace.sharedWorkspace().desktopImageURLForScreen_(AppKit.NSScreen.mainScreen())
            return str(picture.path()) if picture else ""
        if setting := _setting():
            value = _run("gsettings", "get", setting[1], setting[2][0]).strip("'")
            return unquote(urlsplit(value).path) if value.startswith("file:") else value
        if "xfce" in _desktop() and (places := _xfce()):
            return _run("xfconf-query", "-c", "xfce4-desktop", "-p", places[0])
        remembered = Path.home() / ".fehbg"
        if remembered.exists() and (match := re.search(r"'(/[^']+)'\s*$", remembered.read_text(encoding="utf-8").strip())):
            return match[1]
    except (OSError, WallpaperError, subprocess.SubprocessError):
        pass
    return ""


def change(picture: Path) -> None:
    if not picture.is_file():
        raise WallpaperError(f"The picture {picture.name} is not there any more.")
    try:
        if sys.platform == "win32":
            import ctypes

            if not ctypes.windll.user32.SystemParametersInfoW(0x0014, 0, str(picture), 3):  # keep it, and tell all windows
                raise WallpaperError("Windows did not change the wallpaper. Your organization may not allow it.")
        elif sys.platform == "darwin":
            import AppKit

            workspace, place = AppKit.NSWorkspace.sharedWorkspace(), AppKit.NSURL.fileURLWithPath_(str(picture))
            for screen in AppKit.NSScreen.screens():
                done, error = workspace.setDesktopImageURL_forScreen_options_error_(place, screen, {}, None)
                if not done:
                    raise WallpaperError(f"The wallpaper could not be changed: {error.localizedDescription() if error else 'the Mac did not allow it'}")
        elif setting := _setting():
            for key in setting[2]:
                try:
                    _run("gsettings", "set", setting[1], key, picture.as_uri() if setting[3] else str(picture))
                except WallpaperError:
                    if key == setting[2][0]:  # older ones have no dark one
                        raise
        elif "kde" in _desktop() and shutil.which("plasma-apply-wallpaperimage"):
            _run("plasma-apply-wallpaperimage", str(picture))
        elif "xfce" in _desktop() and (places := _xfce()):
            for place in places:
                _run("xfconf-query", "-c", "xfce4-desktop", "-p", place, "-s", str(picture))
        elif shutil.which("feh") and os.environ.get("DISPLAY"):
            _run("feh", "--bg-fill", str(picture))
        else:
            raise WallpaperError("This desktop has no known way to change the wallpaper.")
    except (OSError, subprocess.SubprocessError) as exc:
        raise WallpaperError(f"The wallpaper could not be changed: {exc}") from exc
