"""Real control of a Mac through its accessibility service, which every app of the Mac speaks.

The rules are those of ``windows.py``: background work never takes the user's
focus, mouse or keyboard, and where only real input works, ``NeedsInput`` is
raised. The user has to allow PaneChorus once, in the settings under Privacy.
A Mac has no way for a program to make Spaces, so agents share the user's.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from urllib.parse import urlsplit
from typing import Any, Callable, Iterator

from ..safety import TERMINALS, is_search, is_search_button
from . import DesktopError, Element, NeedsInput, PointerOverride, Snapshot, Window, is_web_address, keep_guard, whereabouts
from . import mac_system as mac
from .mac_keys import keys as held_keys
from .mac_system import Gone, ask, several
from .pages import NO_PLACE, on_lines, with_places
from .posix import Commands, _clean_env, _normal

OWN_TITLE = "PaneChorus"
MAX_ELEMENTS = 90
MAX_VISITED = 1500
# A browser goes on working in windows that are covered or minimized. This only counts if it is started like this.
WHILE_COVERED = ["--force-renderer-accessibility", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-background-timer-throttling"]
MAX_PAGE = 5000  # parts of a web page, most of them out of view
MAX_TEXT = 20_000
GLIDE_STEPS = 45
PATIENCE = 30.0  # seconds for a new window
DIRECTION = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2068\u2069"))  # marks around numbers that nobody sees

# name -> apps, the first one that is installed is used
APPS: dict[str, list[str]] = {
    "notepad": ["TextEdit"],
    "calculator": ["Calculator"],
    "paint": ["Paintbrush", "Pinta", "Krita", "GIMP", "GIMP-2.10"],
    "wordpad": ["Pages", "Microsoft Word", "LibreOffice", "TextEdit"],
    "explorer": ["Finder"],
    "settings": ["System Settings", "System Preferences"],
    "browser": ["Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium", "Vivaldi", "Safari"],
}
APP_ALIASES = {
    "textedit": "notepad", "text editor": "notepad", "editor": "notepad", "calc": "calculator", "finder": "explorer", "files": "explorer", "file manager": "explorer",
    "file explorer": "explorer", "system settings": "settings", "system preferences": "settings", "safari": "browser", "chrome": "browser", "pages": "wordpad", "preview": "paint",
}
PLACES = ("/Applications", "/System/Applications", str(Path.home() / "Applications"), "/System/Library/CoreServices", "/System/Volumes/Preboot/Cryptexes/App/System/Applications")
CHROMIUM = re.compile(r"chrom|brave|microsoft edge|vivaldi|opera|arc$")

ABOUT = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXEnabled", "AXPosition", "AXSize", "AXChildren", "AXPlaceholderValue")
KINDS = {
    "AXButton": "Button", "AXMenuButton": "Button", "AXDisclosureTriangle": "Button", "AXPopUpButton": "ComboBox", "AXComboBox": "ComboBox", "AXCheckBox": "CheckBox",
    "AXRadioButton": "RadioButton", "AXLink": "Hyperlink", "AXTextField": "Edit", "AXTextArea": "Edit", "AXStaticText": "Text", "AXHeading": "Text",
    "AXMenuItem": "MenuItem", "AXRow": "ListItem", "AXCell": "ListItem",
}
WINDOW_BUTTONS = {"AXCloseButton": "Close", "AXMinimizeButton": "Minimize", "AXZoomButton": "Maximize", "AXFullScreenButton": "Maximize"}
SKIP = {"AXScrollBar", "AXRuler", "AXMenuBar", "AXSplitter", "AXGrowArea", "AXValueIndicator"}
OPENS_MENU = {"AXPopUpButton", "AXMenuButton"}
ASKS = {"AXSheet", "AXDialog", "AXAlert"}
PRESSES = ("AXPress", "AXPick", "AXConfirm", "AXOpen")
SECRET = "AXSecureTextField"

KEYS = {
    "ctrl": "cmd", "cmd": "cmd", "command": "cmd", "win": "cmd", "super": "cmd", "meta": "cmd", "control": "control", "shift": "shift", "alt": "alt", "option": "alt",
    "enter": "enter", "return": "enter", "tab": "tab", "esc": "esc", "escape": "esc", "delete": "delete", "del": "delete", "backspace": "backspace",
    "home": "home", "end": "end", "pageup": "pageup", "pagedown": "pagedown", "up": "up", "down": "down", "left": "left", "right": "right", "space": "space",
    **{f"f{n}": f"f{n}" for n in range(1, 13)},
}

Focus = tuple[int, int]  # the process and the window that have the user's keyboard


def _process_name(pid: int) -> str:
    return os.path.basename(mac.program(pid)).lower()


def _is_own(title: str, pid: int, process: str) -> bool:
    # Agents must never see or click PaneChorus itself, or one could approve its own request.
    if pid == os.getpid() or title.startswith(OWN_TITLE) or process == OWN_TITLE.lower():
        return True
    return process in TERMINALS and OWN_TITLE.lower() in title.lower()


def _bundle(names: list[str]) -> str:
    return next((path for name in names for place in PLACES if os.path.isdir(path := f"{place}/{name}.app")), "")


def _focused_window(pid: int) -> int:
    try:
        return mac.number_of(mac.get(mac.app(pid), "AXFocusedWindow"))
    except Gone:
        return 0


def _focus() -> Focus:
    pid = mac.front_app()
    return pid, _focused_window(pid) if pid else 0


def allowed(ask_for_it: bool = False) -> bool:
    """Whether the user has allowed PaneChorus to use other apps."""
    from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt

    return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: ask_for_it}))


class _FocusGuard:
    """While an agent works, hands the keyboard straight back to the user whenever a window of the agent takes it. What the user types meanwhile waits.

    If the user goes to another window meanwhile, that is the one that keeps it.
    """

    def __init__(self, previous: Focus, is_agents: Callable[[int, int], bool], pid: int) -> None:
        """``pid``: the app that the agent works in. If the window of the user belongs to it too, it matters which of its windows is in front."""
        self._previous, self._is_agents, self._pid, self._same_app = previous, is_agents, pid, previous[0] == pid
        self._window = ask(mac.app(previous[0]), "AXFocusedWindow")
        if self._same_app and self._window is not None and mac.number_of(self._window) != previous[1]:  # another agent's window has the keyboard just now
            self._window = next((w for w in ask(mac.app(previous[0]), "AXWindows", ()) if mac.number_of(w) == previous[1]), self._window)
        self._users_until = self._asked_at = 0.0
        self._holding, self._saying = False, threading.Lock()
        self._said = None  # what the program that holds the user's keys knows: their app, and whether a window of the agent has the keyboard right now
        self._tell(False, wait=True)
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._watch, name="focus guard", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._done.set()
        self._thread.join()
        held_keys.done(id(self))

    def _tell(self, taken: bool, wait: bool = False) -> None:
        with self._saying:
            if self._said != (now := (self._previous[0], taken or self._holding)):
                self._said = now
                held_keys.guard(id(self), *now, self._pid, wait=wait)

    @contextmanager
    def holding(self) -> Iterator[None]:
        """What the user types waits from now on, because a window of the agent needs one key itself."""
        self._holding = True
        self._tell(True, wait=True)
        time.sleep(0.02)  # the last key may still be on its way to the user's window
        try:
            yield
        finally:
            self._holding = False

    def _watch(self) -> None:
        while not self._done.wait(0.004):
            with mac.pool():
                self._look()

    def _look(self) -> None:
        clock = time.monotonic()
        if any(mac.hands()):  # a click or a shortcut says where the user wants to be, before they are there
            self._users_until = clock + 0.4
        pid = mac.front_app()
        if not pid or (pid == self._previous[0] and not self._same_app):
            self._tell(False)
            return
        window = _focused_window(pid)
        if (pid, window) == self._previous or (pid == self._previous[0] and not window):
            self._tell(False)
        elif clock < self._users_until or not (self._is_agents(pid, window) or whereabouts.is_agents((pid, window))):
            self._previous, self._window = (pid, window), ask(mac.app(pid), "AXFocusedWindow")
            whereabouts.users = self._previous
            self._tell(False)
        else:
            self._tell(True)
            if not self._holding and clock > self._asked_at + 0.03:  # it needs a moment
                self._asked_at = clock
                give_focus(self._previous[0], self._window)


def give_focus(pid: int, window: Any = None) -> None:
    if window is not None:
        mac.put(window, "AXMain", True)
        mac.do(window, "AXRaise")
    mac.put(mac.app(pid), "AXFrontmost", True)


class MacDesktop(Commands):
    available = True
    aliases = APP_ALIASES
    system = "mac"
    rooms = None
    note = ""

    def __init__(self) -> None:
        super().__init__()
        sys.setswitchinterval(0.001)  # so that the focus guard gets its turn quickly while other threads read windows
        mac.patience(1.5)
        self._launch_lock = threading.Lock()
        self._frames: dict[int, tuple[int, Any]] = {}  # number of a window -> its process and its accessible object
        self._silent: dict[int, float] = {}  # apps that did not answer, and until when nobody asks them again
        self._controls: dict[str, tuple[int, dict[int, tuple[Any, str, bool]]]] = {}
        self._wrote: dict[int, Any] = {}  # browser window: the field that text went into last

    # -- windows ----------------------------------------------------------
    def windows(self) -> list[Window]:
        with mac.pool():
            everything = {w["kCGWindowNumber"]: w for w in mac.window_list(everything=True)}
            order = {w["kCGWindowNumber"]: place for place, w in enumerate(mac.window_list())}
            for pid in {w["kCGWindowOwnerPID"] for w in everything.values()} - mac.own_family():
                self._ask_for_windows(pid)
            found = []
            for number in sorted(self._frames, key=lambda n: (order.get(n, len(order)), n)):
                if number not in everything:
                    self._frames.pop(number, None)
                    continue
                try:
                    found.append(self._window(number, everything[number]))
                except DesktopError:
                    continue
            return [w for w in found if w.title]

    def _ask_for_windows(self, pid: int) -> None:
        """The screen knows numbers and places, and only the app itself knows titles and contents."""
        if self._silent.get(pid, 0) > time.monotonic():
            return
        try:
            for frame in mac.get(mac.app(pid), "AXWindows") or ():
                if number := mac.number_of(frame):
                    self._frames[number] = (pid, frame)
        except Gone as exc:
            if str(mac.BUSY) in str(exc):
                self._silent[pid] = time.monotonic() + 5

    def _window(self, handle: int, listed: dict | None = None) -> Window:
        if listed is None:
            listed = next((w for w in mac.window_list(everything=True) if w["kCGWindowNumber"] == handle), None)
        pid, frame = self._frames.get(handle, (0, None))
        about = {}
        if listed and frame is not None:
            try:
                about = several(frame, ("AXRole", "AXSubrole", "AXTitle"))
            except Gone:
                pass
        if about.get("AXRole") != "AXWindow":
            raise DesktopError("That window is closed.")
        title, process = str(about["AXTitle"] or ""), _process_name(pid)
        if about["AXSubrole"] == "AXUnknown":
            title = ""  # a hint or a menu
        elif not title and about["AXSubrole"] == "AXStandardWindow":
            title = os.path.basename(mac.program(pid))  # System Settings does not name its window
        if _is_own(title, pid, process):
            raise DesktopError("Agents are not allowed to use the PaneChorus window.")
        return Window(handle, title, process, mac.box_of(listed))

    def _pid(self, handle: int) -> int:
        """0 if the window is gone, which another thread may have noticed just now."""
        return self._frames.get(handle, (0, None))[0]

    def user_window(self) -> int:
        """The window the user is working in right now, or 0 if they have not touched the computer for a while."""
        return _focus()[1] if mac.idle_ms() < 30_000 else 0

    def low_memory(self) -> bool:
        """True when starting more work could make the whole computer stall."""
        return mac.number("kern.memorystatus_vm_pressure_level") >= 4  # what macOS calls critical

    def idle_ms(self) -> int:
        return mac.idle_ms()

    # -- reading ----------------------------------------------------------
    def snapshot(self, handle: int, owner: str) -> Snapshot:
        with mac.pool():
            return self._look_at(handle, owner)

    def _look_at(self, handle: int, owner: str) -> Snapshot:
        window = self._window(handle)
        root = self._frames[handle][1]
        minimized = bool(ask(root, "AXMinimized", False))
        page, view = self._page(handle) if self._in_browser(window) else (None, None)
        found: list[tuple[Any, str, bool, Element]] = []
        stack: list[tuple[Any, str, bool, bool]] = [(root, "", False, False)]  # what, the name above it, whether it is in the page, and in a question
        visited, truncated, deadline = 0, False, time.monotonic() + 4
        above = below = False
        unseen = 0  # parts of the page since the last one that shows
        while stack:
            visited += 1
            if visited > (MAX_PAGE if page is not None else MAX_VISITED) or len(found) >= MAX_ELEMENTS * (3 if page is not None else 1) or time.monotonic() > deadline:
                truncated = True
                break
            ref, over, inside, question = stack.pop()
            try:
                about = several(ref, ABOUT)
            except Gone:  # it vanished while we were reading
                continue
            role, box = about["AXRole"] or "", _box(about)
            if role in SKIP:
                continue
            inside = inside or (page is not None and ref == page)
            question = question or role in ASKS
            element = self._read(ref, about, over, inside) if ref != root else None
            if element and page is not None and not inside and not question and element.type != "TabItem":
                element = None  # the page and questions of the browser, but not its many buttons
            if element:
                element.rect = box or window.rect
                shows = bool(box) and (minimized and not inside or _meets(box, view if inside and view else window.rect))
                if inside and view:
                    if box and not shows:
                        above, below = above or box[3] <= view[1] + 1, below or box[1] >= view[3] - 1
                    elif shows:
                        above, unseen = above or unseen >= NO_PLACE, 0
                    else:
                        unseen += 1
                if shows:
                    found.append((ref, role, about["AXSubrole"] == SECRET, element))
                if element.type == "ListItem":
                    continue  # its texts are in its name
            stack.extend((child, element.name if element else over, inside, question) for child in reversed(about["AXChildren"] or ()))
        below = below or unseen >= NO_PLACE
        if page is not None:
            found = on_lines(found, lambda item: item[3])
        elif not any(e.type == "ListItem" and "." in e.name for *_, e in found):  # in a list of files, the menus only distract
            found += self._menus(handle, window, MAX_ELEMENTS - len(found))
        truncated |= len(found) > MAX_ELEMENTS
        found = found[:MAX_ELEMENTS]
        for number, item in enumerate(found, 1):
            item[3].index = number
        self._controls[owner] = (handle, {e.index: (ref, role, secret) for ref, role, secret, e in found})
        return Snapshot(window, [item[3] for item in found], truncated, above, below)

    def _read(self, ref: Any, about: dict, over: str, inside: bool) -> Element | None:
        role, part, value = about["AXRole"], about["AXSubrole"] or "", about["AXValue"]
        kind = KINDS.get(role)
        if role == "AXImage" and about["AXTitle"] and not inside:
            kind = "ListItem"  # a file in the Finder
        if not kind:
            return None
        words = value if isinstance(value, str) else ""
        name = str(about["AXTitle"] or about["AXDescription"] or "")
        if kind in ("ListItem",):
            name = name or _texts(ref)
            kind = "TreeItem" if part == "AXOutlineRow" else kind
            if role == "AXCell" and not name:
                return None
        elif kind == "Edit":
            if part == SECRET:
                words = ""
            elif not mac.can_put(ref, "AXValue"):
                kind, name, words = "Text", words.strip(), ""
            name = name or str(about["AXPlaceholderValue"] or "") or ("Text Editor" if kind == "Edit" and not inside else "")
        elif kind == "Text":
            name, words = (words or name).strip(), ""
            if not name or name == over or (inside and name in over):
                return None  # the label inside a button
        elif kind == "CheckBox":
            words = "checked" if value else "not checked"
        elif kind == "RadioButton":
            kind = "TabItem" if part == "AXTabButton" else kind
            words = "chosen" if value else ""
        elif kind == "Button":
            name, words = name or WINDOW_BUTTONS.get(part, "") or str(ask(ref, "AXHelp", "")), ""
        name = " ".join(name.translate(DIRECTION).split())
        if not name and kind != "Edit":
            return None
        return Element(0, kind, name[:400 if inside and kind == "Text" else 120], words.translate(DIRECTION)[:MAX_TEXT], about["AXEnabled"] is not False)

    def _menus(self, handle: int, window: Window, most: int) -> list[tuple[Any, str, bool, Element]]:
        """The entries of the menus of this app. They work without opening them, and without the user's keyboard."""
        pid, frame = self._frames[handle]
        others = [n for n, (owner, _) in self._frames.items() if owner == pid and n != handle]
        if most <= 0 or (others and not ask(frame, "AXMain", False)):
            return []  # an entry works on the window of the app that is in front, and that is another one
        bar, found = ask(mac.app(pid), "AXMenuBar"), []
        for menu in mac.children(bar)[2:] if bar is not None else ():  # not the ones of the Mac and of the app itself
            above = str(ask(menu, "AXTitle", ""))
            for entry in (e for part in mac.children(menu) for e in mac.children(part)):
                try:
                    about = several(entry, ("AXTitle", "AXEnabled", "AXChildren"))
                except Gone:
                    continue
                if about["AXTitle"] and about["AXEnabled"] and not about["AXChildren"]:
                    found.append((entry, "AXMenuItem", False, Element(0, "MenuItem", f"{above} > {about['AXTitle']}"[:120], "", True, window.rect)))
                if len(found) >= most:
                    return found
        return found

    # -- web pages --------------------------------------------------------
    @staticmethod
    def _in_browser(window: Window) -> bool:
        return window.process == "safari" or bool(CHROMIUM.search(window.process))

    def _page(self, handle: int) -> tuple[Any, tuple[int, int, int, int] | None]:
        """The web page in a browser window and the part of the screen that it shows in."""
        pid, frame = self._frames[handle]
        for wait in (0.2, 0.3, 0.6, 0.7, 0):
            level, pages = [frame], []
            for _ in range(16):
                below = []
                for ref in level[:300]:
                    try:
                        about = several(ref, ("AXRole", "AXPosition", "AXSize", "AXChildren"))
                    except Gone:
                        continue
                    if about["AXRole"] == "AXWebArea":
                        pages.append((_box(about) or (0, 0, 0, 0), ref))
                    elif about["AXRole"] not in SKIP:
                        below += about["AXChildren"] or ()
                level = below
            if pages:
                # The list under the address bar is a small page too.
                box, page = max(pages, key=lambda p: (p[0][2] - p[0][0]) * (p[0][3] - p[0][1]))
                around = ask(page, "AXParent")
                view = _box({n: ask(around, n) for n in ("AXPosition", "AXSize")}) if around is not None and ask(around, "AXRole") == "AXScrollArea" else None
                return page, _shared(view or box, mac.box_of(self._listed(handle)))
            self._ask_for_page(handle)
            if wait == 0.3:
                self._nudge(handle)
            time.sleep(wait)
        return None, None

    def _nudge(self, handle: int) -> None:
        """A minimized Chrome leaves out a page that it went to meanwhile, until the size of the window changes. Nobody sees that."""
        frame = self._frames[handle][1]
        if self._window(handle).process == "safari" or not ask(frame, "AXMinimized", False) or (size := ask(frame, "AXSize")) is None:
            return
        mac.resize(frame, size.width - 7, size.height)
        time.sleep(0.1)
        mac.resize(frame, size.width, size.height)

    def _ask_for_page(self, handle: int) -> None:
        """Chromium only says what is on a page after somebody asked for it."""
        for name in ("AXManualAccessibility", "AXEnhancedUserInterface"):
            mac.put(mac.app(self._pid(handle)), name, True)

    @staticmethod
    def _listed(handle: int) -> dict:
        found = next((w for w in mac.window_list(everything=True) if w["kCGWindowNumber"] == handle), None)
        if not found:
            raise DesktopError("That window is closed.")
        return found

    def _whole_page(self, page: Any) -> list[tuple[Any, str, tuple[int, int, int, int] | None]]:
        """Everything on a web page, also what does not show: what, its text and its place, if it has one."""
        found, stack, deadline = [], [page], time.monotonic() + 4
        while stack and time.monotonic() < deadline:
            ref = stack.pop()
            try:
                about = several(ref, ("AXTitle", "AXDescription", "AXValue", "AXPosition", "AXSize", "AXChildren"))
            except Gone:
                continue
            words = next((v for v in (about["AXTitle"], about["AXDescription"], about["AXValue"]) if isinstance(v, str) and v.strip()), "")
            if ref != page and words:
                found.append((ref, " ".join(words.split()), _box(about)))
            stack.extend(reversed(about["AXChildren"] or ()))
        return found

    def scroll(self, handle: int, where: str, words: str = "") -> str:
        """Move a web page inside its window. The user's mouse wheel and focus are not used."""
        window = self._window(handle)
        page, view = self._page(handle) if self._in_browser(window) else (None, None)
        if page is None or not view:
            raise DesktopError("Only web pages can be scrolled.")
        top, bottom, high = view[1], view[3], view[3] - view[1]
        whole = [p for p in self._whole_page(page) if not p[2] or p[2][3] - p[2][1] < high]  # not what surrounds everything
        parts = with_places(whole, view)
        if words:
            wanted = " ".join(words.lower().split())
            fits = [p for p in parts if wanted in p[1].lower()]
            if not fits:
                raise DesktopError(f"{words!r} is not on this page.")
            goal = min((p for p in fits if p[2][1] >= bottom - 1), key=lambda p: (p[2][1], len(p[1])), default=min(fits, key=lambda p: (p[2][1], len(p[1]))))
        elif where in ("down", "bottom"):
            under = [p for p in parts if p[2][3] > bottom + 1]
            if not under:
                return "This is already the end of the page."
            # A Mac only scrolls as far as needed, so what is one page further down comes to the lower edge.
            goal = max((p for p in under if p[2][3] <= bottom + high * 0.95), key=lambda p: p[2][3], default=min(under, key=lambda p: p[2][3])) if where == "down" \
                else max(under, key=lambda p: p[2][3])
        else:
            over = [p for p in parts if p[2][1] < top - 1]
            if not over:
                return "This is already the start of the page."
            goal = min((p for p in over if p[2][1] >= top - high * 0.95), key=lambda p: p[2][1], default=max(over, key=lambda p: p[2][1])) if where == "up" \
                else min(over, key=lambda p: p[2][1])
        with self._user_keeps_focus(self._frames[handle][0], {handle}):
            mac.do(goal[0], "AXScrollToVisible")
            last = None
            for _ in range(20):
                time.sleep(0.06)
                now = ask(goal[0], "AXPosition")
                if now is not None and now == last:
                    break
                last = now
        return f"Went to {goal[1][:80]!r}." if words else f"Scrolled {'to the ' if where in ('top', 'bottom') else ''}{where}."

    def _face(self, handle: int) -> tuple | None:
        """What changes when a window goes to another page. None while that page is loading."""
        try:
            page, _ = self._page(handle)
            if page is None or ask(page, "AXLoaded", True) is False or ask(page, "AXElementBusy", False):
                return None
            url, parts = str(ask(page, "AXURL", "")), len(mac.children(page))
            if not parts and not url.startswith("about:"):
                self._ask_for_page(handle)
                return None
            return url, ask(self._frames[handle][1], "AXTitle", ""), parts
        except (DesktopError, Gone, KeyError):
            return None

    def _loaded(self, handle: int, was: tuple | None = None, start: float = 0.0, patience: float = 8.0) -> None:
        """Wait until the page is there. A person would not click on a half empty page either.

        ``was`` is how the window looked before a step that may lead to another page, which gets ``start`` seconds to appear.
        """
        begun, calm, last = time.monotonic(), 0, None
        while (passed := time.monotonic() - begun) < patience and calm < 2:
            time.sleep(0.12)
            now = self._face(handle)
            calm, last = calm + 1 if now and now == last and (now != was or passed > start) else 0, now

    # -- opening ----------------------------------------------------------
    def open_app(self, name: str, folder: str = "", agents: frozenset[int] = frozenset()) -> Window:
        key = name.lower().strip()
        key = APP_ALIASES.get(key, key)
        if key not in APPS:
            raise DesktopError(f"'{name}' is not on the allowed app list: {', '.join(APPS)}.")
        bundle = _bundle(APPS[key])
        if not bundle:
            raise DesktopError(f"No app for '{key}' is installed. These would work: {', '.join(APPS[key])}.")
        if folder and key == "explorer":
            path = Path(os.path.expandvars(folder)).expanduser()
            if not path.is_dir():
                raise DesktopError(f"'{folder}' is not a folder.")
            return self._launch(bundle, agents, [str(path)])
        if key == "browser":
            return self._browse("about:blank", bundle, agents)
        return self._launch(bundle, agents, [], several_windows=key not in ("calculator", "settings"))

    def open_url(self, url: str, agents: frozenset[int] = frozenset(), window: int = 0) -> Window:
        """``window`` is a browser window of this agent, which then goes there instead of opening one more."""
        if not is_web_address(url):
            raise DesktopError("Only plain http(s) addresses can be opened.")
        if window and self._go_to(window, url):
            return self._window(window)
        bundle = _bundle(APPS["browser"])
        if not bundle:
            raise DesktopError("No browser is installed.")
        opened = self._browse(url, bundle, agents)
        self._loaded(opened.handle, None, 5.0)
        return self._window(opened.handle)

    def _browse(self, url: str, bundle: str, agents: frozenset[int]) -> Window:
        if not CHROMIUM.search(os.path.basename(bundle).lower().removesuffix(".app")):
            opened = self._launch(bundle, agents, [], several_windows=True)
            if url != "about:blank" and not self._go_to(opened.handle, url):
                raise DesktopError("The browser did not go to that address.")
            return opened
        return self._launch(bundle, agents, ["--new-window", *WHILE_COVERED, "--no-first-run", "--no-default-browser-check", url], program=True)

    def _launch(self, bundle: str, agents: frozenset[int], what: list[str], several_windows: bool = False, program: bool = False) -> Window:
        """``what``: files to open, or with ``program`` words for the command line, which also reach a browser that runs already."""
        with self._launch_lock:  # so two agents never confuse each other's new window
            before = {w.handle for w in self.windows()}
            pid, late, asked, awake, again = mac.running(bundle), False, 0.0, 0.0, 3

            def of_app(pid: int) -> bool:
                return mac.belongs(mac.program(pid), bundle)

            def is_agents(front: int, window: int) -> bool:
                return window not in before and of_app(front)

            guard = self._user_keeps_focus(pid, set(), 0.3, is_agents)
            guard.__enter__()
            try:
                if program:
                    command = [f"{bundle}/Contents/MacOS/{Path(bundle).stem}", *what]
                    begin = lambda: subprocess.Popen(command, env=_clean_env(), cwd=str(Path.home()), start_new_session=True,  # noqa: E731
                                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    started = begin()
                elif not pid or what or not several_windows:
                    # -g: it opens behind the user's windows
                    subprocess.run(["/usr/bin/open", "-g", "-a", bundle, *what], env=_clean_env(), capture_output=True, timeout=20)
                deadline = time.monotonic() + PATIENCE
                begun = time.monotonic()
                while time.monotonic() < deadline:
                    fresh = [w for w in self.windows() if w.handle not in before and of_app(self._pid(w.handle))]
                    ready = [w for w in fresh if self._is_ready(w.handle)]
                    if ready:
                        return ready[0]
                    if program and started.poll() is not None and not mac.running(bundle) and again:
                        time.sleep(1)  # Chrome quits instead of starting when it has just put an update of itself in place
                        started, again = begin(), again - 1
                    # An app that runs already, or that starts with a list of files, gets one more window from its menu.
                    # One that has just started mostly opens a window by itself, so it gets the time for that once its menu is there.
                    clock = time.monotonic()
                    coming = clock < begun + 10 and any(not self._only_asks(w.handle) for w in fresh)
                    if several_windows and not coming and clock > max(asked + 6, awake + (0 if pid else 3)) and (now := mac.running(bundle)) and (entry := self._new_entry(now)) is not None:
                        if not pid and not awake:
                            awake = clock
                        elif mac.do(entry, "AXPress") in (0, mac.BUSY):
                            asked = time.monotonic()
                    time.sleep(0.12)
                late = True
            finally:
                if program:
                    threading.Thread(target=started.wait, daemon=True).start()  # or it stays behind as a zombie
                if late:
                    # It may still come, and then it must not take the keyboard either.
                    came = lambda: any(w.handle not in before and of_app(self._pid(w.handle)) for w in self.windows())  # noqa: E731
                    threading.Thread(target=keep_guard, args=(guard, came), name="late window", daemon=True).start()
                else:
                    guard.__exit__(None, None, None)
            same = [w for w in self.windows() if of_app(self._pid(w.handle))]
            users = 0 if self.user_window() in agents else self.user_window()
            if same and all(w.handle == users for w in same):
                raise DesktopError("That app only has one window and the user is working in it.")
            if window := next((w for w in same if w.handle != users), None):
                return window
        raise DesktopError("The app did not open a window in time.")

    def _is_ready(self, handle: int) -> bool:
        """The window is there a moment before its contents are, and it is not one that only asks which file to open."""
        frame = self._frames[handle][1]
        try:
            placed = any(mac.box_of(self._listed(handle)))
        except DesktopError:  # closed again
            return False
        return placed and bool(mac.children(frame)) and not self._only_asks(handle)

    def _only_asks(self, handle: int) -> bool:
        frame = self._frames[handle][1]
        return ask(frame, "AXSubrole") == "AXDialog" or ask(frame, "AXIdentifier") == "open-panel"

    @staticmethod
    def _new_entry(pid: int) -> Any:
        """The entry of the menu that belongs to Command+N, whatever language it is in. None while the app has no menu yet."""
        bar = ask(mac.app(pid), "AXMenuBar")
        for menu in mac.children(bar)[2:5] if bar is not None else ():
            for entry in (e for part in mac.children(menu) for e in mac.children(part)):
                if ask(entry, "AXMenuItemCmdChar") == "N" and ask(entry, "AXMenuItemCmdModifiers") == 0:
                    return entry
        return None

    @contextmanager
    def _user_keeps_focus(self, pid: int, windows: set[int], linger: float = 0.0, is_agents: Callable[[int, int], bool] | None = None) -> Iterator[_FocusGuard | None]:
        """While an agent works in these windows of the app ``pid``, hand the keyboard straight back whenever one of them takes it."""
        previous = _focus()
        known = set(self._frames)
        mine = is_agents or (lambda front, window: front == pid and (window in windows or window not in known))
        me = object()
        users = whereabouts.begin(me, previous, lambda window: mine(*window)) if previous[0] else None
        if not users:
            yield None  # the user is not in a window of their own
            return
        guard = _FocusGuard(users, mine, pid)
        try:
            yield guard
            time.sleep(linger)  # dialogs can open a moment later
        finally:
            guard.close()
            whereabouts.end(me)

    # -- acting -----------------------------------------------------------
    def _control(self, owner: str, index: int) -> tuple[int, Any, str, bool]:
        handle, controls = self._controls.get(owner, (0, {}))
        if index not in controls:
            raise DesktopError(f"There is no element {index} on the current screen.")
        self._window(handle)  # still open, still not PaneChorus
        ref, role, secret = controls[index]
        try:
            about = several(ref, ("AXRole", "AXEnabled"))
        except Gone as exc:
            raise DesktopError(f"Element {index} is gone.") from exc
        if about["AXRole"] != role:
            raise DesktopError(f"Element {index} is gone.")
        if about["AXEnabled"] is False:
            raise DesktopError(f"Element {index} is disabled.")
        return handle, ref, role, secret

    def click(self, owner: str, index: int, real_mouse: bool, override_px: int, borrow: bool = False) -> str:
        handle, ref, role, _ = self._control(owner, index)
        if real_mouse and role != "AXMenuItem":
            self._real_click(handle, ref, override_px, restore=False)
            return "Clicked with the real mouse pointer."
        if role in OPENS_MENU and not borrow:
            raise NeedsInput("Opening this menu takes the keyboard for a moment.")
        pid = self._frames[handle][0]
        browser = self.types_quietly(handle)
        was = self._face(handle) if browser else None
        with self._user_keeps_focus(pid, {handle}, linger=0.3):
            if role not in OPENS_MENU and self._quiet_click(ref, role):
                if browser:
                    self._loaded(handle, was, 2.0 if role == "AXLink" else 0.4)
                return "Clicked through the accessibility service (your mouse was not used)."
        if not borrow:
            raise NeedsInput("This can only be clicked with your real mouse.")
        self._real_click(handle, ref, override_px, restore=True)
        return "Clicked with the real mouse pointer."

    @staticmethod
    def _quiet_click(ref: Any, role: str) -> bool:
        if role in ("AXRow", "AXCell") and mac.can_put(ref, "AXSelected") and mac.put(ref, "AXSelected", True):
            return True
        known = mac.actions(ref)
        action = next((a for a in PRESSES if a in known), None)
        # An app that shows a question now only answers when that is closed.
        return bool(action) and mac.do(ref, action) in (0, mac.BUSY)

    def _real_click(self, handle: int, ref: Any, override_px: int, restore: bool) -> None:
        box = _box({n: ask(ref, n) for n in ("AXPosition", "AXSize")})
        if not box:
            raise DesktopError("That element is not visible.")
        x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
        self._wait_until_user_idle()
        previous, start = _focus(), mac.pointer()
        window = ask(mac.app(previous[0]), "AXFocusedWindow") if previous[0] else None
        self._bring_to_front(handle)
        # About a second, so the user can see where the pointer is going and take it back.
        for step in range(1, GLIDE_STEPS + 1):
            part = step / GLIDE_STEPS
            want = (round(start[0] + (x - start[0]) * part), round(start[1] + (y - start[1]) * part))
            mac.move(*want)
            time.sleep(0.02)
            now = mac.pointer()
            if abs(now[0] - want[0]) + abs(now[1] - want[1]) >= override_px:
                raise PointerOverride("You moved the mouse, so the agent stopped using it.")
        covered = self._at(x, y) != handle
        if not covered:
            mac.press_mouse(x, y)
            time.sleep(0.2)
        if restore:
            mac.move(*start)
            if previous[1] != handle:
                give_focus(previous[0], window)
        if covered:
            raise DesktopError("Another window is covering that element.")

    @staticmethod
    def _at(x: int, y: int) -> int:
        """The app's window that a click would go to, or 0 for anything else, such as a panel or our own approval card."""
        import Quartz

        from ..overlay_mac import LEVEL

        for window in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0) or ():
            left, top, right, bottom = mac.box_of(window)
            layer = window["kCGWindowLayer"]
            if left <= x < right and top <= y < bottom and layer not in (LEVEL, 20) and layer < 2**30:  # the cursors of agents, the Dock and the mouse
                return window["kCGWindowNumber"] if layer == 0 else 0
        return 0

    def write_text(self, owner: str, index: int, text: str, borrow: bool = False, after: str | None = None) -> str:
        handle, ref, _, secret = self._control(owner, index)
        if secret:
            raise DesktopError("Agents are not allowed to fill in password fields.")
        wanted = _normal(text)
        if after is not None and _normal(str(ask(ref, "AXValue", ""))) != _normal(after):
            raise DesktopError("Somebody else wrote there at the same moment. Look again before you write.")
        with self._user_keeps_focus(self._frames[handle][0], {handle}):
            browser = self.types_quietly(handle)
            if self._type_there(handle, ref, wanted) if browser else mac.put(ref, "AXValue", wanted) and self._holds(ref, wanted):
                if browser:
                    self._wrote[handle] = ref  # Enter means this field
                return f"Wrote {len(text)} characters without using your keyboard, and read them back to check."
        if not borrow:
            raise NeedsInput("This field only accepts text from your real keyboard.")
        self._wait_until_user_idle()
        previous = _focus()
        window = ask(mac.app(previous[0]), "AXFocusedWindow") if previous[0] else None
        self._bring_to_front(handle)
        mac.put(ref, "AXFocused", True)
        mac.keys(["cmd", "a"])
        mac.type_text(wanted) if wanted else mac.keys(["backspace"])
        time.sleep(0.2)
        if previous[1] != handle:
            give_focus(previous[0], window)
        if self._holds(ref, wanted):
            return f"Wrote {len(text)} characters typed with the real keyboard, and read them back to check."
        raise DesktopError("The text could not be written there. Try another element.")

    @staticmethod
    def _holds(ref: Any, wanted: str) -> bool:
        for _ in range(10):
            if _normal(str(ask(ref, "AXValue", ""))) == wanted:
                return True
            time.sleep(0.05)
        return False

    # -- keys that only one window gets -----------------------------------
    def types_quietly(self, handle: int) -> bool:
        """Whether this window takes keys that only it gets, while the user goes on typing elsewhere."""
        try:
            return self._in_browser(self._window(handle))
        except DesktopError:
            return False

    @contextmanager
    def _with_keys(self, handle: int) -> Iterator[tuple[int, Callable[[], Any]]]:
        """To give keys to this window only. Gives its app, and what to do that in: a moment in which the keys of the user wait."""
        pid = self._frames[handle][0]
        with self._user_keeps_focus(pid, {handle}, linger=0.1) as guard:
            @contextmanager
            def moment() -> Iterator[None]:
                with guard.holding() if guard else nullcontext():
                    mac.tell_focus(pid, handle, True)
                    time.sleep(0.05)
                    try:
                        yield
                    finally:  # before the keys of the user go on, or the first of them come here too
                        time.sleep(0.03)
                        if mac.front_app() != pid:
                            mac.tell_focus(pid, handle, False)
                            time.sleep(0.02)

            yield pid, moment

    def _type_there(self, handle: int, ref: Any, wanted: str) -> bool:
        """Into a field of a web page: as a whole, which Safari only takes in the field that has the focus, or else with keys that only this window gets."""
        frame = self._frames[handle][1]
        with self._stays_minimized(handle):
            if ask(frame, "AXMinimized", False) and self._window(handle).process == "safari":
                # Here it takes the text without the focus, which would bring the window up.
                with self._with_keys(handle) as (_, moment):
                    with moment():
                        written = mac.put(ref, "AXValue", wanted)
                    if written and self._holds(ref, wanted):
                        return True
            return self._type_into(handle, ref, wanted)

    @contextmanager
    def _stays_minimized(self, handle: int) -> Iterator[None]:
        """Safari brings a minimized window back for a field that gets the focus."""
        frame = self._frames[handle][1]
        minimized = ask(frame, "AXMinimized", False)
        try:
            yield
        finally:
            if minimized and not ask(frame, "AXMinimized", False):
                mac.put(frame, "AXMinimized", True)

    @contextmanager
    def _aside(self, handle: int) -> Iterator[None]:
        """A minimized window takes no keys. So for a moment it comes up in the corner of the screen, where little of it shows, and goes down again."""
        frame = self._frames[handle][1]
        if not ask(frame, "AXMinimized", False):
            yield
            return
        place = ask(frame, "AXPosition")
        mac.move_to(frame, 9000, 9000)
        mac.put(frame, "AXMinimized", False)
        try:
            for _ in range(20):
                time.sleep(0.1)
                if any(w["kCGWindowNumber"] == handle for w in mac.window_list()):
                    break
            time.sleep(0.4)  # it is still on its way out of the Dock
            yield
        finally:
            mac.put(frame, "AXMinimized", True)
            time.sleep(0.6)
            if place is not None:
                mac.move_to(frame, place.x, place.y)

    def _type_into(self, handle: int, ref: Any, wanted: str) -> bool:
        with self._with_keys(handle) as (pid, moment):
            for _ in range(3):  # the browser can lose the focus meanwhile, because the user gets it back
                with moment():
                    for _ in range(5):
                        # Again each time: a minimized Chrome only says what has changed when it is told to do the next thing.
                        mac.put(ref, "AXFocused", True)
                        time.sleep(0.05)
                        if focused := ask(ref, "AXFocused", False):
                            break
                    written = focused and mac.put(ref, "AXValue", wanted)
                if not focused:
                    continue
                if written:
                    for _ in range(2):
                        if self._holds(ref, wanted):
                            return True
                        mac.put(ref, "AXFocused", True)
                with moment():
                    mac.keys(["cmd", "a"], pid)
                    mac.type_text(wanted, pid) if wanted else mac.keys(["backspace"], pid)
                if self._holds(ref, wanted):
                    return True
            return False

    def _enter(self, handle: int, ref: Any) -> bool:
        """In a field that only looks for something, the button right after it does the same as Enter, and needs no keys. True if it went to another page."""
        was, (page, _) = self._face(handle), self._page(handle)
        try:
            name = next((str(v) for v in several(ref, ("AXTitle", "AXDescription", "AXPlaceholderValue")).values() if v), "")
        except Gone:  # it was on a page before this one
            return False
        if page is None or not is_search(name):
            return False
        stack, after, left = [page], False, 8
        while stack and left:
            control = stack.pop()
            if after:
                left -= 1
                called = ask(control, "AXTitle") or ask(control, "AXDescription") or ""
                if ask(control, "AXRole") == "AXButton" and is_search_button(str(called)) and mac.do(control, "AXPress") in (0, mac.BUSY):
                    self._loaded(handle, was, 2.5)
                    return self._face(handle) != was
            after = after or control == ref
            stack.extend(reversed(mac.children(control)))
        return False

    def _go(self, handle: int, back: bool) -> bool:
        """Press the button of the browser itself that leads back or forward. False if there is none to press."""
        safari, wanted = self._window(handle).process == "safari", "BackButton" if back else "ForwardButton"
        level = [self._frames[handle][1]]
        for _ in range(16):
            below = []
            for ref in level[:300]:
                role, button = ask(ref, "AXRole"), None
                if safari and ask(ref, "AXIdentifier") == wanted:
                    button = ref
                elif role == "AXToolbar" and not safari:
                    # Back and Forward come first in the toolbar with the address. The address has a group of its own, with other buttons in it.
                    parts = [(part, ask(part, "AXRole")) for part in mac.children(ref)]
                    buttons = [part for part, kind in parts if kind == "AXButton"]
                    if len(buttons) > 1 and any(kind == "AXTextField" or any(ask(p, "AXRole") == "AXTextField" for p in mac.children(part)) for part, kind in parts if kind in ("AXTextField", "AXGroup")):
                        button = buttons[0 if back else 1]
                if button is not None and ask(button, "AXEnabled", True):
                    was = self._face(handle)
                    if mac.do(button, "AXPress") in (0, mac.BUSY):
                        self._loaded(handle, was, 2.5)
                        return True  # also if nothing shows yet, because going back twice would be wrong
                    return False
                if role != "AXWebArea" and role not in SKIP:
                    below += mac.children(ref)
            level = below
        return False

    def _address_bar(self, handle: int) -> Any:
        level = [self._frames[handle][1]]
        for _ in range(16):
            if found := next((ref for ref in level if ask(ref, "AXRole") == "AXTextField"), None):
                return found
            level = [part for ref in level if ask(ref, "AXRole") not in ("AXWebArea", *SKIP) for part in mac.children(ref)][:300]
        return None

    def _go_to(self, handle: int, url: str) -> bool:
        """Put an address into the address bar of this window as a whole, so no key of the user can come between. True if it went there."""
        if not self.types_quietly(handle) or (bar := self._address_bar(handle)) is None:
            return False
        pid, safari, went = self._frames[handle][0], self._window(handle).process == "safari", False
        with self._user_keeps_focus(pid, {handle}, linger=0.1) as guard, nullcontext() if safari else self._aside(handle):
            for _ in range(3):
                was = self._face(handle)
                if not safari:
                    mac.put(bar, "AXValue", url)
                    if not self._holds(bar, url):
                        continue
                with guard.holding() if guard else nullcontext():
                    mac.put(bar, "AXFocused", True)
                    if safari:  # it only takes the text while the bar has the focus, and needs no key at all
                        time.sleep(0.05)
                        there = mac.put(bar, "AXValue", url) and self._holds(bar, url) and mac.do(bar, "AXConfirm") in (0, mac.BUSY)
                    else:
                        mac.tell_focus(pid, handle, True)
                        time.sleep(0.03)
                        if there := ask(bar, "AXValue") == url:
                            mac.keys(["enter"], pid)
                            time.sleep(0.03)
                        if mac.front_app() != pid:
                            mac.tell_focus(pid, handle, False)
                if not there:
                    continue
                self._loaded(handle, was, 3.0)
                now = self._face(handle)
                if was is None and now and urlsplit(now[0]).netloc != urlsplit(url).netloc:
                    went = True  # or a page from last time, which Safari was still opening. Then it goes on to the address now.
                elif now is None or now != was or now[0].rstrip("/") == url.rstrip("/"):
                    return True
        return went

    def press_keys(self, handle: int, keys: str, borrow: bool = False) -> str:
        self._window(handle)
        parts = [part.strip().lower() for part in keys.split("+") if part.strip()]
        if not parts:
            raise DesktopError("No keys were given.")
        for part in parts:
            if part not in KEYS and not (len(part) == 1 and part.isalnum()):
                raise DesktopError(f"Unknown key '{part}'. Use forms such as cmd+s or enter.")
        names = [KEYS.get(part, part) for part in parts]
        try:
            if self.types_quietly(handle):
                turn, wrote = names in (["alt", "left"], ["alt", "right"]), self._wrote.pop(handle, None) if names == ["enter"] else None
                if turn or wrote is not None:
                    with self._user_keeps_focus(self._frames[handle][0], {handle}, linger=0.1):
                        if self._go(handle, names[1] == "left") if turn else self._enter(handle, wrote):
                            return f"Pressed {keys} in that window, without using your keyboard."
                if turn:
                    names = ["cmd", "[" if names[1] == "left" else "]"]  # back and forward are other keys here
                was = self._face(handle)
                with self._with_keys(handle) as (pid, moment), self._aside(handle):
                    with moment():
                        if wrote is not None and not ask(wrote, "AXFocused", False):  # it was written without the focus
                            mac.put(wrote, "AXFocused", True)
                            time.sleep(0.05)
                        mac.keys(names, pid)
                    self._loaded(handle, was, 2.5 if names[-1] in ("enter", "[", "]") else 0.2)
                return f"Pressed {keys} in that window, without using your keyboard."
            if not borrow:
                raise NeedsInput("Pressing keys needs your real keyboard.")
            self._wait_until_user_idle()
            previous = _focus()
            window = ask(mac.app(previous[0]), "AXFocusedWindow") if previous[0] else None
            self._bring_to_front(handle)
            mac.keys(names)
        except Gone as exc:
            raise DesktopError(str(exc)) from exc
        time.sleep(0.4)
        if previous[1] != handle and mac.front_app() == self._frames[handle][0]:
            give_focus(previous[0], window)
        return f"Pressed {keys} in that window."

    def _wait_until_user_idle(self, idle_ms: int = 800, limit: float = 3.0) -> None:
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if mac.idle_ms() >= idle_ms:
                return
            time.sleep(0.1)
        raise DesktopError("You are using the mouse or keyboard, so the agent did not take it.")

    def _bring_to_front(self, handle: int) -> None:
        pid, frame = self._frames[handle]
        if ask(frame, "AXMinimized", False):
            mac.put(frame, "AXMinimized", False)
        for _ in range(8):
            if _focus() == (pid, handle):
                return
            give_focus(pid, frame)
            time.sleep(0.15)
        raise DesktopError("The Mac did not allow that window to come to the front.")

    # -- pictures ---------------------------------------------------------
    def screenshot(self, handle: int | None = None, max_width: int = 1280) -> bytes:
        import mss
        import Quartz
        from PIL import Image

        if not Quartz.CGPreflightScreenCaptureAccess():
            Quartz.CGRequestScreenCaptureAccess()  # shows the user where to allow it
            raise DesktopError("Live pictures are off. Allow PaneChorus in System Settings > Privacy & Security > Screen & System Audio Recording, and start it again.")
        with mss.MSS() as grabber:
            area = grabber.monitors[1]
            if handle:
                box = self._window(handle).rect
                left, top = max(box[0], area["left"]), max(box[1], area["top"])
                right, bottom = min(box[2], area["left"] + area["width"]), min(box[3], area["top"] + area["height"])
                if right - left < 10 or bottom - top < 10 or handle not in {w["kCGWindowNumber"] for w in mac.window_list()}:
                    raise DesktopError("That window is not visible.")
                area = {"left": left, "top": top, "width": right - left, "height": bottom - top}
            shot = grabber.grab(area)
        image = Image.frombytes("RGB", shot.size, shot.rgb)
        if image.width > max_width:
            image = image.resize((max_width, round(image.height * max_width / image.width)))
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=72)
        return buffer.getvalue()


def _box(about: dict) -> tuple[int, int, int, int] | None:
    """Where something is, or None if it takes no room."""
    place, size = about.get("AXPosition"), about.get("AXSize")
    if place is None or size is None or size.width < 1 or size.height < 1:
        return None
    return round(place.x), round(place.y), round(place.x + size.width), round(place.y + size.height)


def _meets(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[2] - 1 and a[2] > b[0] + 1 and a[1] < b[3] - 1 and a[3] > b[1] + 1


def _shared(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def _texts(row: Any, most: int = 12) -> str:
    """What a row of a list says."""
    words, stack = [], [row]
    while stack and most:
        ref, most = stack.pop(), most - 1
        try:
            about = several(ref, ("AXRole", "AXTitle", "AXValue", "AXDescription", "AXChildren"))
        except Gone:
            continue
        said = next((v for v in (about["AXTitle"], about["AXValue"], about["AXDescription"]) if isinstance(v, str) and v.strip()), "")
        if said and about["AXRole"] != "AXImage" and said not in words:
            words.append(said)
        stack.extend(reversed(about["AXChildren"] or ()))
    return ", ".join(words)
