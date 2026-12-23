"""What ``mac.py`` needs from macOS itself: programs, windows, focus, keys and the accessibility tree.

Everything here works from any thread. That is why the front app does not come
from ``NSWorkspace``, which only knows it while the main thread runs its events.
"""

from __future__ import annotations

import contextlib
import ctypes
import functools
import os
import threading
import time
from typing import Any, Iterator

import objc
import Quartz
from ApplicationServices import (
    AXUIElementCopyActionNames,
    AXUIElementCopyAttributeValue,
    AXUIElementCopyMultipleAttributeValues,
    AXUIElementCreateApplication,
    AXUIElementCreateSystemWide,
    AXUIElementIsAttributeSettable,
    AXUIElementPerformAction,
    AXUIElementSetAttributeValue,
    AXUIElementSetMessagingTimeout,
    AXValueCreate,
    AXValueGetType,
    AXValueGetValue,
    kAXValueCGPointType,
    kAXValueCGSizeType,
)

from .mac_keys import AGENTS

_services = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
_sky = ctypes.CDLL("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight")
_proc = ctypes.CDLL("/usr/lib/libproc.dylib")
_c = ctypes.CDLL(None)

_found: dict[str, Any] = {}
objc.loadBundleFunctions(
    objc.loadBundle("HIServices", {}, "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework", scan_classes=False),
    _found, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")],
)

BUSY = -25204  # the app did not answer in time, for example because it shows a dialog now
AX_POINT, AX_SIZE, AX_ERROR = 1, 2, 5


class Gone(LookupError):
    """The app or the element does not answer, or does not have this."""


# -- programs -------------------------------------------------------------
def program(pid: int) -> str:
    """The whole path of a running program."""
    found = ctypes.create_string_buffer(4096)
    path = found.value.decode("utf-8", "replace") if _proc.proc_pidpath(pid, found, 4096) > 0 else ""
    # Chrome updates itself while it runs. So its file can be gone, or be known by the name of the copy that Chrome keeps for that in a temporary folder.
    return path if path and not path.startswith("/private/var/folders/") else begun_from(pid) or path


def begun_from(pid: int) -> str:
    """The path that a program was started with."""
    which, size = (ctypes.c_int * 3)(1, 49, pid), ctypes.c_size_t(1 << 20)  # CTL_KERN, KERN_PROCARGS2
    begin = ctypes.create_string_buffer(size.value)
    if pid <= 0 or _c.sysctl(which, 3, begin, ctypes.byref(size), None, ctypes.c_size_t(0)) or size.value <= 4:
        return ""  # of another user, or just ended
    return begin.raw[4:size.value].split(b"\0", 1)[0].decode("utf-8", "replace")


def belongs(path: str, bundle: str) -> bool:
    """Whether a program is part of this app. Only the name counts, because Safari really is in another folder than the one that everybody sees."""
    return f"/{os.path.basename(bundle)}/Contents/" in path


def running(bundle: str) -> int:
    """The process of the app in this folder, or 0. Of several, the first one."""
    main = f"/{os.path.basename(bundle)}/Contents/MacOS/"
    pids = (ctypes.c_int * 8192)()
    count = _proc.proc_listallpids(pids, ctypes.sizeof(pids))
    return min((pid for pid in pids[:max(count, 0)] if pid > 0 and main in program(pid)), default=0)


def number(name: str) -> int:
    """One of the numbers that ``sysctl`` knows."""
    value, size = ctypes.c_int(0), ctypes.c_size_t(4)
    return value.value if _c.sysctlbyname(name.encode(), ctypes.byref(value), ctypes.byref(size), None, 0) == 0 else 0


# -- windows --------------------------------------------------------------
def window_list(everything: bool = False) -> list[dict]:
    """The windows of apps, the front one first. ``everything``: also what is not on the screen right now."""
    how = Quartz.kCGWindowListOptionAll if everything else Quartz.kCGWindowListOptionOnScreenOnly
    return [w for w in Quartz.CGWindowListCopyWindowInfo(how | Quartz.kCGWindowListExcludeDesktopElements, 0) or () if w["kCGWindowLayer"] == 0]


def box_of(window: dict) -> tuple[int, int, int, int]:
    place = window["kCGWindowBounds"]
    left, top = round(place["X"]), round(place["Y"])
    return left, top, left + round(place["Width"]), top + round(place["Height"])


# -- the front app --------------------------------------------------------
class _Serial(ctypes.Structure):
    _fields_ = [("high", ctypes.c_uint32), ("low", ctypes.c_uint32)]


