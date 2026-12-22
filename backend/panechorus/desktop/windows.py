"""Real Windows control through UI Automation, with real input only as a fallback.

UI Automation methods must run on one COM-initialised thread; the engine
guarantees that. That single thread is also the input lock: two agents can
never type or click at the same instant.

The user works on the same screen, so background work must never take their
focus, mouse or keyboard. Where only real input works, ``NeedsInput`` is raised
and the engine asks the user first.
"""

from __future__ import annotations

import base64
import ctypes
import io
import os
import platform
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from typing import Callable, Iterator

import mss

# Threads share what the accessibility service gives them. Windows only allows that in this mode, which it also asks programs like this one to use.
# In the usual one, two agents in one window sometimes got "The parameter is incorrect" until the window closed.
sys.coinit_flags = 0
import comtypes.client  # noqa: E402
import uiautomation as auto  # noqa: E402
import winreg
from PIL import Image

from ..safety import BROWSERS, TERMINALS, is_search, is_search_button
from . import DesktopError, Element, NeedsInput, NotAnswering, PointerOverride, Snapshot, Window, is_web_address, keep_guard, whereabouts
from .pages import on_lines
from .rooms import Rooms

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

user32.GetForegroundWindow.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p,  # a text or a number
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t),
]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

CREATE_NO_WINDOW = 0x08000000
WM_SETTEXT = 0x000C
EM_SETSEL, EM_REPLACESEL = 0x00B1, 0x00C2
GA_ROOT = 2
GLIDE_STEPS = 45
MAX_ELEMENTS = 90
MAX_VISITED = 1500
OWN_TITLE = "PaneChorus"

# name -> (command, process names its window can belong to)
APPS: dict[str, tuple[list[str], set[str]]] = {
    "notepad": (["notepad.exe"], {"notepad.exe"}),
    "calculator": (["calc.exe"], {"calculatorapp.exe", "win32calc.exe", "calc.exe"}),
    "paint": (["mspaint.exe"], {"mspaint.exe"}),
    "wordpad": (["write.exe"], {"wordpad.exe"}),
    "explorer": (["explorer.exe"], {"explorer.exe"}),
    "settings": (["ms-settings:"], {"systemsettings.exe"}),
    "browser": (["cmd.exe", "/c", "start", "", "msedge", "--new-window", "--no-first-run", "about:blank"], {"msedge.exe"}),
}
# A browser that other windows cover would stop drawing its page, and saying what is on it. Only counts for a browser that was not open yet.
WHILE_COVERED = ["--force-renderer-accessibility", "--disable-backgrounding-occluded-windows", "--disable-features=CalculateNativeWinOcclusion"]
NO_WELCOME = ["--no-first-run", "--no-default-browser-check"]  # a browser that was never used shows its welcome screen, and no other window until that is done
MAX_PAGE = 5000  # parts of a web page
WM_KEYDOWN, WM_KEYUP, WM_CHAR, VK_RETURN = 0x0100, 0x0101, 0x0102, 0x0D
WM_ACTIVATE, WM_SETFOCUS, WM_KILLFOCUS = 0x0006, 0x0007, 0x0008
ONE_WINDOW = {"settings"}  # starting these again only brings their window to the front
STORE_HOST = "applicationframehost.exe"  # Windows draws the frame of every Store app with this process
APP_ALIASES = {
    "notepad.exe": "notepad", "calc": "calculator", "calc.exe": "calculator", "mspaint": "paint",
    "file explorer": "explorer", "explorer.exe": "explorer", "windows settings": "settings",
    "edge": "browser", "msedge": "browser", "microsoft edge": "browser",
}

INTERESTING = {
    "EditControl": "Edit", "DocumentControl": "Document", "ButtonControl": "Button",
    "MenuItemControl": "MenuItem", "ListItemControl": "ListItem", "TabItemControl": "TabItem",
    "CheckBoxControl": "CheckBox", "ComboBoxControl": "ComboBox", "HyperlinkControl": "Hyperlink",
    "TreeItemControl": "TreeItem", "RadioButtonControl": "RadioButton", "SplitButtonControl": "Button",
    "DataItemControl": "ListItem", "TextControl": "Text",
}

KEYS = {
    "ctrl": "{Ctrl}", "control": "{Ctrl}", "shift": "{Shift}", "alt": "{Alt}", "win": "{Win}",
    "enter": "{Enter}", "return": "{Enter}", "tab": "{Tab}", "esc": "{Esc}", "escape": "{Esc}",
    "delete": "{Delete}", "del": "{Delete}", "backspace": "{Back}", "home": "{Home}", "end": "{End}",
    "pageup": "{PageUp}", "pagedown": "{PageDown}", "up": "{Up}", "down": "{Down}", "left": "{Left}",
    "right": "{Right}", "space": "{Space}", "insert": "{Insert}",
    **{f"f{n}": f"{{F{n}}}" for n in range(1, 13)},
}


PATIENCE = (12, 40)  # seconds for a new window: of an app that is open already, and of one that has to start first
CHROMIUM = {"msedge.exe", "chrome.exe", "brave.exe", "vivaldi.exe", "opera.exe"}


