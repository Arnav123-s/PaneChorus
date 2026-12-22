"""Pictures that agents draw, one shape per line, such as ``sun 80 20 15 yellow``.

A model only says what goes where. The shapes themselves are drawn here, so a
small model can make a nice picture with few tokens, and nothing it says runs.
"""

from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterator

from PIL import Image, ImageColor, ImageDraw, ImageFont

SIZE = (1920, 1080)
COLORS = ("red", "orange", "yellow", "gold", "green", "darkgreen", "lightgreen", "teal", "skyblue", "blue", "navy", "purple", "plum", "pink",
          "salmon", "brown", "tan", "beige", "white", "lightgray", "gray", "black")
# From the back to the front. Models often name the sky last, which would cover everything.
SHAPES = ("sky", "stars", "rainbow", "sun", "moon", "cloud", "bird", "mountain", "hill", "sea", "ground", "house", "tree", "flower", "boat", "person",
          "circle", "square", "triangle", "star", "heart", "line", "text")
BACK = SHAPES.index("ground")
MOST = 40


class DrawingError(ValueError):
    """A picture that cannot be drawn, worded so that the model can correct it."""


@dataclass(frozen=True)
class Shape:
    kind: str
    x: float  # the middle of the shape, 0 is left and 100 is right
    y: float  # 0 is the top and 100 the bottom
    size: float  # how wide it is, compared with the picture
    color: str
    more: str = ""  # a second color, or the words of a text


