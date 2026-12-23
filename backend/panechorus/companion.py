"""A small pet or pointer that brings a question of an agent to the user's mouse.

It trails behind the mouse, but holds still when the mouse comes closer, so it
can be reached. It lets every click through: resting the mouse on it for a
moment opens the card next to it, and going away closes the card again.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Callable

from PIL import Image, ImageColor, ImageDraw, ImageFilter

from .card import font

STYLES = ("card", "pet", "pointer", "hidden")
REST = 0.4  # seconds with a still mouse on the companion until the card opens
AWAY = 1.5  # seconds away from the card until it closes again
FRAME = 0.3  # seconds between two pictures
_FINE = 4  # the pointer is drawn larger first, for smooth edges
_SHAPES = json.loads(Path(__file__).with_name("pets.json").read_text(encoding="utf-8"))
PETS = tuple(_SHAPES["pets"])
CURSORS = _SHAPES["cursors"]


class Follower:
    """Where the companion is and whether its card is open. Knows nothing about windows, so it works the same everywhere."""

    def __init__(self, size: tuple[int, int], area: tuple[int, int, int, int], mouse: tuple[int, int], scale: float = 1.0,
                 room: Callable[[int, int], tuple[int, int, int, int]] | None = None) -> None:
        self.size, self.area, self.scale = size, area, scale  # area: left, top, right, bottom of all screens
        self.room = room or (lambda _x, _y: area)  # the part of the screen at a point that no taskbar covers
        self.x, self.y = self._goal(mouse)
        self.following, self.card = False, None
        self._time, self._since, self._still = None, None, mouse

    def _goal(self, mouse: tuple[int, int]) -> tuple[float, float]:
        """A little below and beside the mouse, and on its other side at the edge of the screen."""
        place, gap = [], round(34 * self.scale)
        for at, size, first, last in zip(mouse, self.size, self.area[:2], self.area[2:]):
            after = at + gap
            place.append(float(after if after + size <= last else max(at - gap - size, first)))
        return place[0], place[1]

    @property
    def box(self) -> tuple[int, int, int, int]:
        x, y = round(self.x), round(self.y)
        return x, y, x + self.size[0], y + self.size[1]

    def pose(self, mouse: tuple[int, int]) -> tuple[str, int, int]:
        """What it does right now, and to which corner it looks: right (1) or left, down (1) or up."""
        x, y = (self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2
        doing = "happy" if self.card or self._since is not None else "walk" if self.following else "wave"
        return doing, int(mouse[0] > x), int(mouse[1] > y)

    def step(self, mouse: tuple[int, int], now: float) -> bool:
        """Move on to the time ``now``. True while the card should be open."""
        passed, self._time = min(now - (self._time if self._time is not None else now), 0.1), now
        if self.card:
            if min(_distance(mouse, self.card), _distance(mouse, self.box)) < 130 * self.scale:
                self._since = None
            elif self._since is None:
                self._since = now
            elif now - self._since >= AWAY:
                self.card = self._since = None
            return bool(self.card)
        if _distance(mouse, self.box) == 0 and not self.following:
            if self._since is None or math.dist(mouse, self._still) > 6 * self.scale:  # only passing over it
                self._since, self._still = now, mouse
            return now - self._since >= REST
        self._since = None
        goal = self._goal(mouse)
        # It starts to follow when the mouse went away, not when the mouse comes to it.
        self.following = self.following or _distance(mouse, self.box) > 110 * self.scale
        if self.following:
            share = 1 - math.exp(-7 * passed)
            self.x += (goal[0] - self.x) * share
            self.y += (goal[1] - self.y) * share
            self.following = math.dist(goal, (self.x, self.y)) > 3
        return False

    def open(self, size: tuple[int, int]) -> tuple[int, int]:
        """The card opens next to the companion, on the screen, and never under the mouse."""
        left, top, right, bottom = self.box
        first_x, first_y, last_x, last_y = self.room((left + right) // 2, (top + bottom) // 2)
        gap = round(8 * self.scale)
        x = min(max(left, first_x), last_x - size[0])
        y = min(max(top, first_y), last_y - size[1])
        for place in ((right + gap, y), (left - gap - size[0], y), (x, bottom + gap), (x, top - gap - size[1])):
            if first_x <= place[0] <= last_x - size[0] and first_y <= place[1] <= last_y - size[1]:
                break
        self.card, self._since = (place[0], place[1], place[0] + size[0], place[1] + size[1]), None
        return place


def _distance(point: tuple[int, int], box: tuple[int, int, int, int]) -> float:
    left, top, right, bottom = box
    return math.hypot(max(left - point[0], 0, point[0] - right), max(top - point[1], 0, point[1] - bottom))


def draw(style: str, name: str, color: str, scale: float, frame: int, pose: tuple[str, int, int] = ("wave", 0, 0), pet: str = "cat") -> Image.Image:
    """One picture of the companion. All pictures of one companion have the same size."""
    letters = font(round(12 * scale))
    name = name[:18] + " asks"
    label = round(letters.getlength(name) + 16 * scale), round(20 * scale)
    figure = _pet(pet, color, frame, *pose) if style == "pet" else _pointer(color, frame)
    # A pet grows by whole pixels only, else its squares come out uneven.
    body = figure.height * max(round(2 * scale), 1) if style == "pet" else round(30 * scale)
    wide = max(label[0], round(66 * scale), round(figure.width * body / figure.height))
    image = Image.new("RGBA", (wide + 2, body + label[1] + round(4 * scale)))
    smooth = Image.Resampling.NEAREST if style == "pet" else Image.Resampling.LANCZOS
    figure = figure.resize((round(figure.width * body / figure.height), body), smooth)
    image.alpha_composite(figure, ((image.width - figure.width) // 2, 0))
    pen = ImageDraw.Draw(image)
    top = image.height - label[1] - 1
    left = (image.width - label[0]) // 2
    pen.rounded_rectangle((left, top, left + label[0], top + label[1]), round(7 * scale), fill=color, outline="white", width=max(1, round(scale)))
    pen.text((left + label[0] // 2, top + label[1] // 2), name, fill="white", font=letters, anchor="mm")
    return image


def _pet(pet: str, color: str, frame: int, doing: str, right: int, down: int, edge: bool = True) -> Image.Image:
    """The pixel pet: it waves, walks along, blinks, looks at the mouse, and is happy when the mouse visits it.

    As the pointer of an agent it also types, thinks and naps, see cursors.py.
    """
    its = _SHAPES["pets"].get(pet) or _SHAPES["pets"]["cat"]
    wide, high = _SHAPES["size"]
    figure = Image.new("RGBA", (wide + 2, high + 3))
    pen = ImageDraw.Draw(figure)
    beat, up = frame % 2, 1 if doing in ("walk", "happy") and frame % 2 else 0  # it bounces while it walks and when it is happy
    if doing in ("think", "nap") and frame % 8 > 3:
        up = -1  # it breathes, slowly
    paint = {**_SHAPES["colors"], **its["colors"], "r": color, "R": tuple(round(part * 0.72) for part in ImageColor.getrgb(color)[:3])}
    paint["f"] = paint[its["feet"]]

    def pixels(left: int, top: int, rows: list[str]) -> None:
        for y, row in enumerate(rows, top + 2 - up):
            for x, letter in enumerate(row, left + 1):
                if letter != ".":
                    pen.point((x, y), paint[letter])

    def picture(of: dict) -> None:
        pixels(of["x"], of["y"], of["rows"])

    picture(its["tail"][beat])
    if doing == "wave":
        picture(_SHAPES["paw"][beat])
    pixels(0, 0, its["body"])
    if up >= 0:
        picture(_SHAPES["feet"][1 + beat if doing == "walk" else 0])
    paint["i"], paint["w"] = its["eye"], "white"
    left, other, top = its["eyes"]
    for x in (left, other):
        if doing == "happy":
            pixels(x - 1, top, ["..i..", ".i.i.", "i...i"])
        elif doing == "nap":
            pixels(x - 1, top + 2, ["i...i", ".iii."])
        elif frame % 13 == 11:
            pixels(x, top + 2, ["iii"])
        else:
            pixels(x + 2 * right - 1, top + down, ["wii", "wii", "iii", "iii"])
    if doing == "type":
        own, paint = paint, {**CURSORS["colors"], "r": color}
        picture(CURSORS["keyboard"])
        key = frame * 7 % 18 // 2 * 2 + 1  # another key lights up each time
        pixels(CURSORS["keyboard"]["x"] + 1 + key, CURSORS["keyboard"]["y"] + 1 + frame % 2 * 2, ["r"])
        paint = own
        for x, lifted in (3, beat), (16, 1 - beat):
            pixels(x + frame % 3 - 1, 17 + 2 * (1 - lifted), [".oo.", "obbo", "obbo", ".oo."])
    return edged(figure) if edge else figure


def edged(figure: Image.Image) -> Image.Image:
    """With a light edge around it, so that it can be seen on every background."""
    image = Image.new("RGBA", figure.size)
    image.paste("#fffaf0", mask=figure.getchannel("A").filter(ImageFilter.MaxFilter(3)))
    image.alpha_composite(figure)
    return image


def _pointer(color: str, frame: int) -> Image.Image:
    k = _FINE
    image = Image.new("RGBA", (28 * k, 36 * k))
    low = (frame % 2) * 2 * k
    arrow = [(3, 2), (3, 28), (10, 22), (15, 32), (20, 30), (15, 20), (24, 20)]
    ImageDraw.Draw(image).polygon([(x * k, y * k + low) for x, y in arrow], fill=color, outline="white", width=2 * k)
    return image


def portrait(pet: str, color: str) -> Image.Image:
    """A pet that looks at the user, in the color of its agent."""
    return _pet(pet, color, 0, "wave", 0, 0)


def icon(size: int, ground: str = "#fbf3df") -> Image.Image:
    """The cat as the picture of the app, on a rounded square or on nothing."""
    cat = _pet("cat", "#5b7f3f", 0, "wave", 0, 0)
    cat = cat.crop(cat.getbbox())
    image, room = Image.new("RGBA", (size, size)), size * (0.62 if ground else 1)
    if ground:
        edge = size // 10
        ImageDraw.Draw(image).rounded_rectangle((edge, edge, size - edge, size - edge), size * 0.18, fill=ground)
    times = max(int(room / max(cat.size)), 1)
    cat = cat.resize((cat.width * times, cat.height * times), Image.Resampling.NEAREST)
    image.alpha_composite(cat, ((size - cat.width) // 2, (size - cat.height) // 2))
    return image


if __name__ == "__main__":
    import sys

    icon(1024).save(sys.argv[1])
