"""The small permission card on the screen: what it shows and where its buttons are.

It never takes the focus, so the user can go on typing and answer whenever they like.
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

READY_AFTER = 1.0  # seconds during which clicks do not count, so nobody approves something that just appeared under the mouse
MOST_LINES = 8
_ALSO_READABLE = set("‘’“”–—…•€\n")


def font(size: int):
    for name in ("segoeui.ttf", "DejaVuSans.ttf", "NotoSans-Regular.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def _wrap(text: str, letters, width: int) -> list[str]:
    lines = []
    for paragraph in text.replace("\r\n", "\n").split("\n"):
        line = ""
        for letter in paragraph:
            if letters.getlength(line + letter) > width:
                cut = line.rfind(" ") + 1 or len(line)
                lines.append(line[:cut])
                line = line[cut:]
            line += letter
        lines.append(line)
    return lines


def _readable(text: str) -> bool:
    """Only what the card can show exactly. Hidden or missing characters must not be approved unseen."""
    return all(" " <= c <= "~" or "\xa1" <= c <= "\u017f" and c != "\xad" or c in _ALSO_READABLE for c in text)


INK, PAPER, LEAF = "#261c15", "#fbf4e4", "#4d6b35"  # the colors of the app


def draw(request: dict, scale: float = 1.0) -> tuple[Image.Image, dict[str, tuple[int, int, int, int]]]:
    """The picture of the card, and the place of each answer: "no", "yes" and "always"."""
    def px(value: float) -> int:
        return round(value * scale)

    kind, width, pad = request["kind"], px(380), px(14)
    big, small = font(px(13)), font(px(12))
    asks = {"guide": "asks you to:", "borrow": "asks to borrow your mouse or keyboard:"}.get(kind, "wants to:")
    exact = "" if request["exact"].strip() in request["title"] else request["exact"].replace("\t", "    ")
    content = [(line, big, INK) for line in _wrap(request["title"], big, width - 2 * pad)]
    content += [(line, small, "#5a4932") for line in _wrap(exact, small, width - 2 * pad)] if exact else []
    complete = len(content) <= MOST_LINES and _readable(request["title"] + exact)
    if not complete:
        content = [("This is too long or unusual to show here.", big, INK), ("Open PaneChorus to read it before you allow it.", big, INK)]
    if request["window"]:
        content.append((_wrap(f"In: {request['window']}", small, width - 2 * pad)[0], small, "#6f5b40"))
    if request["reason"] and kind == "risk":
        content += [(line, small, "#824c0b") for line in _wrap(request["reason"], small, width - 2 * pad)[:2]]
    if (request.get("review") or {}).get("verdict") == "be_careful":
        content.append((f"{request['review']['agentName'][:24]} says: be careful. See PaneChorus.", small, "#8f2f2a"))

    names = {"guide": ("End", "Done, next"), "borrow": ("Not now", "Allow once")}.get(kind, ("Deny", "Allow once"))
    answers = [("no", names[0])] + ([("yes", names[1])] if complete else [])
    answers += [("always", "Allow for this task")] if complete and request.get("canRemember") else []

    line, top = px(19), px(40)
    height = top + line * len(content) + px(52)
    image = Image.new("RGB", (width, height), PAPER)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, width - 1, height - 1), outline="#937c5a")
    pen.rectangle((0, 0, px(5), height), fill=request["color"])
    pen.text((pad, px(12)), _wrap(f"{request['agentName']} {asks}", big, width - 2 * pad)[0], fill=request["color"], font=big)
    for number, (text, letters, color) in enumerate(content):
        pen.text((pad, top + number * line), text, fill=color, font=letters)
    places, right = {}, width - pad
    for answer, name in reversed(answers):
        left = right - round(big.getlength(name)) - px(22)
        place = places[answer] = (left, height - px(40), right, height - px(12))
        main = answer == "yes"
        pen.rounded_rectangle(place, px(5), fill=LEAF if main else PAPER, outline=LEAF if main else "#937c5a")
        pen.text(((left + right) // 2, (place[1] + place[3]) // 2), name, fill="white" if main else INK, font=big, anchor="mm")
        right = left - px(8)
    return image, places


def scale_for(screen_height: int) -> float:
    return min(max(screen_height / 1080, 1.0), 2.5)


def answer_at(places: dict[str, tuple[int, int, int, int]], x: int, y: int) -> str:
    return next((name for name, (left, top, right, bottom) in places.items() if left <= x <= right and top <= y <= bottom), "")
