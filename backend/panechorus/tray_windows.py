"""The icon next to the clock on Windows, and its messages, which Windows shows and keeps like those of any other app."""

from __future__ import annotations

import ctypes
import io
import queue
import threading
from ctypes import wintypes
from typing import Any, Callable

from PIL import Image

from .tray import NAME, menu, picture, portrait

user32, shell32, kernel32 = (ctypes.WinDLL(name, use_last_error=True) for name in ("user32", "shell32", "kernel32"))  # own copies, so these types affect no other module
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
EVENT, WORK = 0x8001, 0x8002  # messages of our own
SELECT, KEY_SELECT, MESSAGE_CLICKED, CONTEXT_MENU, END_SESSION = 0x400, 0x401, 0x405, 0x7B, 0x16
ADD, MODIFY, DELETE, SET_VERSION = 0, 1, 2, 4


class _Class(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("procedure", WNDPROC), ("extra", ctypes.c_int), ("more", ctypes.c_int), ("instance", wintypes.HINSTANCE),
                ("icon", wintypes.HICON), ("cursor", wintypes.HANDLE), ("background", wintypes.HBRUSH), ("menu", wintypes.LPCWSTR), ("name", wintypes.LPCWSTR)]


class _Icon(ctypes.Structure):  # NOTIFYICONDATAW
    _fields_ = [("size", wintypes.DWORD), ("window", wintypes.HWND), ("id", wintypes.UINT), ("flags", wintypes.UINT), ("message", wintypes.UINT), ("icon", wintypes.HICON),
                ("tip", wintypes.WCHAR * 128), ("state", wintypes.DWORD), ("mask", wintypes.DWORD), ("text", wintypes.WCHAR * 256), ("version", wintypes.UINT),
                ("title", wintypes.WCHAR * 64), ("kind", wintypes.DWORD), ("guid", wintypes.DWORD * 4), ("picture", wintypes.HICON)]


for function, result, *arguments in (
    (user32.DefWindowProcW, LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM),
    (user32.CreateWindowExW, wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, *[ctypes.c_int] * 4,
     wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p),
    (user32.RegisterClassW, wintypes.ATOM, ctypes.POINTER(_Class)),
    (user32.PostMessageW, wintypes.BOOL, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM),
    (user32.DestroyWindow, wintypes.BOOL, wintypes.HWND),
    (user32.CreateIconFromResourceEx, wintypes.HICON, ctypes.c_char_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD, ctypes.c_int, ctypes.c_int, wintypes.UINT),
    (user32.DestroyIcon, wintypes.BOOL, wintypes.HICON),
    (user32.CreatePopupMenu, wintypes.HMENU),
    (user32.AppendMenuW, wintypes.BOOL, wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR),
    (user32.SetMenuDefaultItem, wintypes.BOOL, wintypes.HMENU, wintypes.UINT, wintypes.UINT),
    (user32.TrackPopupMenu, ctypes.c_int, wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, ctypes.c_void_p),
    (user32.DestroyMenu, wintypes.BOOL, wintypes.HMENU),
    (user32.SetForegroundWindow, wintypes.BOOL, wintypes.HWND),
    (user32.ShowWindow, wintypes.BOOL, wintypes.HWND, ctypes.c_int),
    (user32.IsIconic, wintypes.BOOL, wintypes.HWND),
    (user32.IsWindowVisible, wintypes.BOOL, wintypes.HWND),
    (user32.FindWindowExW, wintypes.HWND, wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR),
    (user32.GetClassNameW, ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int),
    (shell32.Shell_NotifyIconW, wintypes.BOOL, wintypes.DWORD, ctypes.POINTER(_Icon)),
    (kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR),
):
    function.restype, function.argtypes = result, arguments


def _icon(image: Image.Image) -> int:
    png = io.BytesIO()
    image.save(png, "PNG")
    return user32.CreateIconFromResourceEx(png.getvalue(), len(png.getvalue()), True, 0x00030000, image.width, image.height, 0) or 0


