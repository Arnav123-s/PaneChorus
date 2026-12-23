"""A small web on the simulated desktop: a shop with a search, a page with a form, and pages to compare. Also used by demo/model_check.py."""

from urllib.parse import parse_qs, quote, urlsplit

from fakes import FakeDesktop

from panechorus.desktop import Element, Snapshot

SHOP = "https://shop.example.com"
KITES = [("Kite Swift", 18, "for beginners", 0.4), ("Kite Falcon", 42, "for strong wind", 0.9), ("Kite Mini", 9, "for small children", 0.2), ("Kite Storm", 65, "for stunts", 1.1)]
LINE, SHOWN = 30, 14  # height of a line, and how many lines show at once
Item = tuple[str, str, str, str]  # kind, name, value, where it leads


def pages(url: str) -> tuple[str, list[Item]]:
    at = urlsplit(url)
    top: list[Item] = [("Hyperlink", "Home", "", SHOP), ("Hyperlink", "Help", "", f"{SHOP}/help"), ("Hyperlink", "Contact", "", f"{SHOP}/contact")]
    if at.hostname == "north.example.com":
        return "North Hotel", [("Text", "North Hotel", "", ""), ("Text", "A quiet house by the lake.", "", ""), ("Text", "One night costs 80 euros, breakfast included.", "", "")]
    if at.hostname == "south.example.com":
        return "South Hotel", [("Text", "South Hotel", "", ""), ("Text", "In the middle of the old town.", "", ""), ("Text", "One night costs 120 euros, breakfast costs extra.", "", "")]
    if at.path == "/search":
        words = parse_qs(at.query)["q"][0]
        found = [k for k in KITES if any(w.rstrip("s") in k[0].lower() for w in words.lower().split())]
        rows = [i for name, price, fits, _ in found for i in (("Hyperlink", name, "", f"{SHOP}/item?n={quote(name)}"), ("Text", f"{price} euros, {fits}", "", ""), ("Hyperlink", "Details", "", f"{SHOP}/help"))]
        return f"{words} - Little Shop", [*top, ("Edit", "Search the shop", words, ""), ("Text", f"{len(found)} results", "", ""), *rows]
    if at.path == "/item":
        name = parse_qs(at.query)["n"][0]
        price, fits, weight = next(k[1:] for k in KITES if k[0] == name)
        return f"{name} - Little Shop", [*top, ("Edit", "Search the shop", "", ""), ("Text", name, "", ""), ("Text", f"Price: {price} euros", "", ""), ("Text", f"A kite {fits}. It weighs {weight} kg.", "", ""), ("Button", "Add to basket", "", "")]
    if at.path == "/contact":
        return "Contact - Little Shop", [*top, ("Edit", "Your name", "", ""), ("Edit", "E-mail", "", ""), ("Edit", "Message", "", ""), ("Button", "Send", "", SHOP)]
    if at.path == "/help":
        questions = [("Text", f"Question {n}: how do I wash part {n} of a kite? With water.", "", "") for n in range(1, 26)]
        return "Help - Little Shop", [*top, *questions, ("Text", "Returns", "", ""), ("Text", "You can send everything back within 45 days.", "", ""), *[("Text", f"Note {n}", "", "") for n in range(12)]]
    if at.path == "/questions":
        asked = [("How do I wash a kite?", "With cold water."), ("Which wind is good?", "A light breeze."), ("How long is the line?", "30 metres."), ("Do you repair kites?", "Yes, most tears."),
                 ("Can I pick up my kite?", "Yes, from Monday to Friday."), ("Can I send something back?", "Yes, within 45 days."), ("Where are you?", "In the old mill."), ("Do you have gift cards?", "Yes, from 10 euros.")]
        return "Questions - Little Shop", [*top, *[("Text", line, "", "") for both in asked for line in both]]
    return "Little Shop", [*top, ("Edit", "Search the shop", "", ""), ("Text", "Welcome to the shop for everything that flies.", "", "")]


