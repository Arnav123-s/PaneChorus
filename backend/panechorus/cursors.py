"""How the pointer of an agent looks and moves: like a hand on a mouse, a keyboard or a touch screen.

Knows nothing about windows, so it works the same everywhere. The overlays only
put the pictures on the screen. Nothing here touches the real mouse.
"""

from __future__ import annotations

import functools
import math
import random
import time
from typing import Any, Callable

from PIL import Image, ImageColor, ImageDraw, ImageOps

from . import card, companion
from .card import font

_ART = companion.CURSORS
STYLES = tuple(_ART["styles"])
DOING = ("click", "type", *_ART["props"])  # what the pictures can show: always what the agent really does
FRAME = 0.14  # seconds between two pictures
LASTS = {"click": 0.7, "type": 1.7, "talk": 1.7, "open": 1.2, "cheer": 1.3}  # seconds, then it thinks about the next step
_QUICK = ("click", "type")
_POINT = (9, 13)  # the square that points, with room around it for the rings of a click


def takes(distance: float) -> float:
    """Seconds for a move: a hand needs only a little longer for a much longer way."""
    return 0.0 if distance < 3 else min(0.2 + 0.1 * math.log2(1 + distance / 50), 0.7)


def near_start(rect: tuple[int, int, int, int]) -> tuple[int, int]:
    """Where to point in this. In large areas such as a document near the top left, where text starts."""
    left, top, right, bottom = rect
    return min((left + right) // 2, left + 160), min((top + bottom) // 2, top + 70)


class Glide:
    """One move of the pointer: it starts and ends slowly, bends a little, and on a long way goes slightly too far and back."""

    def __init__(self, start: tuple[float, float], goal: tuple[float, float], now: float) -> None:
        self.start, self.goal, self.began = start, goal, now
        self.way = math.dist(start, goal)
        self.takes = takes(self.way)
        self._bend = random.choice((-1, 1)) * min(self.way * random.uniform(0.04, 0.12), 60)
        self._over = min(self.way * 0.03, 9) if self.way > 200 else 0

    def moves(self, now: float) -> bool:
        return now - self.began < self.takes

    def shift(self, x: float, y: float) -> None:
        self.start, self.goal = (self.start[0] + x, self.start[1] + y), (self.goal[0] + x, self.goal[1] + y)

    def at(self, now: float) -> tuple[float, float]:
        if not self.moves(now):
            return self.goal
        part = max(now - self.began, 0) / self.takes
        done = part**3 * (10 - 15 * part + 6 * part**2)
        along = done * self.way + (self._over * math.sin((part - 0.7) / 0.3 * math.pi) if part > 0.7 else 0)
        aside = self._bend * math.sin(done * math.pi)
        x, y = (self.goal[0] - self.start[0]) / self.way, (self.goal[1] - self.start[1]) / self.way
        return self.start[0] + x * along - y * aside, self.start[1] + y * along + x * aside


class Cursor:
    """One agent's pointer: where it is and which picture it shows now."""

    def __init__(self, label: str, color: str, style: str, pet: str, scale: float, goal: tuple[int, int], now: float) -> None:
        self.look = (label, color, style, pet)
        self.scale = scale
        self.glide = Glide(goal, goal, now)
        self.doing, self.since, self.word = "think", now, ""
        self.leaves: float | None = None
        self._asked = goal
        self._window: tuple[int, int, int, int] | None = None  # where the window was that it is in

    def go(self, goal: tuple[int, int], doing: str, word: str, now: float) -> None:
        if goal != self._asked:  # else it stays with its window, which may have moved since
            self.glide, self._asked, self._window = Glide(self.glide.at(now), goal, now), goal, None
        # A click or some typing starts when the pointer is there.
        if doing != self.doing or doing in LASTS:
            self.doing, self.since = doing, max(now, self.glide.began + self.glide.takes)
        self.word, self.leaves = word, None

    def stay_with(self, window: tuple[int, int, int, int] | None, can_be_seen: Callable[[tuple[float, float]], bool], now: float) -> bool:
        """Go along when somebody moves its window, which is there now, or nowhere while it is minimized. Returns whether the pointer can be seen."""
        before, self._window = self._window, window or self._window
        if window and before and window[:2] != before[:2]:
            self.glide.shift(window[0] - before[0], window[1] - before[1])
        x, y = self.glide.goal
        if can_be_seen((x, y)):
            return True
        if not window or window[0] <= x < window[2] and window[1] <= y < window[3]:
            return False  # behind another window
        # The window was moved or made smaller before the pointer was there.
        goal = near_start(window)
        self.glide = Glide(goal, goal, now)
        return can_be_seen(goal)

    def leave(self, now: float) -> None:
        """The task is done: a moment of joy, then it goes."""
        self.doing, self.since, self.leaves = "cheer", now, now + LASTS["cheer"]

    def gone(self, now: float) -> bool:
        return self.leaves is not None and now >= self.leaves

    def place(self, now: float) -> tuple[int, int]:
        """Where the picture belongs, so that the point of the cursor is on its goal."""
        x, y = self.glide.at(now)
        return round(x) - _POINT[0] * square(self.scale), round(y) - _POINT[1] * square(self.scale)

    def moves(self, now: float) -> bool:
        return self.glide.moves(now)

    def frame(self, now: float) -> tuple[str, int, bool, str]:
        """What to draw: what it does, the number of the picture, whether it goes to the right, and a word that it carries.

        It only changes a few times a second, and hardly at all while nothing happens.
        """
        right = self.glide.goal[0] > self.glide.start[0]
        if self.moves(now):
            return "move", int(now / FRAME) % 2, right, self.word if self.doing == "type" else ""
        if self.doing in LASTS and now - self.since >= LASTS[self.doing] and self.leaves is None:
            self.doing = "think"
        if self.doing in LASTS:
            frame = int(max(now - self.since, 0) / FRAME)
            return self.doing, frame if self.doing in _QUICK else frame // 3, False, self.word if self.doing == "type" else ""
        return self.doing, int(now / FRAME / 3) % 24, False, ""

    def picture(self, now: float) -> Image.Image:
        return draw(*self.look, self.scale, *self.frame(now))


def square(scale: float) -> int:
    """Pixels for one square of the drawings."""
    return max(round(2 * scale), 1)


def first_word(text: str) -> str:
    """What it carries to where it writes: the first word, if it is short and easy to show."""
    word = (text.split() or [""])[0]
    return word[:9] + ("…" if len(word) > 9 else "") if all(" " < c <= "~" or "\xa1" < c <= "\u017f" for c in word) else "…"


@functools.lru_cache(maxsize=400)
def draw(label: str, color: str, style: str, pet: str, scale: float, doing: str, frame: int, right: bool = False, word: str = "") -> Image.Image:
    """One picture. All pictures of one cursor have the same size and its point at the same place."""
    size, (left, top) = square(scale), _POINT
    rgb = ImageColor.getrgb(color)[:3]
    paint = {**_ART["colors"], "r": rgb, "R": tuple(round(part * 0.72) for part in rgb)}
    figure = Image.new("RGBA", (left + 36, top + 31))
    pen = ImageDraw.Draw(figure)

    def pixels(x: int, y: int, rows: list[str], colors: dict) -> None:
        for below, row in enumerate(rows, y):
            for beside, letter in enumerate(row, x):
                if letter != ".":
                    pen.point((beside, below), colors[letter])

    pressed, beat = doing == "click" and frame < 2, frame % 2
    if style == "pet":
        pose = {"move": "walk", "click": "happy", "cheer": "happy", "open": "happy", "ask": "wave", "talk": "wave", "run": "think"}.get(doing, doing)
        # While it thinks, it looks around.
        animal = companion._pet(pet, color, frame, pose, frame // 7 % 2 if doing == "think" else 0, 1 if doing in ("type", "run") else 0, edge=False)
        if doing == "move" and right:
            animal = ImageOps.mirror(animal)
        # It jumps to what it clicks. Else it stands below its point, like every pointer, so that it does not cover the place.
        figure.alpha_composite(animal, (left - 3 if pressed else left - 1, top - 3 if pressed else top + 1 - (doing == "cheer") * beat * 2))
        if doing == "move":  # dust
            for step in range(2):
                pixels(left + (0 if right else 23) + (-1 if right else 1) * (step * 3 + beat), top + 27 - step - beat, ["GG", "GG"], paint)
        pixels(left, top, ["oo", "oo"] if pressed else ["rr", "rr"], paint)
        corner = left + 21
    else:
        shape, colors, held = _ART["styles"].get(style) or _ART["styles"]["arrow"], paint, 0
        if style == "paw":
            fur = companion._SHAPES["pets"].get(pet) or companion._SHAPES["pets"]["cat"]
            colors = {**paint, **{letter: fur["colors"][letter] for letter in "obhsp"}}
        x, y = left - shape["x"], top - shape["y"]
        if doing == "type":
            x, y = x + 3 + 2 * (frame % 3), y + 1 + beat
        elif pressed:
            x, y = x + 1, y + 1
        elif doing == "move" and style != "arrow":
            held = 2  # a finger or a paw leaves the screen between two taps
        elif doing == "cheer":
            x += beat * 2 - 1
        pixels(x + held // 2, y + held, shape["rows"], colors)
        if doing == "type":
            keys = _ART["keyboard"]
            pixels(left - 1, top + 12, keys["rows"], paint)
            pixels(left + 1 + frame * 7 % 18 // 2 * 2, top + 13 + beat * 2, ["r"], paint)
        corner = left + 17
    if doing in _ART["props"]:
        pictures = _ART["props"][doing]
        # The thought grows and stays; everything else goes to and fro.
        prop = pictures[(min(frame % 12, 2 + frame % 2) if doing == "think" else frame) % len(pictures)]
        pixels(corner + prop["x"], 1 + prop["y"], prop["rows"], paint)
    figure = companion.edged(figure)
    if doing == "click" and frame < 5:
        _ring(figure, 2 + 2 * frame, rgb)
    figure = figure.resize((figure.width * size, figure.height * size), Image.Resampling.NEAREST)

    letters = font(round(12 * scale))
    wide, high = round(letters.getlength(label) + 14 * scale), round(19 * scale)
    # The name is under a pet, and beside the smaller pointers.
    x = max((left + 12) * size - wide // 2, 0) if style == "pet" else (left + 13) * size
    y = (top + 29) * size if style == "pet" else (top + 20) * size
    image = Image.new("RGBA", (max(figure.width, x + wide + 2), y + high + 2))
    image.alpha_composite(figure.crop((0, 0, figure.width, min(figure.height, image.height))))
    ink = ImageDraw.Draw(image)
    ink.rounded_rectangle((x, y, x + wide, y + high), round(6 * scale), fill=color, outline="white", width=max(1, round(scale)))
    ink.text((x + wide // 2, y + high // 2), label, fill="white", font=letters, anchor="mm")
    if word:
        # It brings the word on a slip of paper, and types it letter by letter.
        shown = word[: frame // 2 + 1] if doing == "type" else word
        paper = round(letters.getlength(word) + 10 * scale)
        x = max(min((left + 12) * size - paper // 2, image.width - paper - 1), 0) if style == "pet" else (left + 13) * size
        y = (top - 4 - beat) * size if style == "pet" else (top - 8) * size
        ink.rectangle((x, y, x + paper, y + round(17 * scale)), fill="#fff6e4", outline="#33211a", width=max(1, round(scale)))
        ink.text((x + round(5 * scale), y + round(8.5 * scale)), shown, fill="#33211a", font=letters, anchor="lm")
    return image


def _ring(figure: Image.Image, radius: int, color: tuple[int, int, int]) -> None:
    """The ripple of a click, only where nothing else is."""
    for step in range(8 * radius):
        angle = step / (8 * radius) * math.tau
        x, y = round(_POINT[0] + radius * math.cos(angle)), round(_POINT[1] + radius * math.sin(angle))
        if 0 <= x < figure.width and 0 <= y < figure.height and figure.getpixel((x, y))[3] == 0:
            figure.putpixel((x, y), (*color, 255))


class Pointers:
    """The part of an overlay that the engine talks to about pointers. All overlays use it."""

    asks = True  # it shows questions on the screen
    fine = 1  # pixels for one unit of ``area``, for screens that have more of them

    def __init__(self) -> None:
        self._goals: dict[str, tuple[tuple[int, int], float]] = {}
        self._easels: dict[str, int] = {}
        self._menus: dict[str, int] = {}  # who has a menu open, and where: agents can do so side by side
        self.area: tuple[int, int, int, int, float] | None = None  # left, top, right and bottom without the taskbar, and the scale

    def show(self, agent_id: str, label: str, color: str, rect: tuple[int, int, int, int], outline: bool = False, window: int = 0,
             style: str = "pet", pet: str = "cat", doing: str = "think", word: str = "") -> float:
        """Returns in how many seconds the pointer is there.

        ``window``: only draw while that window can be seen there, so agents behind the user's windows stay out of the way.
        """
        left, top, right, bottom = rect
        goal = near_start(rect)
        now = time.monotonic()
        before, there = self._goals.get(agent_id, (goal, now))
        if goal != before:
            there = now + takes(math.dist(before, goal))
        self._goals[agent_id] = goal, there
        self._queue.put(("show", agent_id, (label, color, style, pet), goal, doing, word, rect if outline and right > left and bottom > top else None, window))
        return max(there - now, 0.0)

    def menu(self, agent_id: str, by: str, color: str, apps: list[str], typed: str, pressed: bool = False) -> tuple[tuple, tuple] | None:
        """Draw the menu from which an agent opens an app. Returns where its search field and its first app are."""
        if not self.area:
            return None
        left, _, right, bottom, scale = self.area
        place = self._menus.setdefault(agent_id, next(n for n in range(99) if n not in self._menus.values()))
        fine = self.fine
        image, *spots = card.menu(by, color, apps, typed, pressed, scale * fine)
        wide = image.width // fine + round(12 * scale)
        x, y = left + round(12 * scale) + place % max((right - left) // wide, 1) * wide, bottom - image.height // fine - round(12 * scale)
        self._queue.put(("menu", agent_id, image, x, y, *([fine] if fine > 1 else [])))
        field, first = ((x + spot[0] // fine, y + spot[1] // fine, x + spot[2] // fine, y + spot[3] // fine) for spot in spots)
        return field, first

    def close_menu(self, agent_id: str) -> None:
        if self._menus.pop(agent_id, None) is not None:
            self._queue.put(("menu", agent_id, None, 0, 0))

    def easel(self, agent_id: str, picture: Any) -> tuple[int, int] | None:
        """Show a picture while an agent draws it, or take it away. Returns where its top left corner is."""
        key = f"easel {agent_id}"
        if picture is None or not self.area:
            if self._easels.pop(agent_id, None) is not None:
                self._queue.put(("menu", key, None, 0, 0))
            return None
        left, top, right, bottom, scale = self.area
        place = self._easels.setdefault(agent_id, next(n for n in range(99) if n not in self._easels.values()))
        gap = round(12 * scale)
        x = max(right - (picture.width + gap) * (1 + place % max((right - left) // (picture.width + gap), 1)), left)
        y = max(bottom - picture.height - gap, top)
        self._queue.put(("menu", key, picture, x, y))
        return x, y

    def hide(self, agent_id: str, cheer: bool = False) -> None:
        """``cheer``: its task is done, so it is happy for a moment before it goes."""
        self._goals.pop(agent_id, None)
        self._queue.put(("hide", agent_id, cheer))
