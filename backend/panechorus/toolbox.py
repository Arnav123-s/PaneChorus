"""What agents can do besides using windows: files, pictures, the wallpaper and looking things up.

These need no window, so they are quick, use few tokens and never touch the
user's mouse. Each one is checked here by code, and changes can be undone.
"""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from PIL import ImageOps

from . import drawing, reading, wallpaper
from .actions import Action
from .desktop import DesktopError
from .drawing import DrawingError
from .files import FileError, Files
from .providers import is_local
from .reading import ReadError
from .safety import SAFE, Risk

LOOKS = ("list_folder", "read_file", "look_up", "read_page")  # they change nothing
CHANGES = ("save_file", "make_folder", "move_file", "copy_file", "sort_folder", "delete_file", "draw", "set_wallpaper")
TOOLS = LOOKS + CHANGES
FACTS = ("look_up", "read_page", "read_file", "list_folder")  # what they answer is worth reading in full

ABOUT_FILES = re.compile(r"\b(?:files?|folders?|documents?|downloads|pictures folder|desktop|rename|tidy|organi[sz]e|save (?:it|this|that)|\w+\.(?:txt|md|csv|json|pdf|png|jpe?g|docx?|xlsx?))\b", re.I)
ABOUT_PICTURES = re.compile(r"\b(?:draw|paint|sketch|picture|drawing|wallpaper|background)\b", re.I)
ABOUT_WALLPAPER = re.compile(r"\b(?:wallpaper|background)\b", re.I)
ABOUT_FACTS = re.compile(r"\b(?:look up|wikipedia|find out|search|research|facts?|learn|read about|who|what|when|where|which|why|how|summar\w+|about|explain|information|info)\b", re.I)
MOVING = re.compile(r"\b(?:move|moving|rename|sort|tidy|organi[sz]e|put|clean|archive|into)\b", re.I)

ABOUT = {
    "list_folder": "target = a folder such as Downloads or Documents/Trip.",
    "read_file": "target = a text file such as Desktop/notes.txt.",
    "save_file": "target = a new .txt, .md, .csv or .json file such as Documents/plan.txt, text = everything that goes in it.",
    "make_folder": "target = the new folder.",
    "move_file": "target = a file or folder, text = where it goes, or its new name.",
    "copy_file": "the same as move_file, but the first one stays.",
    "sort_folder": "target = a folder, text = type or month. Tidies all its files into folders in one step.",
    "delete_file": "target = a file or folder. It goes to the recycle bin.",
    "draw": f"target = a name, text = the picture, one shape per line: shape x y size color. x and y say where its middle is, 0 to 100 from the top left; size is its width. "
            f"For example: sky 0 0 0 navy salmon, sun 70 40 12 gold, text 50 12 40 white Good night. Shapes: {', '.join(drawing.SHAPES)}.",
    "set_wallpaper": "target = a picture file, such as one that you drew.",
    "look_up": "target = a few words. Wikipedia answers.",
    "read_page": "target = an https address. You get its text without a window.",
}
FOLDERS = "Files are only in Desktop, Documents, Downloads, Pictures, Music and Videos. Nothing is replaced, so new files need new names."


def explained(names: list[str]) -> str:
    """The lines about these actions for the instructions of a model."""
    lines = [f"- {name}: {ABOUT[name]}" for name in names]
    return "\n".join([*lines, *([FOLDERS] if set(names) - {"look_up", "read_page"} else [])])


def offered(task: Any) -> list[str]:
    """The tools that this agent can use for this task. Small models only get those that the task is about."""
    may, text = task.agent["permissions"], task.text
    names = [n for n in TOOLS if (n in LOOKS or (may.get("virtualInput") and task.mode != "guide")) and (n not in ("list_folder", "read_file") or may.get("readScreen"))]
    if not is_local(task.agent):
        return names
    files, pictures, facts = bool(ABOUT_FILES.search(text)), bool(ABOUT_PICTURES.search(text)), bool(re.search(r"\b(?:look up|wikipedia|find out|research|read about|facts?)\b", text, re.I))
    wanted = {"set_wallpaper": bool(ABOUT_WALLPAPER.search(text)), "draw": pictures and not files, "look_up": facts, "read_page": "http" in text or "www." in text}
    return [n for n in names if wanted.get(n, files)]


