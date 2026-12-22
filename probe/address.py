"""Temporary: which way to the address bar is certain on Windows, and which ones take the user's focus?"""
import ctypes, subprocess, sys, tempfile, threading, time
from ctypes import wintypes
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path[:0] = ["backend", "backend/tests"]
from shop import Shop
from test_windows import USERS_WINDOW
from panechorus.desktop import windows as w
auto, user32 = w.auto, ctypes.windll.user32
server = ThreadingHTTPServer(("127.0.0.1", 0), Shop); threading.Thread(target=server.serve_forever, daemon=True).start(); shop = f"http://127.0.0.1:{server.server_port}"
place = Path(tempfile.mkdtemp()); w.WHILE_COVERED += [f"--user-data-dir={place}\\profile", "--test-type"]
d = w.WindowsDesktop(); d._com(); win = d.open_url(f"{shop}/search?q=kite&sort=size"); h = win.handle
mine = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(place / "typed.txt")]); time.sleep(4); users = w._front(); print("user", w._title(users)); fronts = []
def eyes():
    last = None
    while True:
        now = w._front()
        if now != last: fronts.append(now); last = now
        time.sleep(0.001)
threading.Thread(target=eyes, daemon=True).start()
def bar():
    level = [auto.ControlFromHandle(h)]
    for _ in range(12):
        below = []
        for c in level:
            if c.ControlTypeName == "EditControl": return c
            if c.ControlTypeName != "DocumentControl": below += c.GetChildren()
        level = below[:200]
answer = ctypes.c_size_t(); tell = lambda m, v: user32.SendMessageTimeoutW(wintypes.HWND(h), m, v, 0, 2, 1000, ctypes.byref(answer))
def focused(c):
    try: return bool(c.HasKeyboardFocus)
    except Exception as e: return repr(e)[:40]
def keys():
    for m, v in ((w.WM_KEYDOWN, w.VK_RETURN), (w.WM_CHAR, 13), (w.WM_KEYUP, w.VK_RETURN)): user32.PostMessageW(wintypes.HWND(h), m, v, 0x001C0001 if m != w.WM_KEYUP else 0xC01C0001)
put = lambda c, url: c.GetPattern(auto.PatternId.ValuePattern).SetValue(url, waitTime=0.15)
def once(c, url): c.SetFocus(); put(c, url); saw = [focused(c)]; tell(w.WM_ACTIVATE, 1); tell(w.WM_SETFOCUS, 0); return saw + [focused(c)]
def twice(c, url): c.SetFocus(); time.sleep(.15); c.SetFocus(); put(c, url); saw = [focused(c)]; tell(w.WM_ACTIVATE, 1); tell(w.WM_SETFOCUS, 0); return saw + [focused(c)]
def told_first(c, url): tell(w.WM_ACTIVATE, 1); tell(w.WM_SETFOCUS, 0); c.SetFocus(); time.sleep(.1); saw = [focused(c)]; put(c, url); return saw + [focused(c)]
def told_again(c, url): c.SetFocus(); time.sleep(.15); put(c, url); tell(w.WM_ACTIVATE, 1); tell(w.WM_SETFOCUS, 0); saw = [focused(c)]; c.SetFocus(); time.sleep(.05); return saw + [focused(c)]
pid = w._pid(h)
for round_ in range(4):
    for way in (once, twice, told_first, told_again):
        good, notes = 0, []
        for n in range(4):
            links = [c for c in d._page(h).GetChildren()]; url = f"{shop}/search?q={way.__name__}{round_}{n}&sort=size"
            try:
                d.open_url  # the page itself has the focus, on its first link, like after a click
                s = d.snapshot(h, "p"); link = next(d._controls["p"][1][e.index] for e in s.elements if e.type == "Hyperlink")
                with w._user_keeps_focus(lambda f: w._pid(f) == pid, linger=0.3): link.SetFocus()
                time.sleep(.3); fronts.clear(); was = d._face(h)
                with w._user_keeps_focus(lambda f: w._pid(f) == pid, linger=0.2):
                    c = bar(); saw = way(c, url); keys(); d._loaded(h, was, 2.5)
                    if w._front() != h: tell(w.WM_KILLFOCUS, 0); tell(w.WM_ACTIVATE, 0)
                right = (d._face(h) or ("", "", ""))[2] == url; good += right; notes.append((right, *saw, sum(1 for f in fronts if f and w._pid(f) == pid)))
                if not right: notes.append(d._face(h)[0][:30]); d.open_url
                if not right and "item" in d._face(h)[2]: d.press_keys(h, "alt+left")
            except Exception as e: notes.append(repr(e)[:160])
        print(round_, way.__name__, "right", good, "of 4 | (right, focused before, focused at Enter, times in front)", notes, flush=True)
mine.kill()