def _browser() -> str:
    """The program that the user has chosen for web pages, or else Edge. Agents cannot work quietly in Firefox yet, so it is only for a PC that has nothing else."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as key:
            chosen = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{chosen}\shell\open\command") as key:
            command = winreg.QueryValueEx(key, "")[0]
        path = command.split('"')[1] if command.startswith('"') else command.split(" ")[0]
        if os.path.basename(path).lower() in CHROMIUM and os.path.isfile(path):
            return path
    except (OSError, IndexError):
        pass
    for name in ("msedge.exe", "chrome.exe", "firefox.exe"):
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{name}") as key:
                    path = winreg.QueryValueEx(key, "")[0].strip('"')
                if os.path.isfile(path):
                    return path
            except OSError:
                continue
    raise DesktopError("No browser is installed.")


class _Memory(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + [
        (name, ctypes.c_uint64) for name in ("total", "available", "totalPage", "availablePage", "totalVirtual", "availableVirtual", "extended")
    ]


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def _process_name(handle: int) -> tuple[int, str]:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
    if not process:
        return pid.value, ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return pid.value, ""
        return pid.value, os.path.basename(buffer.value).lower()
    finally:
        kernel32.CloseHandle(process)


def _app_name(handle: int, process: str) -> str:
    """For a Store app, the app inside the shared frame. While it is minimized Windows takes it out, so remember it."""
    if process != STORE_HOST:
        return process
    inside: list[str] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def child(inner, _):
        name = _process_name(inner)[1]
        if name and name != STORE_HOST:
            inside.append(name)
        return not inside

    user32.EnumChildWindows(wintypes.HWND(handle), child, 0)
    if inside:
        _store_apps[handle] = inside[0]
    return _store_apps.get(handle, process)


_store_apps: dict[int, str] = {}


def _cloaked(handle: int) -> bool:
    """Windows has created the window but does not show it (yet)."""
    value = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(wintypes.HWND(handle), 14, ctypes.byref(value), 4)
    return bool(value.value)


def _child_windows(handle: int) -> list[int]:
    """Every window inside this one that is meant to be seen."""
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(child, _):
        if user32.IsWindowVisible(wintypes.HWND(child)):
            found.append(int(child))
        return True

    user32.EnumChildWindows(wintypes.HWND(handle), visit, 0)
    return found


def _title(handle: int) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(wintypes.HWND(handle), buffer, 512)
    return buffer.value


def _pid(handle: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(handle), ctypes.byref(pid))
    return pid.value


def _front() -> int:
    return int(user32.GetForegroundWindow() or 0)


def _give_focus_back(previous: int) -> None:
    """Make the user's window active again, without sending any key or mouse event."""
    user32.IsGUIThread(True)  # joining input queues needs a message queue on this thread
    me = kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(wintypes.HWND(_front()), None)
    joined = other and other != me and user32.AttachThreadInput(me, other, True)
    try:
        user32.SetForegroundWindow(wintypes.HWND(previous))
    finally:
        if joined:
            user32.AttachThreadInput(me, other, False)


@contextmanager
def _user_keeps_focus(is_agents: Callable[[int], bool], linger: float = 0.0) -> Iterator[None]:
    """While an agent works, hand focus straight back whenever one of its windows takes it, to the window that the user was in last."""
    me = object()
    if not whereabouts.begin(me, _front(), is_agents):
        yield  # the user is not in a window of their own
        return
    done, there, taken = threading.Event(), set(), [0.0]  # when an agent's window last took the focus

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        there.add(int(handle))
        return True

    user32.EnumWindows(visit, 0)

    def watch() -> None:
        while not done.is_set():
            now = _front()
            if now and whereabouts.is_agents(now):
                if is_agents(now):
                    taken[0] = time.monotonic()
                if user32.IsWindow(wintypes.HWND(whereabouts.users)):
                    _give_focus_back(whereabouts.users)
            elif now in there:  # the user went to another window of theirs. A new one may be the agent's that is still coming up
                whereabouts.users = now
            time.sleep(0.004)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield
        time.sleep(linger)  # dialogs can open a moment later
        limit = time.monotonic() + 2
        while time.monotonic() < min(limit, taken[0] + 0.3):  # one that took it just now often tries again, a browser up to four times
            time.sleep(0.02)
    finally:
        done.set()
        watcher.join()
        whereabouts.end(me)


def _is_own(title: str, pid: int, process: str) -> bool:
    # Agents must never see or click PaneChorus itself, or one could approve its own request.
    if pid == os.getpid() or title.startswith(OWN_TITLE):
        return True
    return process in TERMINALS and OWN_TITLE.lower() in title.lower()


def _cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


