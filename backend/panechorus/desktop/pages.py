"""What web pages need on every system."""

from __future__ import annotations

from typing import Any, Callable, TypeVar

from . import Element

Item = TypeVar("Item")
Box = tuple[int, int, int, int]
NO_PLACE = 2  # so many parts without a place are out of view. A single one is often a hidden link for screen readers


def on_lines(found: list[Item], element_of: Callable[[Item], Element]) -> list[Item]:
    """The texts of a web page as a person reads them: "Downloads", ":" and "13,838" are one line and not three."""
    lines: list[Item] = []
    for item in found:
        element, last = element_of(item), element_of(lines[-1]) if lines else None
        if last and element.type == last.type == "Text":
            a, b = last.rect, element.rect
            if min(a[3], b[3]) - max(a[1], b[1]) > (b[3] - b[1]) / 2 and b[0] >= a[0] and len(last.name) + len(element.name) < 300:
                last.name += ("" if element.name in ":,.;)" else " ") + element.name
                last.rect = (a[0], min(a[1], b[1]), b[2], max(a[3], b[3]))
                continue
        lines.append(item)
    kept = []
    for place, item in enumerate(lines):
        if element_of(item).type == "Text":
            if not any(c.isalnum() for c in element_of(item).name):
                continue  # only a bullet or a small picture
            # A heading that only repeats the link and the button in it
            parts, name = "", " ".join(element_of(item).name.split())
            for other in lines[place + 1:place + 8]:
                parts = f"{parts} {element_of(other).name}".strip()
                if len(parts) >= len(name):
                    break
            if parts and parts != element_of(item).name and parts.startswith(name) or parts == name and len(lines) > place + 1:
                continue
        kept.append(item)
    return kept


def is_squeezed(box: Box, view: Box) -> bool:
    return box[3] - box[1] <= 1 and (box[1] <= view[1] + 1 or box[3] >= view[3] - 1)


def with_places(parts: list[tuple[Any, str, Box | None]], view: Box) -> list[tuple[Any, str, Box]]:
    """A guess for parts of a page that have no place because they are out of view: they follow each other above or below, as far apart as those that show.

    Chrome on a Mac squeezes them into a strip of one pixel at the edge of the view instead, which says no more than no place at all.
    """
    squeezed = {n for n, (_, _, box) in enumerate(parts) if box and is_squeezed(box, view)}
    parts = [(ref, words, None if n in squeezed else box) for n, (ref, words, box) in enumerate(parts)]
    seen = [n for n, (_, _, box) in enumerate(parts) if box and box[1] < view[3] - 1 and box[3] > view[1] + 1]
    if not seen:
        return [p for p in parts if p[2]]
    first, last = seen[0], seen[-1]
    over = min(squeezed, default=first) < first or sum(not box for *_, box in parts[:first]) >= NO_PLACE
    under = max(squeezed, default=last) > last or sum(not box for *_, box in parts[last + 1:]) >= NO_PLACE
    each = max(8, (view[3] - view[1]) // (last - first + 1))
    placed = []
    for n, (ref, words, box) in enumerate(parts):
        if not box and under and n > last:
            box = (view[0], view[3] + each * (n - last - 1) + 2, view[2], view[3] + each * (n - last) + 2)
        elif not box and over and n < first:
            box = (view[0], view[1] - each * (first - n) - 2, view[2], view[1] - each * (first - n - 1) - 2)
        if box:
            placed.append((ref, words, box))
    return placed