class Toolbox:
    def __init__(self, engine: Any, files: Files | None = None) -> None:
        self.engine, self.files = engine, files or Files()

    # -- how risky a step is ----------------------------------------------
    def risk(self, task: Any, action: Action) -> Risk:
        """The same idea as in safety.py: this looks at what happens, never at what the model says about it."""
        kind, target, asked = action.action, action.target, task.whole
        if kind == "delete_file":
            return Risk("file_delete", f"Moves {target[:80]} to the recycle bin.")
        if kind in ("move_file", "sort_folder") and not MOVING.search(asked):
            return Risk("system_config", "Moves files, which you did not ask for.")
        if kind == "set_wallpaper" and not ABOUT_WALLPAPER.search(asked):
            return Risk("system_config", "Changes your wallpaper, which you did not ask for.")
        if kind == "read_file" and not is_local(task.agent):
            name = Path(target.replace("\\", "/")).stem.lower()
            if target not in task.made and not (len(name) > 2 and name in asked.lower()):
                return Risk("external_message", f"Reads {target[:80]}, which you did not mention. Its text goes to the service of {task.agent['name']}.")
        if kind == "look_up" and (len(target) > 80 or not ABOUT_FACTS.search(asked)):
            return Risk("external_message", "Asks Wikipedia something that you did not ask for.")
        if kind == "read_page" and target not in task.links:
            host = (urlsplit(target if "://" in target else f"https://{target}").hostname or "").removeprefix("www.")
            if not host or not re.search(rf"(?<![\w.-]){re.escape(host)}(?![\w-])", asked.lower()):
                return Risk("external_message", "Reads a site you did not mention, which can send data out.")
        return SAFE

    # -- doing it ----------------------------------------------------------
    async def run(self, task: Any, action: Action) -> str:
        kind, target, text, files, do = action.action, action.target, action.text, self.files, self.engine.in_background
        try:
            if kind == "list_folder":
                return await do(files.list, target)
            if kind == "read_file":
                return await do(files.read, target)
            if kind in ("look_up", "read_page"):
                answer, links = await (reading.look_up(target) if kind == "look_up" else reading.read_page(target))
                task.links |= set(links)
                return answer + ("\n\nLinks:\n" + "\n".join(f"{words}: {url}" for url, words in links.items()) if links and not is_local(task.agent) else "")
            if kind == "delete_file":
                return await do(files.delete, target)
            if kind == "draw":
                return await self._draw(task, target, text)
            if kind == "set_wallpaper":
                return await do(self._wallpaper, task, target)
            if kind == "save_file":
                result, undo = await do(files.save, target, text)
                task.made.add(result.removeprefix("Saved ").rstrip("."))
            elif kind == "make_folder":
                result, undo = await do(files.make_folder, target)
            elif kind == "sort_folder":
                result, undo = await do(files.sort, target, "month" if "month" in text.lower() or "date" in text.lower() else "type")
            else:
                if not text.strip():
                    raise FileError("Say in text where it goes.")
                result, undo = await do(files.move, target, text, kind == "copy_file")
        except (FileError, DrawingError, ReadError, wallpaper.WallpaperError) as exc:
            raise DesktopError(str(exc)) from exc
        except OSError as exc:
            raise DesktopError(f"That did not work: {exc.strerror or exc}") from exc
        task.undo += undo
        return result

    async def _draw(self, task: Any, name: str, text: str) -> str:
        """Shape after shape, on a small easel, with the agent's pointer where it paints."""
        do, engine, shapes = self.engine.in_background, self.engine, drawing.parse(text)
        path = await do(self.files.new_picture, name)
        watched = engine._by_hand(task)
        painting, look, before = drawing.draw(shapes), None, task.pointer
        try:
            while (painted := await do(next, painting, None)) is not None:
                shape, look = painted
                if not watched:
                    continue
                small = ImageOps.expand(await do(look, (512, 288)), 6, task.agent["cursorColor"])
                if not (place := engine.overlay.easel(task.id, small)):
                    watched = False
                    continue
                x, y = place[0] + 6 + shape.x / 100 * 512, place[1] + 6 + shape.y / 100 * 288
                task.pointer = ((round(x) - 1, round(y) - 1, round(x) + 1, round(y) + 1), False, 0)
                await asyncio.sleep(min(engine._show_doing(task, "type"), 0.5) + min(0.25, 4 / len(shapes)))
            picture = await do(look)

            def keep() -> list:
                missing = self.files.make_folder(str(path.parent))[1] if not path.parent.exists() else []
                with path.open("xb") as file:
                    picture.save(file, "PNG")
                return [*missing, self.files.made(path)]

            task.undo += await do(keep)
            if watched:
                await asyncio.sleep(1.2)
        finally:
            engine.overlay.easel(task.id, None)
            task.pointer = before
        task.picture, short = path, self.files.short(path)
        task.made.add(short)
        return f"Drew {short} with {len(shapes)} shapes."

    def _wallpaper(self, task: Any, name: str) -> str:
        path, before = self.files.picture(name), wallpaper.current()
        wallpaper.change(path)
        if before and Path(before).is_file() and Path(before) != path:
            def back() -> None:
                now = wallpaper.current()
                if now and Path(now) != path:
                    raise FileError("The wallpaper was changed since, so it stays.")
                wallpaper.change(Path(before))

            task.undo.append(("Bring the old wallpaper back", back))
        return f"{self.files.short(path)} is your wallpaper now."

    def undo(self, task: Any) -> str:
        """Take back what a finished task changed, the last thing first. What the user changed since then stays."""
        done, problems = 0, []
        while task.undo:
            what, back = task.undo.pop()
            try:
                back()
                done += 1
            except (FileError, wallpaper.WallpaperError, OSError) as exc:
                problems.append(f"{what}: {exc.strerror or exc}" if isinstance(exc, OSError) else str(exc))
        result = f"Took back {done} change{'s' if done != 1 else ''}."
        return result + (f" This stays: {' '.join(problems[:3])}" if problems else "")


def picture_name(words: str) -> str:
    """A file name from what a picture shows."""
    words = re.sub(r"\b(?:draw|paint|sketch|make|create|me|a|an|the|picture|drawing|image|of|my|for|please|wallpaper|background|with|and|as|desktop|nice|next|to|it|over|on|in)\b", " ", words, flags=re.I)
    return " ".join(re.sub(r"[^\w\s-]", " ", words).split()[:5])[:40].strip() or f"drawing {time.strftime('%H%M')}"