class _VirtualDesktops:
    """How Windows does it, see ``rooms.py``. Microsoft has no official way to do this from a program, so a new Windows can need a new pyvda."""

    def __init__(self, com: Callable[[], None]) -> None:
        self._com = com
        release = platform.release
        if "Server" in release():  # such as "2025Server", which pyvda takes for a Windows before 10
            platform.release = lambda: "10"
        try:
            self._module()  # it only looks when it is loaded
        finally:
            platform.release = release
        self._module().VirtualDesktop.current()  # fails here if this Windows is unknown

    def _module(self):
        self._com()
        import pyvda

        return pyvda

    def _desktop(self, desktop: str):
        return next((d for d in self._module().get_virtual_desktops() if str(d.id) == desktop), None)

    def here(self) -> str:
        return str(self._module().VirtualDesktop.current().id)

    def exists(self, desktop: str) -> bool:
        return self._desktop(desktop) is not None

    def add(self, name: str) -> str:
        made = self._module().VirtualDesktop.create()
        try:
            made.rename(name)
        except Exception:  # older Windows has no names for them
            pass
        return str(made.id)

    def remove(self, desktop: str) -> None:
        self._desktop(desktop).remove(self._module().VirtualDesktop.current())

    def go(self, desktop: str) -> None:
        there = self._desktop(desktop)
        if not there:
            raise DesktopError("That desktop is no longer there.")
        there.go()
        for _ in range(40):
            if self.here() == desktop:
                return
            time.sleep(0.05)
        raise DesktopError("Windows did not switch to that desktop.")

    def of(self, handle: int) -> str | None:
        try:
            return str(self._module().AppView(handle).desktop_id)
        except Exception:  # closed, or a kind of window that belongs to no desktop
            return None

    def move(self, handle: int, desktop: str) -> None:
        there = self._desktop(desktop)
        try:
            self._module().AppView(handle).move(there)
        except Exception as exc:
            raise DesktopError("Windows did not move the window to the other desktop.") from exc
        for _ in range(40):
            if self.of(handle) == desktop:
                return
            time.sleep(0.05)
        raise DesktopError("Windows did not move the window to the other desktop.")

    def everywhere(self, on: bool) -> None:
        for handle in _all_windows():
            if _title(handle).startswith(OWN_TITLE) and user32.IsWindowVisible(wintypes.HWND(handle)):
                try:
                    view = self._module().AppView(handle)
                    view.pin() if on else view.unpin()
                except Exception:  # not a window that can be on a desktop, such as a pointer
                    continue

    def used(self, desktop: str) -> bool:
        return any(user32.IsWindowVisible(wintypes.HWND(h)) and _title(h) and self.of(h) == desktop for h in _all_windows())


def _all_windows() -> list[int]:
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        found.append(int(handle))
        return True

    user32.EnumWindows(visit, 0)
    return found


_client_lock = threading.Lock()


def _leave_the_focus_alone() -> None:
    """Windows gives the focus to whatever a program is about to use, unless told not to. The user then lost up to four of a hundred letters.

    Only the newer kind of client can be told, and the library starts with the older one.
    """
    ours = auto.uiautomation._AutomationClient.instance()
    with _client_lock:
        if getattr(ours, "leaves_focus", False):
            return
        client = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=ours.UIAutomationCore.IUIAutomation2)
        client.AutoSetFocus = False
        ours.IUIAutomation, ours.ViewWalker, ours.leaves_focus = client, client.RawViewWalker, True


