"""What web pages need on every system."""

from __future__ import annotations

from typing import Callable, TypeVar

from . import Element

Item = TypeVar("Item")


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