def front_app() -> int:
    """The process that has the user's keyboard."""
    serial, pid = _Serial(), ctypes.c_int(0)
    if _sky._SLPSGetFrontProcess(ctypes.byref(serial)) or _services.GetProcessPID(ctypes.byref(serial), ctypes.byref(pid)):
        return 0
    return pid.value


def _serial(pid: int) -> _Serial:
    serial = _Serial()
    if _services.GetProcessForPID(pid, ctypes.byref(serial)):
        raise Gone("That app is closed.")
    return serial


def _event(serial: _Serial, window: int, kind: int, which: int = 0) -> None:
    record = (ctypes.c_uint8 * 0xF8)()
    record[0x04], record[0x08] = 0xF8, kind
    if kind == 0x0D:
        record[0x8A] = which
    else:
        record[0x3A] = 0x10
        record[0x20:0x30] = [0xFF] * 16
    ctypes.memmove(ctypes.addressof(record) + 0x3C, ctypes.byref(ctypes.c_uint32(window)), 4)
    _sky.SLPSPostEventRecordTo(ctypes.byref(serial), record)


def tell_focus(pid: int, window: int, has_it: bool) -> None:
    """Tell an app that this window has the keyboard, so that it takes keys. The user's keyboard stays where it is."""
    serial = _serial(pid)
    _event(serial, window, 0x0D, 1 if has_it else 2)
    if has_it:
        _event(serial, window, 1)
        _event(serial, window, 2)


# -- the accessibility tree -----------------------------------------------
def patience(seconds: float) -> None:
    """How long an app may take for one answer."""
    AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), seconds)


def app(pid: int) -> Any:
    return AXUIElementCreateApplication(pid)


def get(element: Any, name: str) -> Any:
    error, value = AXUIElementCopyAttributeValue(element, name, None)
    if error:
        raise Gone(f"{name}: {error}")
    return _plain(value)


def ask(element: Any, name: str, otherwise: Any = None) -> Any:
    try:
        value = get(element, name)
    except Gone:
        return otherwise
    return otherwise if value is None else value


def several(element: Any, names: tuple[str, ...]) -> dict[str, Any]:
    """Many answers for one question. What the element does not have is None."""
    error, values = AXUIElementCopyMultipleAttributeValues(element, names, 0, None)
    if error:
        raise Gone(str(error))
    return {name: _plain(value) for name, value in zip(names, values)}


def _plain(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)) or not type(value).__name__.startswith("AXValue"):
        return None if value is Quartz.kCFNull else value
    kind = AXValueGetType(value)
    if kind == AX_ERROR:
        return None
    done, found = AXValueGetValue(value, kind, None)
    return found if done else None


def put(element: Any, name: str, value: Any) -> bool:
    return AXUIElementSetAttributeValue(element, name, value) == 0


def move_to(element: Any, x: float, y: float) -> bool:
    return put(element, "AXPosition", AXValueCreate(kAXValueCGPointType, (x, y)))


def resize(element: Any, width: float, height: float) -> bool:
    return put(element, "AXSize", AXValueCreate(kAXValueCGSizeType, (width, height)))


def can_put(element: Any, name: str) -> bool:
    error, settable = AXUIElementIsAttributeSettable(element, name, None)
    return not error and bool(settable)


def actions(element: Any) -> tuple[str, ...]:
    error, names = AXUIElementCopyActionNames(element, None)
    return () if error else tuple(names or ())


def do(element: Any, action: str) -> int:
    return AXUIElementPerformAction(element, action)


def children(element: Any) -> list[Any]:
    return list(ask(element, "AXChildren", ()))


def number_of(window: Any) -> int:
    """The number that the screen knows this window by."""
    error, found = _found["_AXUIElementGetWindow"](window, None)
    return 0 if error else int(found)


# -- mouse and keyboard ---------------------------------------------------
def pointer() -> tuple[int, int]:
    at = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return round(at.x), round(at.y)


def idle_ms() -> int:
    return round(Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateHIDSystemState, 0xFFFFFFFF) * 1000)


def hands() -> tuple[bool, bool]:
    """Whether the user holds a mouse button, and whether they hold a key that switches apps."""
    state = Quartz.kCGEventSourceStateHIDSystemState
    return any(Quartz.CGEventSourceButtonState(state, button) for button in (0, 1)), \
        bool(Quartz.CGEventSourceFlagsState(state) & (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskControl))


def move(x: float, y: float) -> None:
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, Quartz.CGEventCreateMouseEvent(None, Quartz.kCGEventMouseMoved, (x, y), Quartz.kCGMouseButtonLeft))