class WindowsDesktop:
    available = True
    aliases = APP_ALIASES
    system = "windows"
    note = ""

    def __init__(self) -> None:
        self._thread = threading.local()
        self._launch_lock = threading.Lock()
        self._controls: dict[str, tuple[int, dict[int, auto.Control]]] = {}
        self._commands: dict[subprocess.Popen, str] = {}
        self._wrote: dict[int, auto.Control] = {}  # browser window: the field that text went into last
        try:
            self.rooms = Rooms(_VirtualDesktops(self._com))
        except Exception as exc:  # a Windows without them, or one that pyvda does not know yet
            self.rooms, self.no_rooms = None, f"{exc!r} on Windows {platform.version()}"

    def _com(self) -> None:
        if not getattr(self._thread, "ready", None):
            self._thread.ready = auto.UIAutomationInitializerInThread()
            _leave_the_focus_alone()
            auto.SetGlobalSearchTimeout(2)

    # -- reading ----------------------------------------------------------
    def windows(self) -> list[Window]:
        found: list[Window] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(handle, _):
            if not user32.IsWindowVisible(wintypes.HWND(handle)):
                return True
            title = _title(handle)
            hidden = _cloaked(handle) and not (self.rooms and self.rooms.has(int(handle)))
            if hidden or not title or title == "Program Manager":
                return True
            kind = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(wintypes.HWND(handle), kind, 64)
            if kind.value == "Windows.UI.Core.CoreWindow":
                return True  # a Store app that is still starting: Windows puts it into a frame, which is the real window
            pid, process = _process_name(handle)
            if not _is_own(title, pid, process):
                found.append(Window(int(handle), title, _app_name(int(handle), process)))
            return True

        user32.EnumWindows(visit, 0)
        return found

    def user_window(self) -> int:
        """The window the user is working in right now, or 0 if they have not touched the PC for a while."""
        return _front() if self.idle_ms() < 30_000 else 0

    def low_memory(self) -> bool:
        """True when starting more work could make the whole PC stall."""
        memory = _Memory(dwLength=ctypes.sizeof(_Memory))
        kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
        return memory.available < 400 * 1024**2 or memory.availablePage < 400 * 1024**2

    def _window(self, handle: int) -> Window:
        if not user32.IsWindow(wintypes.HWND(handle)):
            raise DesktopError("That window is closed.")
        title = _title(handle)
        pid, process = _process_name(handle)
        if _is_own(title, pid, process):
            raise DesktopError("Agents are not allowed to use the PaneChorus window.")
        rect = wintypes.RECT()
        user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect))
        return Window(handle, title, _app_name(handle, process), (rect.left, rect.top, rect.right, rect.bottom))

    def snapshot(self, handle: int, owner: str) -> Snapshot:
        """An app that is busy, such as one that has just opened, may not say what is in its window. That is not the same as an empty window."""
        for wait in (0.2, 0.3, 0.5, 0):
            shot, trouble = self._look_at(handle, owner, again=wait != 0.2)
            if shot.elements:
                return shot
            time.sleep(wait)
        if trouble:
            raise NotAnswering(f"That window does not answer right now ({trouble}). Wait a moment and look again.")
        return shot

    def _look_at(self, handle: int, owner: str, again: bool) -> tuple[Snapshot, str]:
        """What is in a window, and what went wrong on the way. ``again``: the first look found nothing, so take what counts as off screen as well."""
        self._com()
        window = self._window(handle)
        root = auto.ControlFromHandle(handle)
        if root is None:
            raise DesktopError("Windows did not return the contents of that window.")
        elements: list[Element] = []
        controls: dict[int, auto.Control] = {}
        stack, visited, truncated = [root], 0, False
        # Minimized or on another desktop: everything counts as off screen, yet still works.
        page = self._page(handle) if window.process in BROWSERS else None
        if page:  # not the many buttons of the browser itself
            stack = [*self._tabs(root), page]
        most = MAX_ELEMENTS * (3 if page else 1)
        elsewhere = _cloaked(handle)
        away = elsewhere or again or bool(user32.IsIconic(wintypes.HWND(handle)))
        trouble = ""
        parts, seen = _child_windows(handle) if elsewhere else [], {handle}
        while stack or parts:
            if not stack:  # Windows leaves the inner windows of an app on another desktop out, such as the text of Notepad, so ask for each
                try:
                    if (part := parts.pop(0)) not in seen and (control := auto.ControlFromHandle(part)):
                        stack.append(control)
                except Exception:  # closed by now
                    pass
                continue
            control = stack.pop()
            visited += 1
            if visited > (MAX_PAGE if page else MAX_VISITED) or len(elements) >= most:
                truncated = True
                break
            try:
                if parts:
                    seen.add(control.NativeWindowHandle)
                kind = INTERESTING.get(control.ControlTypeName)
                if kind and (away or not control.IsOffscreen) and control is not page:
                    name = (control.Name or "").strip()
                    value = "" if control.IsPassword else self._read(control, kind)
                    if name or value or kind in ("Edit", "Document"):
                        box = control.BoundingRectangle
                        index = len(elements) + 1
                        elements.append(
                            Element(index, kind, name[:400 if page and kind == "Text" else 120], value, bool(control.IsEnabled),
                                    (box.left, box.top, box.right, box.bottom))
                        )
                        controls[index] = control
                stack.extend(reversed(control.GetChildren()))
            except Exception as exc:  # the element vanished while we were reading it, or the app does not answer
                trouble = trouble or " ".join(str(exc).split())[:120] or type(exc).__name__
                continue
        above = below = False
        if page:
            texts = on_lines([(controls[e.index], e) for e in elements], lambda item: item[1])
            # A link says the same as the text in it.
            texts = [t for n, t in enumerate(texts) if not (n and t[1].type == "Text" and t[1].name in texts[n - 1][1].name)]
            truncated |= len(texts) > MAX_ELEMENTS
            elements, controls = [e for _, e in texts[:MAX_ELEMENTS]], {n: c for n, (c, _) in enumerate(texts[:MAX_ELEMENTS], 1)}
            for number, element in enumerate(elements, 1):
                element.index = number
            if place := self._place_on(page):
                above, below = place[0] > 0.5, place[0] < 99.5
        self._controls[owner] = (handle, controls)
        return Snapshot(window, elements, truncated, above, below), trouble

    # -- web pages --------------------------------------------------------
    def _page(self, handle: int) -> auto.Control | None:
        """The web page that shows in a browser window. Edge has more documents than that one, such as in its side bar, and some of them are empty."""
        level, others = [auto.ControlFromHandle(handle)], []
        for _ in range(16):
            below = []
            for control in level:
                try:
                    if control.ControlTypeName == "DocumentControl":
                        value = control.GetPattern(auto.PatternId.ValuePattern)
                        if value and is_web_address(value.Value or ""):
                            return control
                        others.append(control)
                    elif control.ControlTypeName in ("PaneControl", "WindowControl", "GroupControl", "CustomControl", "TabControl"):
                        below += control.GetChildren()
                except Exception:  # gone
                    continue
            level = below[:200]
        return others[0] if others else None

    @staticmethod
    def _tabs(root: auto.Control) -> list[auto.Control]:
        found, level = [], [root]
        for _ in range(8):
            below = []
            for control in level:
                try:
                    if control.ControlTypeName == "TabItemControl":
                        found.append(control)
                    elif control.ControlTypeName in ("PaneControl", "WindowControl", "TabControl", "GroupControl"):
                        below += control.GetChildren()
                except Exception:
                    continue
            level = below[:100]
        return found[:10]

    @staticmethod
    def _place_on(page: auto.Control) -> tuple[float, auto.ScrollPattern] | None:
        """How far down the page is, in percent. None if all of it shows."""
        try:
            pattern = page.GetPattern(auto.PatternId.ScrollPattern)
            return (pattern.VerticalScrollPercent, pattern) if pattern and pattern.VerticallyScrollable else None
        except Exception:
            return None

    def _face(self, handle: int) -> tuple | None:
        """What changes when a window goes to another page."""
        try:
            page = self._page(handle)
            value = page.GetPattern(auto.PatternId.ValuePattern) if page else None
            return (_title(handle), page.Name, value.Value if value else "", len(page.GetChildren())) if page else None
        except Exception:
            return None

    def _loaded(self, handle: int, was: tuple | None = None, start: float = 0.0, patience: float = 8.0) -> bool:
        """Wait until the page is there, see linux.py. True if it is another one than ``was``."""
        begun, calm, last = time.monotonic(), 0, None
        while (passed := time.monotonic() - begun) < patience and calm < 2:
            time.sleep(0.15)
            now = self._face(handle)
            blank = not now or not now[2] or now[2].startswith("about:")  # a new window shows this while the page still comes
            calm, last = calm + 1 if now and now[3] and now == last and ((now != was and not blank) or passed > start) else 0, now
        return bool(last) and last != was

    def scroll(self, handle: int, where: str, words: str = "") -> str:
        """Move a web page inside its window. The user's mouse wheel and focus are not used."""
        self._com()
        pid = _pid(handle)
        with _user_keeps_focus(lambda front: _pid(front) == pid, linger=0.1):
            return self._scroll(handle, where, words)

    def _scroll(self, handle: int, where: str, words: str) -> str:
        page = self._page(handle) if self._window(handle).process in BROWSERS else None
        if not page:
            raise DesktopError("Only web pages can be scrolled.")
        if words:
            wanted, stack, visited, here = " ".join(words.lower().split()), [page], 0, None
            while stack and visited < MAX_PAGE and not here:
                control = stack.pop()
                visited += 1
                try:
                    if visited > 1 and wanted in " ".join((control.Name or "").lower().split()):
                        here = control
                    stack.extend(reversed(control.GetChildren()))
                except Exception:
                    continue
            pattern = here.GetPattern(auto.PatternId.ScrollItemPattern) if here else None
            if not pattern:
                raise DesktopError(f"{words!r} is not on this page.")
            pattern.ScrollIntoView(waitTime=0.3)
            return f"Went to {here.Name[:80]!r}."
        place = self._place_on(page)
        if not place or (place[0] >= 99.5 if where in ("down", "bottom") else place[0] <= 0.5):
            return f"This is already the {'end' if where in ('down', 'bottom') else 'start'} of the page."
        if where in ("top", "bottom"):
            place[1].SetScrollPercent(-1, 0 if where == "top" else 100, waitTime=0.3)
            return f"Scrolled to the {where}."
        place[1].Scroll(auto.ScrollAmount.NoAmount, auto.ScrollAmount.LargeIncrement if where == "down" else auto.ScrollAmount.LargeDecrement, waitTime=0.3)
        return f"Scrolled {where}."

    def types_quietly(self, handle: int) -> bool:
        """Whether this window takes some keys that only it gets: a browser takes Enter and going back."""
        return _process_name(handle)[1] in CHROMIUM

    def _enter(self, handle: int, field: auto.Control | None = None) -> bool:
        """Enter for this window alone, in the field that was just written into. True if it went to another page then."""
        try:
            search = bool(field and is_search(field.Name or ""))
        except Exception:  # it was on a page before this one
            field, search = None, False
        # With the button first where there is one: the browser does not even try to come to the front then.
        went = search and self._enter_by_button(handle, field) or self._enter_by_keys(handle, field) or bool(field and not search and self._enter_by_button(handle, field))
        if went:
            self._wrote.pop(handle, None)
        return went

    def _enter_by_keys(self, handle: int, field: auto.Control | None = None, bar: auto.Control | None = None) -> bool:
        """A browser drops keys while it is not the active window. So it is told that it is, and only it: the user's window stays active."""
        was, window, answer = self._face(handle), wintypes.HWND(handle), ctypes.c_size_t()

        def tell(message: int, value: int) -> None:
            user32.SendMessageTimeoutW(window, message, value, 0, 2, 1000, ctypes.byref(answer))

        try:
            if field:
                field.SetFocus()  # this can bring the browser to the front, and then the user gets the focus back
                time.sleep(0.15)
            tell(WM_ACTIVATE, 1)  # so only after that. It goes on in the field that had the focus last
            tell(WM_SETFOCUS, 0)
            if bar and not bar.HasKeyboardFocus:
                return False  # Enter would go to whatever has it on the page, such as a link
            for message, value in ((WM_KEYDOWN, VK_RETURN), (WM_CHAR, 13), (WM_KEYUP, VK_RETURN)):
                user32.PostMessageW(window, message, value, 0x001C0001 if message != WM_KEYUP else 0xC01C0001)
            return self._loaded(handle, was, 2.5)
        except Exception:  # the page went away meanwhile
            return self._loaded(handle, was, 1.0)
        finally:
            if _front() != handle:
                tell(WM_KILLFOCUS, 0)
                tell(WM_ACTIVATE, 0)

    def _enter_by_button(self, handle: int, field: auto.Control) -> bool:
        """The button right after a field does the same as Enter in it, if it says so."""
        was, page = self._face(handle), self._page(handle)
        stack, after, left = [page] if page else [], False, 8
        while stack and left:
            control = stack.pop()
            try:
                if after:
                    left -= 1
                    if control.ControlTypeName == "ButtonControl" and control.IsEnabled and is_search_button(control.Name or ""):
                        control.GetPattern(auto.PatternId.InvokePattern).Invoke(waitTime=0)
                        return self._loaded(handle, was, 2.5)
                elif auto.ControlsAreSame(control, field):
                    after = True
                stack.extend(reversed(control.GetChildren()))
            except Exception:  # gone
                continue
        return False

    def _go_back(self, handle: int) -> bool:
        level = [auto.ControlFromHandle(handle)]
        for _ in range(10):
            below = []
            for control in level:
                try:
                    if control.ControlTypeName == "ButtonControl" and "BackForward" in control.ClassName:
                        was = self._face(handle)
                        control.GetPattern(auto.PatternId.InvokePattern).Invoke(waitTime=0)
                        return self._loaded(handle, was, 2.0)
                    if control.ControlTypeName != "DocumentControl":
                        below += control.GetChildren()
                except Exception:
                    continue
            level = below[:200]
        return False

    def _go_to(self, handle: int, url: str) -> bool:
        """Write an address into the address bar of this window, and go there."""
        level = [auto.ControlFromHandle(handle)]
        for _ in range(12):
            below = []
            for control in level:
                try:
                    if control.ControlTypeName == "EditControl":
                        pid = _pid(handle)
                        with _user_keeps_focus(lambda front: _pid(front) == pid, linger=0.2):
                            for _ in range(3):
                                control.SetFocus()
                                control.GetPattern(auto.PatternId.ValuePattern).SetValue(url, waitTime=0.15)
                                if self._enter_by_keys(handle, bar=control) or (self._face(handle) or ("", "", ""))[2].rstrip("/") == url.rstrip("/"):
                                    return True
                        return False
                    if control.ControlTypeName != "DocumentControl":
                        below += control.GetChildren()
                except Exception:
                    continue
            level = below[:200]
        return False

    @staticmethod
    def _read(control: auto.Control, kind: str) -> str:
        if kind not in ("Edit", "Document", "ComboBox", "CheckBox"):
            return ""
        if kind == "CheckBox":
            pattern = control.GetPattern(auto.PatternId.TogglePattern)
            return "" if not pattern else ("checked" if pattern.ToggleState == 1 else "not checked")
        pattern = control.GetPattern(auto.PatternId.ValuePattern)
        if pattern and pattern.Value:
            return pattern.Value[:20_000]
        text = control.GetPattern(auto.PatternId.TextPattern)
        return (text.DocumentRange.GetText(20_000) or "") if text else ""

    def _control(self, owner: str, index: int) -> tuple[int, auto.Control]:
        self._com()
        handle, controls = self._controls.get(owner, (0, {}))
        if index not in controls:
            raise DesktopError(f"There is no element {index} on the current screen.")
        self._window(handle)  # still open, still not PaneChorus
        control = controls[index]
        if not control.IsEnabled:
            raise DesktopError(f"Element {index} is disabled.")
        return handle, control

    # -- opening ----------------------------------------------------------
    def open_app(self, name: str, folder: str = "", agents: frozenset[int] = frozenset()) -> Window:
        key = name.lower().strip()
        key = APP_ALIASES.get(key, key)
        if key not in APPS:
            raise DesktopError(f"'{name}' is not on the allowed app list: {', '.join(APPS)}.")
        command, processes = APPS[key]
        command = list(command)
        if key in ONE_WINDOW and (window := self._already_open(processes, agents)):
            return window
        if key == "settings" or (key == "calculator" and not Path(os.environ["SystemRoot"], "System32", "win32calc.exe").exists()):
            try:
                self._wait_until_user_idle(limit=20.0)
            except DesktopError as exc:
                raise DesktopError("The user is typing, and this app takes the focus for a moment while it opens. Try again later.") from exc
        if folder and key == "explorer":
            path = Path(os.path.expandvars(folder)).expanduser()
            if str(path).startswith("\\\\") or not path.is_dir():
                raise DesktopError(f"'{folder}' is not a local folder.")
            command.append(str(path))
        return self._launch(command, processes, agents)

    def _already_open(self, processes: set[str], agents: frozenset[int]) -> Window | None:
        """A window of this app that is not the user's. Windows in ``agents`` are used by agents, even if they are in front."""
        found, users = [w for w in self.windows() if w.process in processes], self.user_window()
        users = 0 if users in agents else users
        if found and all(w.handle == users for w in found):
            raise DesktopError("That app only has one window and the user is working in it.")
        return next((w for w in found if w.handle != users), None)

    def open_url(self, url: str, agents: frozenset[int] = frozenset(), window: int = 0) -> Window:
        """``window`` is a browser window of this agent, which then goes there instead of opening one more."""
        if not is_web_address(url):
            raise DesktopError("Only plain http(s) addresses can be opened.")
        self._com()
        if window and self.types_quietly(window) and self._go_to(window, url):
            return self._window(window)
        browser = _browser()
        name = os.path.basename(browser).lower()
        opened = self._launch([browser, "--new-window", *([*NO_WELCOME, *WHILE_COVERED] if name in CHROMIUM else []), url], {name}, agents)
        if name in CHROMIUM:
            self._loaded(opened.handle, start=9, patience=12)
        return self._window(opened.handle)

    def _launch(self, command: list[str], processes: set[str], agents: frozenset[int]) -> Window:
        with self._launch_lock:  # so two agents never confuse each other's new window
            before = {w.handle for w in self.windows()}
            quiet = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=4)  # do not activate

            def is_new(handle: int) -> bool:
                # A Store app that loses focus before Windows shows it stays hidden for good.
                return handle not in before and _process_name(handle)[1] in processes | {STORE_HOST} and not _cloaked(handle)

            guard, late = _user_keeps_focus(is_new), False
            guard.__enter__()
            try:
                if command == ["ms-settings:"]:
                    os.startfile(command[0])
                else:
                    subprocess.Popen(command, creationflags=CREATE_NO_WINDOW, close_fds=True, startupinfo=quiet)
                deadline = time.monotonic() + PATIENCE[not any(w.process in processes for w in self.windows())]
                while time.monotonic() < deadline:
                    time.sleep(0.2)
                    fresh = [w for w in self.windows() if w.handle not in before and w.process in processes]
                    if fresh:
                        time.sleep(0.5)  # let its controls load
                        return self._window(fresh[0].handle)
                late = True
            finally:
                if late:
                    # It may still come, and then it must not take the keyboard either.
                    threading.Thread(target=keep_guard, args=(guard, lambda: any(is_new(w.handle) for w in self.windows())), name="late window", daemon=True).start()
                else:
                    guard.__exit__(None, None, None)
            if window := self._already_open(processes, agents):
                return window
        if processes & CHROMIUM:
            raise DesktopError("The browser did not open a window in time. If it shows its welcome screen, the user has to finish that first.")
        raise DesktopError("The app did not open a window in time.")

    # -- acting -----------------------------------------------------------
    def click(self, owner: str, index: int, real_mouse: bool, override_px: int, borrow: bool = False) -> str:
        handle, control = self._control(owner, index)
        if not real_mouse:
            pid = _pid(handle)
            with _user_keeps_focus(lambda front: _pid(front) == pid, linger=0.3):
                was = self._face(handle) if self.types_quietly(handle) else None
                link = control.ControlTypeName == "HyperlinkControl"
                if self._quiet_click(control):
                    if was:
                        self._loaded(handle, was, 2.0 if link else 0.4)
                    return "Clicked through UI Automation (your mouse was not used)."
            if not borrow:
                raise NeedsInput("This can only be clicked with your real mouse.")
        self._real_click(handle, control, override_px, restore=not real_mouse)
        return "Clicked with the real mouse pointer."

    @staticmethod
    def _quiet_click(control: auto.Control) -> bool:
        for pattern_id, method in (
            (auto.PatternId.InvokePattern, "Invoke"),
            (auto.PatternId.SelectionItemPattern, "Select"),
            (auto.PatternId.TogglePattern, "Toggle"),
            (auto.PatternId.ExpandCollapsePattern, "Expand"),
        ):
            try:
                pattern = control.GetPattern(pattern_id)
                if pattern and getattr(pattern, method)(waitTime=0.2) is not False:
                    return True
            except Exception:
                continue
        return False

    def _real_click(self, handle: int, control: auto.Control, override_px: int, restore: bool) -> None:
        box = control.BoundingRectangle
        if box.width() <= 0 or box.height() <= 0:
            raise DesktopError("That element is not visible.")
        x, y = box.xcenter(), box.ycenter()
        self._wait_until_user_idle()
        previous = _front()
        self._bring_to_front(handle)
        under = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), GA_ROOT)
        if int(under or 0) != handle:
            raise DesktopError("Another window is covering that element.")
        start = _cursor()
        # About a second, so the user can see where the pointer is going and take it back.
        for step in range(1, GLIDE_STEPS + 1):
            part = step / GLIDE_STEPS
            want = (round(start[0] + (x - start[0]) * part), round(start[1] + (y - start[1]) * part))
            user32.SetCursorPos(*want)
            time.sleep(0.02)
            now = _cursor()
            if abs(now[0] - want[0]) + abs(now[1] - want[1]) >= override_px:
                raise PointerOverride("You moved the mouse, so the agent stopped using it.")
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.04)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.2)
        if restore:
            user32.SetCursorPos(*start)
            if previous and previous != handle and _front() == handle:
                _give_focus_back(previous)

    def write_text(self, owner: str, index: int, text: str, borrow: bool = False, after: str | None = None) -> str:
        handle, control = self._control(owner, index)
        if control.IsPassword:
            raise DesktopError("Agents are not allowed to fill in password fields.")
        wanted = _normal(text)
        if after is not None and _normal(self._read(control, "Edit")) != _normal(after):
            raise DesktopError("Somebody else wrote there at the same moment. Look again before you write.")
        native = control.NativeWindowHandle
        pid = _pid(handle)
        kind = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(wintypes.HWND(native or 0), kind, 64)
        # The accessibility call activates classic text fields before it fills them, which would take the user's focus.
        # A message does not, and unlike WM_SETTEXT this one can be undone and counts as an unsaved change.
        classic = "edit" in kind.value.lower()
        for attempt in ("replace", "message", "value", "keyboard") if classic else ("value", "message", "keyboard"):
            if attempt == "keyboard" and not borrow:
                raise NeedsInput("This field only accepts text from your real keyboard.")
            try:
                pattern = control.GetPattern(auto.PatternId.ValuePattern)
                read_only = bool(pattern and pattern.IsReadOnly)
                if attempt == "value":
                    if not pattern or read_only:
                        continue
                    page = self.types_quietly(handle)
                    with _user_keeps_focus(lambda front: _pid(front) == pid, linger=0.3 if page else 0):
                        pattern.SetValue(text, waitTime=0.2)
                    if page:
                        self._wrote[handle] = control  # Enter means this field
                elif attempt == "replace":
                    if read_only:
                        continue
                    result = ctypes.c_size_t()
                    for message, first, second in (EM_SETSEL, 0, -1), (EM_REPLACESEL, 1, text.replace("\r\n", "\n").replace("\n", "\r\n")):
                        user32.SendMessageTimeoutW(native, message, first, second, 2, 3000, ctypes.byref(result))
                    time.sleep(0.2)
                elif attempt == "message":
                    if not native or read_only:
                        continue
                    result = ctypes.c_size_t()
                    user32.SendMessageTimeoutW(
                        native, WM_SETTEXT, 0, text.replace("\r\n", "\n").replace("\n", "\r\n"),
                        2, 3000, ctypes.byref(result),
                    )
                    time.sleep(0.2)
                else:
                    self._wait_until_user_idle()
                    previous = user32.GetForegroundWindow()
                    self._bring_to_front(handle)
                    control.SetFocus()
                    auto.SendKeys("{Ctrl}a", waitTime=0.05)
                    auto.SendKeys(_escape(text), interval=0.005, waitTime=0.2)
                    if previous and int(previous) != handle:
                        _give_focus_back(int(previous))
            except DesktopError:
                raise
            except Exception:
                continue
            if _normal(self._read(control, "Edit")) == wanted:
                how = "typed with the real keyboard" if attempt == "keyboard" else "without using your keyboard"
                return f"Wrote {len(text)} characters {how}, and read them back to check."
        raise DesktopError("The text could not be written there. Try another element.")

    def press_keys(self, handle: int, keys: str, borrow: bool = False) -> str:
        self._com()
        self._window(handle)
        parts = [part.strip().lower() for part in keys.split("+") if part.strip()]
        if not parts:
            raise DesktopError("No keys were given.")
        sequence = ""
        for part in parts:
            if part in KEYS:
                sequence += KEYS[part]
            elif len(part) == 1 and part.isalnum():
                sequence += part
            else:
                raise DesktopError(f"Unknown key '{part}'. Use forms such as ctrl+s or enter.")
        if self.types_quietly(handle) and parts in (["enter"], ["return"], ["alt", "left"]):
            pid = _pid(handle)
            with _user_keeps_focus(lambda front: _pid(front) == pid, linger=0.2):
                if self._go_back(handle) if len(parts) > 1 else self._enter(handle, self._wrote.get(handle)):
                    return f"Pressed {keys} in that window, without using your keyboard."
        if not borrow:
            raise NeedsInput("Pressing keys needs your real keyboard.")
        self._wait_until_user_idle()
        previous = user32.GetForegroundWindow()
        self._bring_to_front(handle)
        auto.SendKeys(sequence, waitTime=0.4)
        if previous and int(previous) != handle and _front() == handle:
            _give_focus_back(int(previous))
        return f"Pressed {keys} in that window."

    @staticmethod
    def idle_ms() -> int:
        info = _LastInput(cbSize=ctypes.sizeof(_LastInput))
        user32.GetLastInputInfo(ctypes.byref(info))
        return (kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF

    def _wait_until_user_idle(self, idle_ms: int = 800, limit: float = 3.0) -> None:
        deadline = time.monotonic() + limit
        while time.monotonic() < deadline:
            if self.idle_ms() >= idle_ms:
                return
            time.sleep(0.1)
        raise DesktopError("You are using the mouse or keyboard, so the agent did not take it.")

    def _bring_to_front(self, handle: int) -> None:
        if user32.IsIconic(wintypes.HWND(handle)):
            user32.ShowWindow(wintypes.HWND(handle), 9)
        for _ in range(6):
            if int(user32.GetForegroundWindow() or 0) == handle:
                return
            # Windows only lets the process that had the last input change focus.
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x12, 0, 2, 0)
            user32.SetForegroundWindow(wintypes.HWND(handle))
            time.sleep(0.15)
        raise DesktopError("Windows did not allow that window to come to the front.")

    # -- PowerShell -------------------------------------------------------
    def run_command(self, command: str, owner: str) -> str:
        script = "$ProgressPreference='SilentlyContinue';[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + command
        encoded = base64.b64encode(script.encode("utf-16-le")).decode()
        env = {k: v for k, v in os.environ.items() if not k.startswith("PANECHORUS_")}
        process = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-OutputFormat", "Text", "-EncodedCommand", encoded],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW, cwd=str(Path.home()), env=env,
        )
        self._commands[process] = owner
        try:
            out, _ = process.communicate(timeout=60)
        except subprocess.TimeoutExpired as exc:
            self._kill_tree(process)
            raise DesktopError("The command was stopped after 60 seconds.") from exc
        finally:
            self._commands.pop(process, None)
        text = out.decode("utf-8", "replace").strip()
        if process.returncode:
            raise DesktopError(f"PowerShell failed (exit code {process.returncode}): {text[-1500:]}")
        return text[:4000] or "(the command finished with no output)"

    @staticmethod
    def _kill_tree(process: subprocess.Popen) -> None:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                       creationflags=CREATE_NO_WINDOW, check=False)

    def kill_commands(self, owner: str | None = None) -> None:
        for process, started_by in list(self._commands.items()):
            if owner is None or started_by == owner:
                self._kill_tree(process)

    # -- pictures ---------------------------------------------------------
    def screenshot(self, handle: int | None = None, max_width: int = 1280) -> bytes:
        with mss.MSS() as grabber:
            area = grabber.monitors[1]
            if handle:
                self._window(handle)
                rect = wintypes.RECT()
                user32.GetWindowRect(wintypes.HWND(handle), ctypes.byref(rect))
                left, top = max(rect.left, area["left"]), max(rect.top, area["top"])
                right = min(rect.right, area["left"] + area["width"])
                bottom = min(rect.bottom, area["top"] + area["height"])
                if right - left < 10 or bottom - top < 10 or _cloaked(handle):
                    raise DesktopError("That window is not visible.")
                area = {"left": left, "top": top, "width": right - left, "height": bottom - top}
            shot = grabber.grab(area)
        image = Image.frombytes("RGB", shot.size, shot.rgb)
        if image.width > max_width:
            image = image.resize((max_width, round(image.height * max_width / image.width)))
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=72)
        return buffer.getvalue()


def _normal(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")


def _escape(text: str) -> str:
    out = []
    for char in text.replace("\r\n", "\n"):
        out.append({"{": "{{}", "}": "{}}", "\n": "{Enter}", "\t": "{Tab}"}.get(char, char))
    return "".join(out)
