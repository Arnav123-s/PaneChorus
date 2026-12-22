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
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path
from typing import Callable, Iterator

import mss
import uiautomation as auto
from PIL import Image

from ..safety import TERMINALS
from . import DesktopError, Element, NeedsInput, PointerOverride, Snapshot, Window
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
    "browser": (["cmd.exe", "/c", "start", "", "msedge", "--new-window", "about:blank"], {"msedge.exe"}),
}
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
    previous = _front()
    if not previous or is_agents(previous):
        yield  # the user is not in a window of their own
        return
    done, there = threading.Event(), set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(handle, _):
        there.add(int(handle))
        return True

    user32.EnumWindows(visit, 0)

    def watch() -> None:
        users = previous
        while not done.is_set():
            now = _front()
            if now and is_agents(now):
                if user32.IsWindow(wintypes.HWND(users)):
                    _give_focus_back(users)
            elif now in there:  # the user went to another window of theirs. A new one may be the agent's that is still coming up
                users = now
            time.sleep(0.004)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield
        time.sleep(linger)  # dialogs can open a moment later
    finally:
        done.set()
        watcher.join()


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
        try:
            self.rooms = Rooms(_VirtualDesktops(self._com))
        except Exception as exc:  # a Windows without them, or one that pyvda does not know yet
            self.rooms, self.no_rooms = None, f"{exc!r} on Windows {platform.version()}"

    def _com(self) -> None:
        if not getattr(self._thread, "ready", None):
            self._thread.ready = auto.UIAutomationInitializerInThread()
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
        self._com()
        window = self._window(handle)
        root = auto.ControlFromHandle(handle)
        if root is None:
            raise DesktopError("Windows did not return the contents of that window.")
        elements: list[Element] = []
        controls: dict[int, auto.Control] = {}
        stack, visited, truncated = [root], 0, False
        # Minimized or on another desktop: everything counts as off screen, yet still works.
        elsewhere = _cloaked(handle)
        away = elsewhere or bool(user32.IsIconic(wintypes.HWND(handle)))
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
            if visited > MAX_VISITED or len(elements) >= MAX_ELEMENTS:
                truncated = True
                break
            try:
                if parts:
                    seen.add(control.NativeWindowHandle)
                kind = INTERESTING.get(control.ControlTypeName)
                if kind and (away or not control.IsOffscreen):
                    name = (control.Name or "").strip()
                    value = "" if control.IsPassword else self._read(control, kind)
                    if name or value or kind in ("Edit", "Document"):
                        box = control.BoundingRectangle
                        index = len(elements) + 1
                        elements.append(
                            Element(index, kind, name[:120], value, bool(control.IsEnabled),
                                    (box.left, box.top, box.right, box.bottom))
                        )
                        controls[index] = control
                stack.extend(reversed(control.GetChildren()))
            except Exception:  # the element vanished while we were reading it
                continue
        self._controls[owner] = (handle, controls)
        return Snapshot(window, elements, truncated)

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

    def open_url(self, url: str, agents: frozenset[int] = frozenset()) -> Window:
        if not url.lower().startswith(("https://", "http://")) or any(c in url for c in '"^&|<> \r\n%'):
            raise DesktopError("Only plain http(s) addresses can be opened.")
        return self._launch(["explorer.exe", url], {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe"}, agents)

    def _launch(self, command: list[str], processes: set[str], agents: frozenset[int]) -> Window:
        with self._launch_lock:  # so two agents never confuse each other's new window
            before = {w.handle for w in self.windows()}
            quiet = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=4)  # do not activate

            def is_new(handle: int) -> bool:
                # A Store app that loses focus before Windows shows it stays hidden for good.
                return handle not in before and _process_name(handle)[1] in processes | {STORE_HOST} and not _cloaked(handle)

            with _user_keeps_focus(is_new):
                if command == ["ms-settings:"]:
                    os.startfile(command[0])
                else:
                    subprocess.Popen(command, creationflags=CREATE_NO_WINDOW, close_fds=True, startupinfo=quiet)
                deadline = time.monotonic() + 12
                while time.monotonic() < deadline:
                    time.sleep(0.2)
                    fresh = [w for w in self.windows() if w.handle not in before and w.process in processes]
                    if fresh:
                        time.sleep(0.5)  # let its controls load
                        return self._window(fresh[0].handle)
            if window := self._already_open(processes, agents):
                return window
        raise DesktopError("The app did not open a window in time.")

    # -- acting -----------------------------------------------------------
    def click(self, owner: str, index: int, real_mouse: bool, override_px: int, borrow: bool = False) -> str:
        handle, control = self._control(owner, index)
        if not real_mouse:
            pid = _pid(handle)
            with _user_keeps_focus(lambda front: _pid(front) == pid, linger=0.3):
                if self._quiet_click(control):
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
                    with _user_keeps_focus(lambda front: _pid(front) == pid):
                        pattern.SetValue(text, waitTime=0.2)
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
