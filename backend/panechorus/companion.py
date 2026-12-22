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

from PIL import Image, ImageColor, ImageDraw

from .card import font

STYLES = ("card", "pet", "pointer", "hidden")
REST = 0.4  # seconds with a still mouse on the companion until the card opens
AWAY = 1.5  # seconds away from the card until it closes again
FRAME = 0.3  # seconds between two pictures
_FINE = 4  # the pointer is drawn larger first, for smooth edges
_SHAPES = json.loads(Path(__file__).with_name("pets.json").read_text(encoding="utf-8"))
PETS = tuple(_SHAPES["pets"])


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
    body = figure.height * max(round(3 * scale), 1) if style == "pet" else round(30 * scale)
    image = Image.new("RGBA", (max(label[0], round(66 * scale)) + 2, body + label[1] + round(4 * scale)))
    smooth = Image.Resampling.NEAREST if style == "pet" else Image.Resampling.LANCZOS
    figure = figure.resize((round(figure.width * body / figure.height), body), smooth)
    image.alpha_composite(figure, ((image.width - figure.width) // 2, 0))
    pen = ImageDraw.Draw(image)
    top = image.height - label[1] - 1
    left = (image.width - label[0]) // 2
    pen.rounded_rectangle((left, top, left + label[0], top + label[1]), round(7 * scale), fill=color, outline="white", width=max(1, round(scale)))
    pen.text((left + label[0] // 2, top + label[1] // 2), name, fill="white", font=letters, anchor="mm")
    return image


def _pet(pet: str, color: str, frame: int, doing: str, right: int, down: int) -> Image.Image:
    """The pixel pet: it waves, walks along, blinks, looks at the mouse, and is happy when the mouse visits it."""
    its = _SHAPES["pets"].get(pet) or _SHAPES["pets"]["cat"]
    image = Image.new("RGBA", (18, 16))
    pen = ImageDraw.Draw(image)
    beat, up = frame % 2, 1 if doing != "wave" and frame % 2 else 0  # it bounces while it walks and when it is happy
    paint = ImageColor.getrgb(color)

    def pixels(runs, fill, dx: int = 0, dy: int = 0, edge: int = 0) -> None:
        for x, y, width in runs:
            x, y = x + 1 + dx, y + 3 + dy - up
            pen.rectangle((x - edge, y - edge, x + width - 1 + edge, y + edge), fill=fill)

    shape = its["body"] + its["tail"][beat] + (_SHAPES["feet"][1 + beat] if doing == "walk" else _SHAPES["feet"][0])
    if doing == "wave":
        shape = shape + _SHAPES["paw"][beat]
    pixels(shape, "white", edge=1)  # a white edge first, so that it can be seen on every background
    pixels(shape, color)
    pixels(its["dark"], tuple(round(part * 0.72) for part in paint))
    pixels(its["light"], tuple(round(part + (255 - part) * 0.65) for part in paint))
    left, other, top = its["eyes"]
    if doing == "happy":
        pixels([[left, top, 1], [left - 1, top + 1, 1], [left + 1, top + 1, 1], [other + 1, top, 1], [other, top + 1, 1], [other + 2, top + 1, 1]], "white")
    elif frame % 13 == 11:
        pixels([[left, top + 1, 2], [other, top + 1, 2]], "white")
    else:
        pixels([[x, y, 2] for x in (left, other) for y in (top, top + 1)], "white")
        pixels([[left, top, 1], [other, top, 1]], "#0f172a", right, down)
    pixels(its["nose"], its["noseColor"])
    return image


def _pointer(color: str, frame: int) -> Image.Image:
    k = _FINE
    image = Image.new("RGBA", (28 * k, 36 * k))
    low = (frame % 2) * 2 * k
    arrow = [(3, 2), (3, 28), (10, 22), (15, 32), (20, 30), (15, 20), (24, 20)]
    ImageDraw.Draw(image).polygon([(x * k, y * k + low) for x, y in arrow], fill=color, outline="white", width=2 * k)
    return image