def _number(value: Any, least: float, most: float, otherwise: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return otherwise
    return min(max(number, least), most) if math.isfinite(number) else otherwise


def _color(value: Any, otherwise: str) -> str:
    text = str(value or "").strip().lower().replace(" ", "")
    try:
        ImageColor.getrgb(text)
    except ValueError:
        return otherwise
    return text


def as_lines(shapes: Any) -> str:
    """The answer of a local model, which lists its shapes as objects, in the form that all others use."""
    lines = []
    for item in shapes if isinstance(shapes, list) else []:
        if isinstance(item, dict):
            lines.append(" ".join(str(item.get(k, "")) for k in ("shape", "x", "y", "size", "color")) + f" {item.get('more', '')}".rstrip())
    return "\n".join(lines)


def parse(text: str) -> list[Shape]:
    """The shapes in the order in which they are drawn."""
    found, unknown = [], []
    for line in re.split(r"[\n;]+", text):
        words = line.strip(" -*\t,").replace(",", " ").split()
        if not words:
            continue
        kind = words[0].lower().rstrip(":")
        kind = kind if kind in SHAPES else kind.removesuffix("s")
        if kind not in SHAPES:
            unknown.append(words[0][:20])
            continue
        numbers = []
        rest = words[1:]
        while rest and len(numbers) < 3 and re.fullmatch(r"-?\d+(?:\.\d+)?%?", rest[0]):
            numbers.append(rest.pop(0).rstrip("%"))
        x, y, size = [_number(n, 0, 100, d) for n, d in zip([*numbers, None, None, None], (50, 50, 20))]
        color = _color(rest.pop(0) if rest else "", "")
        more = " ".join(rest)[:80]
        found.append(Shape(kind, x, y, max(size, 1), color, more if kind == "text" else _color(more.split()[0] if more else "", "")))
    if not found:
        raise DrawingError(f"There is nothing to draw{f' in {unknown[:3]}' if unknown else ''}. Write one shape per line, such as: sun 80 20 15 yellow. Shapes: {', '.join(SHAPES)}.")
    if len(found) > MOST:
        raise DrawingError(f"Use at most {MOST} shapes.")
    order = {id(s): min(SHAPES.index(s.kind), BACK + 1) for s in found}
    return sorted(found, key=lambda s: order[id(s)])


def _mix(a: str, b: str, part: float) -> tuple[int, int, int]:
    one, two = ImageColor.getrgb(a)[:3], ImageColor.getrgb(b)[:3]
    return tuple(round(p + (q - p) * part) for p, q in zip(one, two))  # type: ignore[return-value]


def _fade(image: Image.Image, top: float, bottom: float, first: str, second: str) -> None:
    """A soft change of color from the top to the bottom."""
    top, bottom = round(top), max(round(bottom), round(top) + 1)
    strip = Image.new("RGB", (1, bottom - top))
    for y in range(strip.height):
        strip.putpixel((0, y), _mix(first, second, y / strip.height))
    image.paste(strip.resize((image.width, strip.height)), (0, top))


def _font(size: int):
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _around(x: float, y: float, r: float, squash: float = 1) -> tuple[float, float, float, float]:
    return (x - r, y - r * squash, x + r, y + r * squash)


class _Painter:
    def __init__(self, image: Image.Image) -> None:
        self.image, self.pen = image, ImageDraw.Draw(image)
        self.w, self.h = image.size

    def paint(self, shape: Shape) -> None:
        getattr(self, f"_{shape.kind}")(shape.x / 100 * self.w, shape.y / 100 * self.h, shape.size / 100 * self.w / 2, shape)

    def _sky(self, _x, _y, _r, s):
        first = s.color or "skyblue"
        _fade(self.image, 0, self.h, first, s.more or "#%02x%02x%02x" % _mix(first, "white", 0.55))

    def _stars(self, _x, _y, _r, s):
        spread = random.Random(7)  # the same picture each time
        for _ in range(90):
            x, y, r = spread.random() * self.w, spread.random() * self.h * 0.6, spread.uniform(0.0006, 0.0019) * self.w
            self.pen.ellipse(_around(x, y, r), fill=s.color or "white")

    def _rainbow(self, x, y, r, s):
        for number, color in enumerate(("#e4572e", "#f3a712", "#ffe066", "#5fad56", "#3b8ea5", "#6a4c93")):
            self.pen.arc(_around(x, y, r - number * r * 0.07), 180, 360, fill=color, width=max(round(r * 0.075), 2))

    def _sun(self, x, y, r, s):
        color = s.color or "gold"
        glow = Image.new("L", self.image.size, 0)
        pen = ImageDraw.Draw(glow)
        for step in range(8, 0, -1):
            pen.ellipse(_around(x, y, r * (0.75 + step * 0.13)), fill=round(120 / step))
        self.image.paste(Image.new("RGB", self.image.size, _mix(color, "white", 0.35)), mask=glow)
        self.pen.ellipse(_around(x, y, r * 0.75), fill=color)

    def _moon(self, x, y, r, s):
        shape = Image.new("L", self.image.size, 0)
        pen = ImageDraw.Draw(shape)
        pen.ellipse(_around(x, y, r), fill=255)
        pen.ellipse(_around(x + r * 0.45, y - r * 0.2, r * 0.9), fill=0)
        self.image.paste(Image.new("RGB", self.image.size, s.color or "#fdf6d8"), mask=shape)

    def _cloud(self, x, y, r, s):
        for dx, dy, part in ((-0.55, 0.08, 0.4), (-0.12, -0.14, 0.52), (0.38, -0.02, 0.44), (0.7, 0.12, 0.3)):
            self.pen.ellipse(_around(x + dx * r, y + dy * r, part * r), fill=s.color or "white")
        self.pen.rounded_rectangle((x - r * 0.9, y + r * 0.05, x + r, y + r * 0.45), r * 0.2, fill=s.color or "white")

    def _bird(self, x, y, r, s):
        wide = max(round(r * 0.14), 2)
        self.pen.arc((x - r, y - r * 0.5, x, y + r * 0.5), 200, 350, fill=s.color or "black", width=wide)
        self.pen.arc((x, y - r * 0.5, x + r, y + r * 0.5), 190, 340, fill=s.color or "black", width=wide)

    def _mountain(self, x, y, r, s):
        color, top, foot = s.color or "#6b7a8f", y - r * 0.9, max(y + r * 0.6, self.h)
        side = r * (foot - top) / (r * 1.5)
        self.pen.polygon([(x - side, foot), (x, top), (x + side, foot)], fill=color)
        self.pen.polygon([(x, top), (x + side, foot), (x + side * 0.15, foot)], fill=_mix(color, "black", 0.18))
        snow = side * 0.2
        self.pen.polygon([(x, top), (x - snow, top + (foot - top) * 0.2), (x - snow * 0.3, top + (foot - top) * 0.16), (x + snow * 0.2, top + (foot - top) * 0.23), (x + snow, top + (foot - top) * 0.2)], fill="white")

    def _hill(self, x, y, r, s):
        self.pen.ellipse((x - r, y - r * 0.35, x + r, y - r * 0.35 + (self.h - y + r) * 2), fill=s.color or "#7fb069")

    def _sea(self, _x, y, _r, s):
        color = s.color or "teal"
        _fade(self.image, y, self.h, "#%02x%02x%02x" % _mix(color, "white", 0.25), s.more or "#%02x%02x%02x" % _mix(color, "black", 0.35))
        spread = random.Random(3)
        for _ in range(26):
            left, high, wide = spread.random() * self.w, y + spread.random() * (self.h - y), spread.uniform(0.02, 0.07) * self.w
            self.pen.line((left, high, left + wide, high), fill=_mix(color, "white", 0.5), width=max(self.h // 400, 1))

    def _ground(self, _x, y, _r, s):
        color = s.color or "#6a994e"
        _fade(self.image, y, self.h, color, "#%02x%02x%02x" % _mix(color, "black", 0.3))

    def _house(self, x, y, r, s):
        color = s.color or "beige"
        self.pen.rectangle((x - r * 0.8, y - r * 0.2, x + r * 0.8, y + r * 0.9), fill=color)
        self.pen.rectangle((x + r * 0.35, y - r * 0.95, x + r * 0.58, y - r * 0.3), fill="#7a4a3a")
        self.pen.polygon([(x - r, y - r * 0.2), (x, y - r), (x + r, y - r * 0.2)], fill=s.more or "#b4532a")
        self.pen.rectangle((x - r * 0.17, y + r * 0.3, x + r * 0.17, y + r * 0.9), fill="#5c3d2e")
        for side in (-0.5, 0.5):
            self.pen.rectangle((x + (side - 0.17) * r, y + r * 0.05, x + (side + 0.17) * r, y + r * 0.38), fill="#ffe9a8", outline="#5c3d2e", width=max(round(r * 0.04), 1))

    def _tree(self, x, y, r, s):
        color = s.color or "#4f7942"
        self.pen.rectangle((x - r * 0.14, y, x + r * 0.14, y + r * 1.1), fill="#6b4a32")
        for dx, dy, part in ((-0.45, 0, 0.5), (0.45, 0, 0.5), (0, -0.45, 0.6), (0, 0.05, 0.55)):
            self.pen.ellipse(_around(x + dx * r, y + dy * r, part * r), fill=color)
        self.pen.ellipse(_around(x - r * 0.18, y - r * 0.55, r * 0.28), fill=_mix(color, "white", 0.18))

    def _flower(self, x, y, r, s):
        self.pen.line((x, y, x, y + r * 2), fill="#4f7942", width=max(round(r * 0.14), 2))
        self.pen.ellipse((x, y + r * 1.1, x + r * 0.8, y + r * 1.45), fill="#4f7942")
        for turn in range(6):
            angle = turn * math.pi / 3
            self.pen.ellipse(_around(x + math.cos(angle) * r * 0.55, y + math.sin(angle) * r * 0.55, r * 0.4), fill=s.color or "pink")
        self.pen.ellipse(_around(x, y, r * 0.33), fill=s.more or "gold")

    def _boat(self, x, y, r, s):
        self.pen.polygon([(x - r, y), (x + r, y), (x + r * 0.65, y + r * 0.4), (x - r * 0.65, y + r * 0.4)], fill=s.color or "brown")
        self.pen.line((x, y, x, y - r * 1.2), fill="#5c3d2e", width=max(round(r * 0.06), 2))
        self.pen.polygon([(x + r * 0.07, y - r * 1.15), (x + r * 0.07, y - r * 0.12), (x + r * 0.8, y - r * 0.12)], fill=s.more or "white")

    def _person(self, x, y, r, s):
        color, wide = s.color or "black", max(round(r * 0.16), 2)
        self.pen.ellipse(_around(x, y - r * 0.75, r * 0.3), fill=color)
        for line in ((x, y - r * 0.5, x, y + r * 0.35), (x - r * 0.5, y - r * 0.1, x + r * 0.5, y - r * 0.1), (x, y + r * 0.35, x - r * 0.4, y + r), (x, y + r * 0.35, x + r * 0.4, y + r)):
            self.pen.line(line, fill=color, width=wide)

    def _circle(self, x, y, r, s):
        self.pen.ellipse(_around(x, y, r), fill=s.color or "gray")

    def _square(self, x, y, r, s):
        self.pen.rectangle(_around(x, y, r), fill=s.color or "gray")

    def _triangle(self, x, y, r, s):
        self.pen.polygon([(x, y - r), (x + r, y + r * 0.8), (x - r, y + r * 0.8)], fill=s.color or "gray")

    def _star(self, x, y, r, s):
        points = [(x + math.sin(n * math.pi / 5) * r * (1 if n % 2 == 0 else 0.42), y - math.cos(n * math.pi / 5) * r * (1 if n % 2 == 0 else 0.42)) for n in range(10)]
        self.pen.polygon(points, fill=s.color or "gold")

    def _heart(self, x, y, r, s):
        points = []
        for n in range(72):
            t = n * math.pi / 36
            points.append((x + 16 * math.sin(t) ** 3 / 17 * r, y - (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)) / 17 * r))
        self.pen.polygon(points, fill=s.color or "red")

    def _line(self, x, y, r, s):
        self.pen.line((x - r, y, x + r, y), fill=s.color or "black", width=max(self.h // 150, 2))

    def _text(self, x, y, r, s):
        words = s.more or "Hello"
        size = max(round(r * 2 / max(len(words), 1) * 1.7), 12)  # the size says how wide the words are together
        self.pen.text((x, y), words, font=_font(min(size, self.h // 4)), fill=s.color or "black", anchor="mm", stroke_width=max(size // 24, 1), stroke_fill=_mix(s.color or "black", "white" if s.color in ("", "black", "navy") else "black", 0.8))


def draw(shapes: list[Shape], size: tuple[int, int] = SIZE, paper: str = "#fbf6ea") -> Iterator[tuple[Shape, Callable[..., Image.Image]]]:
    """Paint one shape after the other, so that the user can watch. Each time: what was painted, and how to get the picture so far."""
    canvas = Image.new("RGB", (size[0] * 3 // 2, size[1] * 3 // 2), paper)  # larger, because the edges get smooth when it shrinks
    painter = _Painter(canvas)
    for shape in shapes:
        painter.paint(shape)
        yield shape, lambda at=size: canvas.resize(at, Image.Resampling.LANCZOS)


def picture(text: str, size: tuple[int, int] = SIZE) -> Image.Image:
    done = None
    for _shape, look in draw(parse(text), size):
        done = look
    return done()  # type: ignore[misc]