def press_mouse(x: float, y: float) -> None:
    for kind in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp):
        event = Quartz.CGEventCreateMouseEvent(None, kind, (x, y), Quartz.kCGMouseButtonLeft)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, 1)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(0.05)


FLAGS = {"cmd": Quartz.kCGEventFlagMaskCommand, "shift": Quartz.kCGEventFlagMaskShift, "alt": Quartz.kCGEventFlagMaskAlternate, "control": Quartz.kCGEventFlagMaskControl}
HELD = {"cmd": 55, "shift": 56, "alt": 58, "control": 59}
CODES = {
    "enter": 36, "tab": 48, "space": 49, "backspace": 51, "esc": 53, "delete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
    "left": 123, "right": 124, "down": 125, "up": 126,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
}
# Where the letters are on an American keyboard. ``learn_keyboard`` puts those of the user's own one in their place.
LETTERS = dict(zip("asdfhgzxcv", range(10))) | dict(zip("bqweryt123465", range(11, 24))) | {
    "9": 25, "7": 26, "8": 28, "0": 29, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46}


def learn_keyboard() -> None:
    """Find the letters on the user's keyboard. macOS only answers this on the main thread."""
    if threading.current_thread() is not threading.main_thread():
        return
    carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
    carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource.restype = carbon.TISGetInputSourceProperty.restype = carbon.CFDataGetBytePtr.restype = ctypes.c_void_p
    carbon.TISGetInputSourceProperty.argtypes, carbon.CFDataGetBytePtr.argtypes = [ctypes.c_void_p, ctypes.c_void_p], [ctypes.c_void_p]
    source = carbon.TISCopyCurrentASCIICapableKeyboardLayoutInputSource()
    data = source and carbon.TISGetInputSourceProperty(source, ctypes.c_void_p.in_dll(carbon, "kTISPropertyUnicodeKeyLayoutData"))
    if not data:
        return
    layout, kind = ctypes.c_void_p(carbon.CFDataGetBytePtr(data)), carbon.LMGetKbdType()
    for code in range(50, -1, -1):
        dead, length, text = ctypes.c_uint32(0), ctypes.c_ulong(0), (ctypes.c_uint16 * 4)()
        if not carbon.UCKeyTranslate(layout, ctypes.c_uint16(code), ctypes.c_uint16(3), ctypes.c_uint32(0), ctypes.c_uint32(kind), ctypes.c_uint32(1),
                                     ctypes.byref(dead), ctypes.c_ulong(4), ctypes.byref(length), text) and length.value == 1 and chr(text[0]).isalnum():
            LETTERS[chr(text[0])] = code


def _post(event: Any, pid: int) -> None:
    if pid:
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGEventSourceUserData, AGENTS)
        Quartz.CGEventPostToPid(pid, event)
    else:
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def keys(names: list[str], pid: int = 0) -> None:
    """Hold these down together. With ``pid`` only that app gets them, else they come from the real keyboard."""
    held, last = names[:-1], names[-1]
    code = CODES.get(last, LETTERS.get(last))
    if code is None or not set(held) <= FLAGS.keys():
        raise Gone("This keyboard does not have one of those keys.")
    flags = sum(FLAGS[name] for name in held)
    strokes = [(code, True), (code, False)]
    if not pid:
        strokes = [*((HELD[n], True) for n in held), *strokes, *((HELD[n], False) for n in reversed(held))]
    for which, down in strokes:
        event = Quartz.CGEventCreateKeyboardEvent(None, which, down)
        Quartz.CGEventSetFlags(event, flags if which == code or down else 0)
        _post(event, pid)
        time.sleep(0.01)


def type_text(text: str, pid: int = 0) -> None:
    """Any text, also what the user's keyboard does not have."""
    for char in text:
        code, flags = {"\n": (36, Quartz.kCGEventFlagMaskShift if pid else 0), "\t": (48, 0)}.get(char, (0, 0))  # Enter alone would send a form
        for down in (True, False):
            event = Quartz.CGEventCreateKeyboardEvent(None, code, down)
            Quartz.CGEventSetFlags(event, flags)
            if not code:
                Quartz.CGEventKeyboardSetUnicodeString(event, len(char.encode("utf-16-le")) // 2, char)
            _post(event, pid)
        time.sleep(0.004)


@contextlib.contextmanager
def pool() -> Iterator[None]:
    with objc.autorelease_pool():
        yield


@functools.cache
def own_family() -> frozenset[int]:
    return frozenset({os.getpid(), os.getppid()})
