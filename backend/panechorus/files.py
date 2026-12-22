"""File work for agents without a command line.

Agents only reach the user's own everyday folders. Nothing is ever overwritten,
"delete" means the recycle bin, and every other change can be undone.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

PLACES = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")
WRITABLE = {".txt", ".md", ".csv", ".json"}
READABLE = WRITABLE | {".log", ".ini", ".xml", ".html", ".htm", ".yml", ".yaml", ".srt", ".ics", ".tex", ".rtf", ".py", ".js", ".ts", ".css"}
PICTURES = {".png", ".jpg", ".jpeg", ".bmp"}
KINDS = {
    "Pictures": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".heic", ".tif", ".tiff", ".raw"},
    "Documents": {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".tex", ".epub"},
    "Spreadsheets": {".xls", ".xlsx", ".ods", ".csv"},
    "Presentations": {".ppt", ".pptx", ".odp"},
    "Music": {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".aac"},
    "Videos": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".wmv"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".xz"},
    "Programs": {".exe", ".msi", ".deb", ".rpm", ".appimage", ".dmg", ".apk"},
}
LEAVE = {".lnk", ".url", ".desktop", ".ini", ".part", ".crdownload", ".tmp", ".download"}  # shortcuts, and downloads that still run
MOST = 100  # names in one list
Undo = tuple[str, Callable[[], None]]


class FileError(ValueError):
    """Something that cannot be done with a file, worded so that the model can try another way."""


def _known_folders() -> dict[str, Path]:
    """Where the everyday folders really are: they can be in OneDrive, or have a name in another language."""
    home, found = Path.home(), {}
    if sys.platform == "win32":
        import winreg

        names = {"Desktop": "Desktop", "Documents": "Personal", "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
                 "Pictures": "My Pictures", "Music": "My Music", "Videos": "My Video"}
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            for place, name in names.items():
                try:
                    found[place] = Path(os.path.expandvars(winreg.QueryValueEx(key, name)[0]))
                except OSError:
                    continue
    elif shutil.which("xdg-user-dir"):
        from .desktop.linux import _clean_env

        for place in PLACES:
            key = "DOWNLOAD" if place == "Downloads" else place.upper()
            path = subprocess.run(["xdg-user-dir", key], capture_output=True, text=True, timeout=5, env=_clean_env()).stdout.strip()
            if path and Path(path) != home:  # it answers with the home folder if there is none
                found[place] = Path(path)
    return {place: found.get(place, home / ("Movies" if place == "Videos" and sys.platform == "darwin" else place)) for place in PLACES}


class Files:
    def __init__(self, places: dict[str, Path] | None = None, recycle: Callable[[str], None] | None = None) -> None:
        self._places, self._recycle = places, recycle

    @property
    def places(self) -> dict[str, Path]:
        if self._places is None:
            self._places = _known_folders()
        return self._places

    def find(self, name: str) -> Path:
        """The real path of ``Desktop/Party/list.txt``. Everything outside of the everyday folders is refused, also through a link."""
        text = name.strip().strip("'\"").replace("\\", "/")
        text = re.sub(r"^(?:~|%userprofile%|\$home|\$env:userprofile)/", "", text, flags=re.I)
        first, _, rest = text.partition("/")
        place = next((p for p in PLACES if p.lower() == first.lower()), None)
        if place:
            path = self.places[place] / rest
        elif Path(name.strip().strip("'\"")).is_absolute():
            path = Path(name.strip().strip("'\""))
        else:
            raise FileError(f"Start with one of these folders: {', '.join(PLACES)}. For example: Desktop/{text.strip('/')[:60] or 'notes.txt'}.")
        real = path.resolve()
        root = next((r for r in (folder.resolve() for folder in self.places.values()) if real == r or real.is_relative_to(r)), None)
        if root is None:
            raise FileError(f"Only files in {', '.join(PLACES)} can be used.")
        for part in real.relative_to(root).parts:
            if part.startswith(".") or re.search(r'[<>:"|?*\x00-\x1f]', part) or part.endswith((" ", ".")):
                raise FileError(f"The name {part[:60]!r} cannot be used.")
        return real

    def short(self, path: Path) -> str:
        """The path as agents and the user see it, such as Desktop/Party/list.txt."""
        for place, folder in self.places.items():
            if path == folder.resolve() or path.is_relative_to(folder.resolve()):
                return "/".join([place, *path.relative_to(folder.resolve()).parts])
        return path.name

    def _root(self, path: Path) -> bool:
        return any(path == folder.resolve() for folder in self.places.values())

    def _there(self, name: str) -> Path:
        path = self.find(name)
        if not path.exists():
            near = [p.name for p in sorted(path.parent.iterdir())[:200] if path.stem.lower()[:4] in p.name.lower()][:5] if path.parent.is_dir() else []
            raise FileError(f"There is no {self.short(path)}.{f' Did you mean {near}?' if near else ''}")
        return path

    def _free(self, path: Path) -> Path:
        if path.exists() or path.is_symlink():
            raise FileError(f"{self.short(path)} already exists, and nothing is replaced. Use another name.")
        return path

    # -- looking ----------------------------------------------------------
    def list(self, name: str) -> str:
        folder = self._there(name)
        if not folder.is_dir():
            raise FileError(f"{self.short(folder)} is a file, not a folder.")
        items = sorted((p for p in folder.iterdir() if not p.name.startswith(".")), key=lambda p: (p.is_file(), p.name.lower()))
        lines = [f"{p.name}/" if p.is_dir() else f"{p.name} ({_size(p)}, {time.strftime('%Y-%m-%d', time.localtime(p.stat().st_mtime))})" for p in items[:MOST] if p.exists()]
        more = f"\n(and {len(items) - MOST} more)" if len(items) > MOST else ""
        return f"{self.short(folder)} contains {len(items)} items:\n" + "\n".join(lines) + more if items else f"{self.short(folder)} is empty."

    def read(self, name: str) -> str:
        path = self._there(name)
        if path.suffix.lower() not in READABLE:
            raise FileError(f"Only text files can be read, such as {', '.join(sorted(WRITABLE))}.")
        with path.open("rb") as file:
            data = file.read(24_001)
        text = data[:24_000].decode("utf-8-sig", "replace")
        return text + ("\n(the rest is not shown)" if len(data) > 24_000 else "") if text.strip() else "(the file is empty)"

    # -- changing ---------------------------------------------------------
    def make_folder(self, name: str) -> tuple[str, list[Undo]]:
        path = self.find(name)
        if path.is_dir():
            return f"The folder {self.short(path)} is there already.", []
        self._free(path)
        missing = [p for p in [path, *path.parents] if not p.exists()]
        path.mkdir(parents=True)
        return f"Made the folder {self.short(path)}.", [(f"Remove the empty folder {self.short(p)}", p.rmdir) for p in reversed(missing)]

    def save(self, name: str, text: str) -> tuple[str, list[Undo]]:
        path = self.find(name)
        if not path.suffix or path.suffix.lower() not in WRITABLE and re.fullmatch(r"\.\s?\w{6,}|\.\d+", path.suffix):
            path = path.with_name(path.name + ".txt")
        if path.suffix.lower() not in WRITABLE:
            raise FileError(f"Only these kinds can be saved: {', '.join(sorted(WRITABLE))}.")
        self._free(path)
        undo = self.make_folder(str(path.parent))[1] if not path.parent.exists() else []
        with path.open("x", encoding="utf-8", newline="") as file:
            file.write(text)
        return f"Saved {self.short(path)}.", [*undo, self._unmake(path)]

    def made(self, path: Path) -> Undo:
        """For files that somebody else wrote, such as a picture."""
        return self._unmake(path)

    def _unmake(self, path: Path) -> Undo:
        before = path.stat()

        def undo() -> None:
            now = path.stat()
            if (now.st_mtime_ns, now.st_size) != (before.st_mtime_ns, before.st_size):
                raise FileError(f"{self.short(path)} was changed since, so it stays.")
            self._to_bin(path)

        return f"Move {self.short(path)} to the recycle bin", undo

    def move(self, name: str, to: str, copy: bool = False) -> tuple[str, list[Undo]]:
        path, goal = self._there(name), self._goal(name, to)
        if self._root(path):
            raise FileError(f"The folder {self.short(path)} itself stays where it is.")
        if goal == path:
            return f"{self.short(path)} is there already.", []
        if path.is_file() and goal.suffix.lower() != path.suffix.lower():
            if goal.suffix and goal.suffix.lower() not in (*WRITABLE, *READABLE, *PICTURES):
                raise FileError("The ending of the name has to stay the same.")
            goal = goal.with_name(goal.name + path.suffix) if not goal.suffix else goal.with_suffix(path.suffix)
        if goal.is_relative_to(path):
            raise FileError("A folder cannot go into itself.")
        self._free(goal)
        undo = self.make_folder(str(goal.parent))[1] if not goal.parent.exists() else []
        if copy:
            shutil.copytree(path, goal, symlinks=True) if path.is_dir() else shutil.copy2(path, goal)
            return f"Copied {self.short(path)} to {self.short(goal)}.", [*undo, (f"Move the copy {self.short(goal)} to the recycle bin", lambda: self._to_bin(goal))]
        shutil.move(path, goal)
        return f"Moved {self.short(path)} to {self.short(goal)}.", [*undo, (f"Move {self.short(goal)} back to {self.short(path)}", lambda: self._back(goal, path))]

    def _goal(self, name: str, to: str) -> Path:
        """``to`` can be a folder, a path, or only a new name."""
        source = self.find(name)
        if "/" not in to.replace("\\", "/") and to.strip().lower() not in [p.lower() for p in PLACES]:
            return self.find(str(source.parent / to.strip().strip("'\"")))
        goal = self.find(to)
        into = goal.is_dir() or to.strip().endswith(("/", "\\")) or (source.is_file() and not goal.suffix)
        return goal / source.name if into else goal

    def _back(self, now: Path, before: Path) -> None:
        if not now.exists():
            raise FileError(f"{self.short(now)} is not there any more.")
        self._free(before)
        before.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(now, before)

    def sort(self, name: str, by: str = "type") -> tuple[str, list[Undo]]:
        """Tidy one folder: its files go into folders by kind or by month. One step, however many files there are."""
        folder = self._there(name)
        if not folder.is_dir():
            raise FileError(f"{self.short(folder)} is a file, not a folder.")
        counts: dict[str, int] = {}
        undo: list[Undo] = []
        for path in sorted(folder.iterdir()):
            if not path.is_file() or path.is_symlink() or path.name.startswith(".") or path.suffix.lower() in LEAVE:
                continue
            group = time.strftime("%Y-%m", time.localtime(path.stat().st_mtime)) if by == "month" else next((k for k, ends in KINDS.items() if path.suffix.lower() in ends), "Other")
            goal = folder / group / path.name
            if goal.exists() or (folder / group).is_file():
                continue  # it stays where it is, because nothing is replaced
            try:
                undo += self.make_folder(str(goal.parent))[1] if not goal.parent.exists() else []
                shutil.move(path, goal)
            except OSError:
                continue  # such as a file that is open
            undo.append((f"Move {self.short(goal)} back", lambda goal=goal, path=path: self._back(goal, path)))
            counts[group] = counts.get(group, 0) + 1
        if not counts:
            return f"Nothing to tidy in {self.short(folder)}.", undo
        return f"Tidied {self.short(folder)}: " + ", ".join(f"{n} to {group}" for group, n in sorted(counts.items())) + ".", undo

    def delete(self, name: str) -> str:
        path = self._there(name)
        if self._root(path):
            raise FileError(f"The folder {self.short(path)} itself stays where it is.")
        self._to_bin(path)
        return f"Moved {self.short(path)} to the recycle bin. You can get it back from there."

    def _to_bin(self, path: Path) -> None:
        recycle = self._recycle
        if recycle is None:
            from send2trash import send2trash as recycle  # type: ignore[assignment]
        try:
            recycle(str(path))
        except OSError as exc:
            raise FileError(f"{self.short(path)} could not go to the recycle bin: {exc}") from exc

    def picture(self, name: str) -> Path:
        bare = name.strip().strip("'\"")
        if not re.search(r"[/\\]", bare):  # the plain name of one that an agent drew
            name = next((f"Pictures/PaneChorus/{n}" for n in (bare, f"{bare}.png") if self.find(f"Pictures/PaneChorus/{n}").is_file()), name)
        path = self._there(name)
        if path.suffix.lower() not in PICTURES:
            raise FileError(f"That is not a picture. These work: {', '.join(sorted(PICTURES))}.")
        return path

    def new_picture(self, name: str) -> Path:
        """Where a drawing goes: its own name in Pictures/PaneChorus, unless a folder is given."""
        text = name.strip().strip("'\"").replace("\\", "/") or "drawing"
        path = self.find(text if "/" in text else f"Pictures/PaneChorus/{text}")
        path = path if path.suffix.lower() == ".png" else path.with_name(path.name + ".png")
        number, first = 2, path
        while path.exists():
            path, number = first.with_stem(f"{first.stem} {number}"), number + 1
        return path


def _size(path: Path) -> str:
    size = path.stat().st_size
    return next(f"{size / unit:.1f} {name}" for unit, name in ((1e9, "GB"), (1e6, "MB"), (1e3, "KB"), (1, "B")) if size >= unit or unit == 1)
