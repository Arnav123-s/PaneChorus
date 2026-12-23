"""New versions: look for one, fetch it when the user says so, and start again with it.

Only the packaged app looks, only at the releases of PaneChorus on GitHub, and it sends nothing about the user. A download counts
only if it has the fingerprint that GitHub states for it. Where PaneChorus was not installed with its installer, such as a copy that
somebody unpacked, it only says that there is a new version.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from . import DOWNLOADS, RELEASES, __version__

FIRST, EVERY = 20, 24 * 3600  # seconds after the start, and between two looks
BUSY = 3  # seconds until the next try, when macOS is busy with another disk image
FILES = {"windows": "PaneChorus-setup.exe", "mac": "PaneChorus.dmg", "linux": "panechorus.deb"}
LINUX_HOME = Path("/opt/panechorus")
BUNDLE = "io.github.arnav123-s.panechorus"

# Waits until PaneChorus has ended, then starts it again. On a Mac it first puts the new app in the place of the old one.
AGAIN = """
pid=$1; shift
for i in $(seq 300); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
"""
LINUX_AGAIN = AGAIN + 'exec "$@"'
MAC_AGAIN = AGAIN + """
app=$1; new=$2; forget=$3; shift 3
kill -0 "$pid" 2>/dev/null && { rm -rf "$new"; exit 1; }
rm -rf "$app.old"
if mv "$app" "$app.old"; then
  if mv "$new" "$app"; then rm -rf "$app.old"; [ "$forget" = yes ] && tccutil reset Accessibility BUNDLE; else mv "$app.old" "$app"; fi
