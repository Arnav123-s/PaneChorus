"""Start PaneChorus: ``python -m panechorus`` or the packaged app."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from . import voice

if len(sys.argv) == 3 and sys.argv[1] == "--voice":  # the voice program needs nothing of the rest, so it starts faster and stays small
    voice.serve(Path(sys.argv[2]))
    sys.exit()
if sys.argv[1:] == ["--overlay"]:  # the cursors on a Mac, see overlay_mac.py
    from .overlay_mac import serve

    serve()
    sys.exit()
if sys.argv[1:] == ["--keys"]:  # holds the user's keys for a moment on a Mac, see desktop/mac_keys.py
    from .desktop.mac_keys import serve

    serve()
    sys.exit()

from aiohttp import web

from . import mcp_bridge, tray
from .desktop import get_desktop
from .engine import Engine
from .overlay import create_overlay, has_x11
from .server import NEWS, QUIT, SOCKETS, UPDATES, WINDOW, create_app
from .store import Store, default_data_dir

DEFAULT_PORT = 4782


def ui_folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "ui"  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[2] / "dist"


def make_dpi_aware() -> None:
    """Without this, coordinates are wrong on scaled displays."""
    import ctypes

    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        ctypes.windll.shcore.SetProcessDpiAwareness(2)


def listen_for_stop_key(stop) -> None:
    """Ctrl+Alt+Esc stops every agent, whichever window is in front."""
    import ctypes
    from ctypes import wintypes

    if not ctypes.windll.user32.RegisterHotKey(None, 1, 0x4000 | 0x2 | 0x1, 0x1B):
        print("Note: Ctrl+Alt+Esc is taken by another app. Use the Stop all button.", flush=True)
        return
    message = wintypes.MSG()
    while ctypes.windll.user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        if message.message == 0x0312:
            stop()


def listen_for_stop_key_x11(stop) -> None:
    from Xlib import XK, X, display

    screen = display.Display()
    failed = []
    screen.set_error_handler(lambda error, _request: failed.append(error))
    escape = screen.keysym_to_keycode(XK.string_to_keysym("Escape"))
    for locks in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):  # also with Caps Lock or Num Lock on
        screen.screen().root.grab_key(escape, X.ControlMask | X.Mod1Mask | locks, False, X.GrabModeAsync, X.GrabModeAsync)
    screen.sync()
    if failed:
        print("Note: Ctrl+Alt+Esc is taken by another app. Use the Stop all button.", flush=True)
    while True:
        if screen.next_event().type == X.KeyPress:
            stop()


def open_window(url: str) -> None:
    """Show the UI as an app window. Every Windows 10/11 PC has Edge; elsewhere any browser of the Chrome family can do it."""
    if sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium", "Vivaldi"):
            if (path := Path(f"/Applications/{name}.app/Contents/MacOS/{name}")).exists():
                subprocess.Popen([str(path), f"--app={url}", "--window-size=1320,900", "--no-first-run"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                return
        webbrowser.open(url)
        return
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "brave-browser", "microsoft-edge") if sys.platform != "win32" else ():
        if path := shutil.which(name):
            subprocess.Popen([path, f"--app={url}", "--window-size=1320,900", "--no-first-run"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return
    for base in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        edge = Path(os.environ.get(base, "")) / "Microsoft/Edge/Application/msedge.exe"
        if os.environ.get(base) and edge.exists():
            subprocess.Popen([str(edge), f"--app={url}", "--window-size=1320,900", "--no-first-run"])
            return
    webbrowser.open(url)


def write_down() -> bool:
    """The packaged app has no console on Windows. What it would say there goes into a file. False if there is a console."""
    if sys.stdout is not None:
        return False
    path = default_data_dir() / "panechorus.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if path.exists() and path.stat().st_size < 1_000_000 else "w"
    sys.stdout = sys.stderr = open(path, mode, buffering=1, encoding="utf-8", errors="replace")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(prog="panechorus")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--no-window", action="store_true", help="do not open the app window")
    parser.add_argument("--dev", action="store_true", help="also accept the Vite dev server on port 5173")
    parser.add_argument("--mcp", action="store_true", help="used by other AI apps to hand tasks to a running PaneChorus")
    options = parser.parse_args()
    if options.mcp:
        mcp_bridge.serve()
        return

    alone = write_down()
    if sys.platform == "win32":
        make_dpi_aware()
        import ctypes

        # Below normal: when the PC is busy, the user's own apps go first. Commands started by agents inherit it.
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), 0x4000)
    else:
        if sys.platform.startswith("linux"):
            from .desktop.linux import guards_go_first

            guards_go_first()
            if getattr(sys, "frozen", False):
                # The package has its own libraries. Programs that agents start must use those of the system.
                before = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
                os.environ.pop("LD_LIBRARY_PATH", None)
                if before:
                    os.environ["LD_LIBRARY_PATH"] = before
        if sys.platform == "darwin":
            from .desktop.mac_keys import keys

            keys.start()  # it keeps the normal priority
        os.nice(5)
    # A fresh secret on every start. PANECHORUS_TOKEN exists for development and tests.
    token = os.environ.pop("PANECHORUS_TOKEN", "") or secrets.token_urlsafe(32)
    url = f"http://127.0.0.1:{options.port}/#token={token}"

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform != "win32":
        # Else a restart right after quitting fails for a minute. On Windows this option would allow a second copy instead.
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind(("127.0.0.1", options.port))
    except OSError:
        if sys.platform == "win32":
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # the user started this one, and lets the first one come to the front
        if not options.no_window and mcp_bridge.show_window(options.port):
            return
        problem = f"Port {options.port} is in use. Is PaneChorus already running? Try --port {options.port + 1}."
        if alone:
            ctypes.windll.user32.MessageBoxW(None, problem, "PaneChorus", 0x30)
        sys.exit(problem)

    overlay = create_overlay()
    engine = Engine(Store(), get_desktop(), overlay)
    ports = {options.port} | ({5173} if options.dev else set())
    bridge_token = secrets.token_urlsafe(32)
    app = create_app(engine, token, ports, ui_folder(), bridge_token)

    def show() -> None:
        if not (app[SOCKETS] and tray.show_window()):
            open_window(url)

    if not options.no_window:
        app[WINDOW] = show
    link = mcp_bridge.connection_file(engine.store.directory)

    def leave():
        raise web.GracefulExit  # as with Ctrl+C

    leaving = []

    def quit_once():
        if not leaving:  # a second one would break off the tidying up of the first
            leaving.append(asyncio.get_running_loop().call_later(0.3, leave))  # after the answer

    app[QUIT] = app[UPDATES].quit = quit_once
    app[UPDATES].arguments = sys.argv[1:]

    async def ready(_app):
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        with os.fdopen(os.open(link, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            json.dump({"port": options.port, "token": bridge_token}, file)

        loop = asyncio.get_running_loop()
        listen = listen_for_stop_key if sys.platform == "win32" else listen_for_stop_key_x11 if has_x11() else None
        chosen = {"open": show, "pause": lambda: engine.pause_agent("all", True), "resume": lambda: engine.pause_agent("all", False),
                  "stop": engine.stop_all, "quit": app[QUIT]}
        app[NEWS].tray = tray.create_tray(overlay, lambda what: loop.call_soon_threadsafe(chosen[what]))
        app[NEWS].look()
        if listen:
            threading.Thread(target=listen, args=(lambda: loop.call_soon_threadsafe(engine.stop_all),), daemon=True).start()
        if options.no_window:
            print(f"PaneChorus is running at http://127.0.0.1:{options.port}", flush=True)
            if options.dev:
                print(f"Dev UI: http://127.0.0.1:5173/#token={token}", flush=True)
        else:
            print("PaneChorus is running. Its icon next to the clock opens the window again, and can also quit it.", flush=True)
            loop.call_later(0.5, open_window, url)

    async def gone(_app):
        link.unlink(missing_ok=True)

    app.on_startup.append(ready)
    app.on_cleanup.append(gone)
    web.run_app(app, sock=server, print=None, access_log=None, shutdown_timeout=3)  # request lines can carry the token


if __name__ == "__main__":
    main()