class WindowsTray:
    def __init__(self, do: Callable[[str], None]) -> None:
        self._do = do
        self._queue: queue.Queue = queue.Queue()
        self._line, self._asks, self._paused = "", False, False
        self._last, self._pictures = "", [0, 0]  # the message on the screen, and the pictures that Windows shows now
        self.there = False
        self.handle, ready = 0, threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready,), name="tray", daemon=True)
        self._thread.start()
        ready.wait(5)
        if not self.handle:
            raise OSError("Windows did not make a window for it.")

    def state(self, line: str, asks: bool, paused: bool) -> None:
        self._later(self._show_state, line, asks, paused)

    def notify(self, key: str, title: str, text: str, agent: dict) -> None:
        self._later(self._show_message, key, title, text, agent)

    def forget(self, key: str) -> None:
        self._later(self._hide_message, key)

    def close(self) -> None:
        self._later(user32.DestroyWindow, self.handle)
        self._thread.join(timeout=2)

    def _later(self, work: Callable, *arguments: Any) -> None:
        self._queue.put((work, arguments))
        user32.PostMessageW(self.handle, WORK, 0, 0)

    # Everything below runs on the thread of the icon.
    def _run(self, ready: threading.Event) -> None:
        self._procedure = WNDPROC(self._message)  # it has to stay alive
        here = kernel32.GetModuleHandleW(None)
        # Every copy has its own name, as tests start more than one in a program.
        name = f"PaneChorusTray{id(self)}"
        user32.RegisterClassW(ctypes.byref(_Class(procedure=self._procedure, instance=here, name=name)))
        self._again = user32.RegisterWindowMessageW("TaskbarCreated")
        # Not a message-only window: those do not hear that the taskbar has started again.
        self.handle = user32.CreateWindowExW(0x80, name, NAME, 0x80000000, 0, 0, 0, 0, None, None, here, None) or 0
        if self.handle:
            self._add()
        ready.set()
        message = wintypes.MSG()
        while self.handle and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))

    def _data(self, flags: int, **more: Any) -> _Icon:
        return _Icon(size=ctypes.sizeof(_Icon), window=self.handle, id=1, flags=flags, **more)

    def _tell(self, what: int, data: _Icon) -> bool:
        return bool(shell32.Shell_NotifyIconW(what, ctypes.byref(data)))

    def _look(self) -> _Icon:
        size = max(user32.GetSystemMetrics(49), 16)
        old, self._pictures[0] = self._pictures[0], _icon(picture(size, self._asks, self._paused))
        if old:
            user32.DestroyIcon(old)
        return self._data(0x1 | 0x2 | 0x4 | 0x80, message=EVENT, icon=self._pictures[0], tip=f"{NAME}\n{self._line}"[:127].strip())

    def _add(self) -> None:
        look = self._look()
        # Windows says "the taskbar is new" after a change of the screen's scaling as well, and then the icon is still there.
        self.there = self._tell(ADD, look) or self._tell(MODIFY, look)
        self._tell(SET_VERSION, self._data(0, version=4))

    def _show_state(self, line: str, asks: bool, paused: bool) -> None:
        self._line, self._asks, self._paused = line, asks, paused
        if not self._tell(MODIFY, self._look()):
            self._add()  # the taskbar was not ready before

    def _show_message(self, key: str, title: str, text: str, agent: dict) -> None:
        old, self._pictures[1] = self._pictures[1], _icon(portrait(agent, 64))
        self._last = key
        # With a large picture of our own, and none while the user does not want to be disturbed.
        self._tell(MODIFY, self._data(0x10, title=title[:63], text=text[:255], kind=0x4 | 0x20 | 0x80, picture=self._pictures[1]))
        if old:
            user32.DestroyIcon(old)

    def _hide_message(self, key: str) -> None:
        if key == self._last:
            self._last = ""
            self._tell(MODIFY, self._data(0x10))

    def _message(self, window: int, message: int, first: int, second: int) -> int:
        try:
            if message == WORK:
                while not self._queue.empty():
                    work, arguments = self._queue.get()
                    work(*arguments)
                return 0
            if message == EVENT:
                what = second & 0xFFFF
                if what in (SELECT, KEY_SELECT, MESSAGE_CLICKED):
                    self._do("open")
                elif what == CONTEXT_MENU:
                    self._menu(ctypes.c_int16(first & 0xFFFF).value, ctypes.c_int16(first >> 16 & 0xFFFF).value)
                return 0
            if message == self._again:
                self._add()
            elif message == END_SESSION and first:
                self._do("quit")
            elif message == 0x2:  # destroyed
                self._tell(DELETE, self._data(0))
                user32.PostQuitMessage(0)
                return 0
        except Exception as exc:  # it must never reach Windows
            print(f"Note: the icon next to the clock had a problem: {exc}", flush=True)
        return user32.DefWindowProcW(window, message, first, second)

    def _menu(self, x: int, y: int) -> None:
        shown, rows = user32.CreatePopupMenu(), menu(self._line, self._paused)
        for number, (says, does) in enumerate(rows, 1):
            user32.AppendMenuW(shown, 0 if does else 0x1 if says else 0x800, number, says.replace("&", "&&") or None)
        user32.SetMenuDefaultItem(shown, next(n for n, row in enumerate(rows, 1) if row[1] == "open"), False)
        user32.SetForegroundWindow(self.handle)  # or the menu would stay when the user clicks somewhere else
        chosen = user32.TrackPopupMenu(shown, 0x100 | 0x2, x, y, 0, self.handle, None)  # it returns what was chosen
        user32.PostMessageW(self.handle, 0, 0, 0)
        user32.DestroyMenu(shown)
        if chosen:
            self._do(rows[chosen - 1][1])


def raise_window() -> bool:
    """The window of a browser that shows only PaneChorus. It has exactly this title, while others can begin with it, such as an editor."""
    handle, kind = None, ctypes.create_unicode_buffer(64)
    while handle := user32.FindWindowExW(None, handle, None, NAME):
        user32.GetClassNameW(handle, kind, 64)
        if user32.IsWindowVisible(handle) and kind.value.startswith(("Chrome_WidgetWin", "MozillaWindowClass")):
            if user32.IsIconic(handle):
                user32.ShowWindow(handle, 9)
            return bool(user32.SetForegroundWindow(handle))
    return False