class Web(FakeDesktop):
    def __init__(self) -> None:
        super().__init__()
        self.at: dict[int, list] = {}  # window: addresses it was at, and the first line that shows
        self.sent: list[dict] = []
        self.title_last = False

    def _go(self, handle: int, url: str) -> None:
        title, items = pages(url)
        self.at.setdefault(handle, [[], 0])[0].append(url)
        self.at[handle][1] = 0
        self.open[handle]["window"].title = title
        self.open[handle]["page"] = [list(i) for i in items]
        self.open[handle]["elements"] = [tuple(i[:3]) for i in items[:SHOWN]]

    def _show(self, handle: int, first: int) -> bool:
        page, was = self.open[handle]["page"], self.at[handle][1]
        self.at[handle][1] = max(0, min(first, len(page) - SHOWN))
        self.open[handle]["elements"] = [tuple(i[:3]) for i in page[self.at[handle][1]:][:SHOWN]]
        return self.at[handle][1] != was

    def snapshot(self, handle, owner):
        found = super().snapshot(handle, owner)
        if handle not in self.at:
            return found
        left = 60
        elements = []
        for n, e in enumerate(found.elements):  # the menu is one row, everything else one below the other
            menu = e.name in ("Home", "Help", "Contact") and e.type == "Hyperlink"
            size = 24 if e.name.startswith("Kite ") else 16
            top = 90 if menu else 90 + n * LINE
            elements.append(Element(e.index, e.type, e.name, e.value, True, (left + 80 * n if menu else left, top, left + 80 * n + 70 if menu else 500, top + size)))
        if self.title_last:  # a Mac tells the title of the page after everything on it
            elements.append(Element(len(elements) + 1, "Text", found.window.title, "", True, (left, 90, 560, 90 + SHOWN * LINE)))
        first = self.at[handle][1]
        return Snapshot(found.window, elements, False, first > 0, first + SHOWN < len(self.open[handle]["page"]))

    def open_url(self, url, agents=frozenset(), window=0):
        found = super().open_url(url, agents, window)
        self.pages.add(found.handle)
        self._go(found.handle, url)
        return found

    def _item(self, handle: int, index: int) -> list:
        return self.open[handle]["page"][self.at[handle][1] + index - 1]

    def click(self, owner, index, real_mouse, override_px, borrow=False):
        said, handle = super().click(owner, index, real_mouse, override_px, borrow), self.owners[owner]
        if handle in self.at:
            if self._item(handle, index)[1] == "Send":
                self.sent.append({i[1]: i[2] for i in self.open[handle]["page"] if i[0] == "Edit"})
            if there := self._item(handle, index)[3]:
                self._go(handle, there)
        return said

    def write_text(self, owner, index, text, borrow=False, after=None):
        said, handle = super().write_text(owner, index, text, borrow, after), self.owners[owner]
        if handle in self.at:
            self._item(handle, index)[2] = text
        return said

    def press_keys(self, handle, keys, borrow=False):
        said = super().press_keys(handle, keys, borrow)
        if handle in self.at and keys == "enter" and (words := next((i[2] for i in self.open[handle]["page"] if i[1] == "Search the shop"), "")):
            self._go(handle, f"{SHOP}/search?q={quote(words)}")
        if handle in self.at and keys == "alt+left" and len(self.at[handle][0]) > 1:
            self.at[handle][0].pop()
            self._go(handle, self.at[handle][0].pop())
        return said

    def scroll(self, handle, where, words=""):
        super().scroll(handle, where, words)
        page, first = self.open[handle]["page"], self.at[handle][1]
        if words:
            line = next((n for n, i in enumerate(page) if words.lower() in i[1].lower()), None)
            if line is None:
                from panechorus.desktop import DesktopError
                raise DesktopError(f"{words!r} is not on this page.")
            self._show(handle, line)
            return f"Went to {page[line][1]!r}."
        moved = self._show(handle, {"down": first + SHOWN - 2, "up": first - SHOWN + 2, "top": 0, "bottom": len(page)}[where])
        return f"Scrolled {where}." if moved else f"This is already the {'end' if where in ('down', 'bottom') else 'start'} of the page."