fi
open -n "$app" --args "$@"
""".replace("BUNDLE", BUNDLE)


class UpdateError(RuntimeError):
    """Worded for the user."""


def numbers(version: str) -> tuple[int, ...]:
    """(1, 10, 0) of "v1.10.0", or nothing if it is anything else, such as a version for testers."""
    found = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version.strip())
    return tuple(map(int, found.groups())) if found else ()


def installed(program: Path | None = None, system: str = sys.platform) -> str:
    """How PaneChorus got here: "windows", "mac" or "linux" for our installers, else ""."""
    if program is None:
        if not getattr(sys, "frozen", False):
            return ""
        program = Path(sys.executable).resolve()
    if system == "win32":
        return "windows" if (program.parent / "unins000.exe").is_file() else ""
    if system == "darwin":
        app = program.parents[2]
        # Not from the disk image, and not from the hidden place where macOS runs an app that was never moved.
        fine = app.suffix == ".app" and "AppTranslocation" not in app.parts and os.access(app.parent, os.W_OK) and os.access(app, os.W_OK)
        return "mac" if fine else ""
    return "linux" if program.parent == LINUX_HOME and shutil.which("pkexec") and shutil.which("apt-get") else ""


class Updates:
    def __init__(self, home: Path, wanted: Callable[[], bool], busy: Callable[[], bool], changed: Callable[[], None] = lambda: None) -> None:
        self.folder, self._wanted, self._busy, self._changed = home / "update", wanted, busy, changed
        self.how = installed()
        self.quit: Callable[[], None] = lambda: None
        self.arguments: list[str] = []
        self.found: dict[str, Any] | None = None
        self.percent: int | None = None  # of the download, 100 while it is being installed
        self.looked, self.error = False, ""
        self._lock = asyncio.Lock()

    @property
    def packaged(self) -> bool:
        return bool(getattr(sys, "frozen", False))

    def state(self) -> dict[str, Any]:
        found = self.found or {}
        return {
            "possible": self.packaged, "version": found.get("version", ""), "news": found.get("news", ""), "page": found.get("page", ""),
            "itself": bool(self.how and found.get("file")), "percent": self.percent, "looked": self.looked, "error": self.error,
        }

    async def watch(self) -> None:
        if not self.packaged:
            return
        shutil.rmtree(self.folder, ignore_errors=True)  # what the last update left behind
        await asyncio.sleep(FIRST)
        while True:
            if self._wanted() and self.percent is None:
                try:
                    await self.look()
                except UpdateError:
                    pass  # no internet, for example. The user did not ask, so nobody is told.
            await asyncio.sleep(EVERY)

    def _session(self):
        import aiohttp

        # GitHub wants a name of the program. It gets no version and nothing about the user.
        return aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=60), trust_env=True, headers={"User-Agent": "PaneChorus"})

    async def look(self) -> None:
        import aiohttp

        try:
            async with self._session() as session, session.get(RELEASES, headers={"Accept": "application/vnd.github+json"}) as response:
                if response.status == 404:  # nothing was ever released
                    release = {}
                elif response.status != 200:
                    raise UpdateError(f"GitHub did not answer as expected (HTTP {response.status}). Try again later.")
                else:
                    release = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise UpdateError("PaneChorus could not look for a new version. Is there an internet connection?") from exc
        self.found, self.looked = self._read(release), True
        self._changed()

    def _read(self, release: Any) -> dict[str, Any] | None:
        version = numbers(str(release.get("tag_name", ""))) if isinstance(release, dict) else ()
        if not version or version <= numbers(__version__):
            return None
        name = FILES.get(self.how)
        file = next((a for a in release.get("assets") or [] if a.get("name") == name), None)
        digest, address = str((file or {}).get("digest") or ""), str((file or {}).get("browser_download_url") or "")
        good = address.startswith(DOWNLOADS) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
        return {
            "version": ".".join(map(str, version)), "news": str(release.get("body") or "").strip()[:4000],
            "page": DOWNLOADS.replace("/download/", "/latest"),
            "file": {"address": address, "digest": digest.removeprefix("sha256:"), "size": int(file.get("size") or 0)} if file and good else None,
        }

    async def install(self) -> None:
        """Everything up to the restart. It only comes back if something is wrong."""
        if self._lock.locked():
            raise UpdateError("The update is already on its way.")
        async with self._lock:
            file = (self.found or {}).get("file")
            if not self.how or not file:
                raise UpdateError("Please download the new version from the page of PaneChorus.")
            self._check_quiet()
            self.percent, self.error = 0, ""
            self._changed()
            try:
                packed = await self._get(file)
                self._check_quiet()  # somebody may have started a task meanwhile
                self.percent = 100
                self._changed()
                await {"windows": self._windows, "mac": self._mac, "linux": self._linux}[self.how](packed)
            except BaseException as exc:
                self.percent = None
                self.error = str(exc) if isinstance(exc, UpdateError) else "The update did not work. PaneChorus stays as it is."
                shutil.rmtree(self.folder, ignore_errors=True)
                self._changed()
                if isinstance(exc, (OSError, subprocess.SubprocessError)):
                    raise UpdateError(self.error) from exc
                raise
            self.quit()

    def _check_quiet(self) -> None:
        if self._busy():
            raise UpdateError("Your agents are still working. Update when they are done, or stop them first.")

    async def _get(self, file: dict[str, Any]) -> Path:
        import aiohttp

        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder.mkdir(parents=True, mode=0o700)
        packed, check, size = self.folder / FILES[self.how], hashlib.sha256(), 0
        try:
            async with self._session() as session, session.get(file["address"]) as response:
                if response.status != 200:
                    raise UpdateError(f"The download did not work (HTTP {response.status}). Try again later.")
                with packed.open("wb") as out:
                    async for chunk in response.content.iter_chunked(1 << 18):
                        out.write(chunk)
                        check.update(chunk)
                        size += len(chunk)
                        if (percent := min(99, 100 * size // max(file["size"], 1))) != self.percent:
                            self.percent = percent
                            self._changed()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise UpdateError("The download was cut off. Try again later.") from exc
        if check.hexdigest() != file["digest"]:
            raise UpdateError("The download is not what it should be, so it was deleted. Nothing of it was used.")
        return packed

    # -- for each system ---------------------------------------------------
    async def _windows(self, packed: Path) -> None:
        # The setup waits for our end, installs, and starts PaneChorus again, also if it could not install.
        program = Path(sys.executable)
        subprocess.Popen(
            [str(packed), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/WAITPID={os.getpid()}", f"/AGAIN={program}", f"/ARGS={' '.join(self.arguments)}",
             f"/LOG={self.folder.parent / 'update.log'}"],
            env=_clean(), creationflags=0x00000008 | 0x00000200, close_fds=True)  # detached, in a group of its own

    async def _mac(self, packed: Path) -> None:
        app = Path(sys.executable).resolve().parents[2]
        disk, new = self.folder / "disk", app.with_name(f".{app.name}.new")
        disk.mkdir()
        await _open_image(packed, disk)
        try:
            shutil.rmtree(new, ignore_errors=True)
            await _run("ditto", str(disk / "PaneChorus.app"), str(new))
        finally:
            await _run("hdiutil", "detach", "-force", str(disk), check=False)
        try:
            await _run("codesign", "--verify", "--deep", "--strict", str(new))
            info = plistlib.loads((new / "Contents/Info.plist").read_bytes())
            if (info["CFBundleIdentifier"], info["CFBundleShortVersionString"]) != (BUNDLE, self.found["version"]):  # type: ignore[index]
                raise UpdateError("The download is not what it should be, so it was deleted. Nothing of it was used.")
        except BaseException:
            shutil.rmtree(new, ignore_errors=True)
            raise
        # Without a paid signature, macOS takes a new version for another app: the old permission still looks switched on, but does nothing.
        signed = await _run("codesign", "-d", "-r-", str(new), check=False)
        _later(MAC_AGAIN, str(app), str(new), "yes" if "cdhash" in signed else "no", *self.arguments)

    async def _linux(self, packed: Path) -> None:
        # The system asks for the password in its own window. Replacing the files of a running program is fine here.
        try:
            await _run("pkexec", "apt-get", "install", "-y", str(packed), env=_clean())
        except UpdateError as exc:
            raise UpdateError("The new version was not installed. PaneChorus stays as it is.") from exc
        _later(LINUX_AGAIN, sys.executable, *self.arguments)


def _clean() -> dict[str, str]:
    """For the new version: the packaging tool must not take it for a part of this one."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith("_PYI")}, "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def _later(script: str, *arguments: str) -> None:
    subprocess.Popen(["/bin/sh", "-c", script, "sh", str(os.getpid()), *arguments], env=_clean(), start_new_session=True, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def _open_image(packed: Path, disk: Path) -> None:
    for last in (False, False, True):
        await _run("hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(disk), str(packed), check=last)
        if os.path.ismount(disk):
            return
        await asyncio.sleep(BUSY)


async def _run(*command: str, check: bool = True, env: dict[str, str] | None = None) -> str:
    program = await asyncio.create_subprocess_exec(*command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    said = (await program.communicate())[0].decode(errors="replace")
    if check and program.returncode:
        print(f"{command[0]} ended with {program.returncode}: {said[-600:]}", flush=True)
        raise UpdateError("The update did not work. PaneChorus stays as it is.")
    return said
