"""Temporary: which letters of the user get lost on Windows, and when?"""
import ctypes, difflib, subprocess, sys, tempfile, threading, time
from ctypes import wintypes
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path[:0] = ["backend", "backend/tests"]
from shop import Shop
from test_windows import USERS_WINDOW
from panechorus.desktop import windows as w
user32 = ctypes.windll.user32
class Info(ctypes.Structure): _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD), *((n, wintypes.HWND) for n in "active focus capture menu move caret".split()), ("rect", wintypes.RECT)]
server = ThreadingHTTPServer(("127.0.0.1", 0), Shop); threading.Thread(target=server.serve_forever, daemon=True).start(); shop = f"http://127.0.0.1:{server.server_port}"
place = Path(tempfile.mkdtemp()); w.WHILE_COVERED += [f"--user-data-dir={place}\\profile", "--test-type"]
d = w.WindowsDesktop(); d._com(); client = w.auto.uiautomation._AutomationClient.instance() if hasattr(w.auto, "uiautomation") else w.auto._AutomationClient.instance(); core = client.UIAutomationCore
try: two = client.IUIAutomation.QueryInterface(core.IUIAutomation2); print("the usual client knows AutoSetFocus:", two.AutoSetFocus)
except Exception as e:
    print("the usual client does not know it", repr(e)[:90])
    if sys.argv[2] == "off":
        import comtypes.client
        two = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=core.IUIAutomation2); print("the newer one:", two.AutoSetFocus); client.IUIAutomation = two; client.ViewWalker = two.RawViewWalker
if sys.argv[2] == "off": two.AutoSetFocus = False; print("now", two.AutoSetFocus)
windows = [d.open_url(f"{shop}/search?q=kite&sort=size") for _ in "ab"]; saved = place / "typed.txt"
mine = subprocess.Popen([sys.executable, "-c", USERS_WINDOW, str(saved)]); time.sleep(4); users = w._front(); print("user", users, w._title(users)); thread = user32.GetWindowThreadProcessId(wintypes.HWND(users), None)
begun = time.monotonic(); clock = lambda: round(time.monotonic() - begun, 4)
done, steps, fronts, gives, typed = threading.Event(), [], [], [], []
give = w._give_focus_back
def given(p): t = clock(); give(p); gives.append((t, clock()))
w._give_focus_back = given
def eyes():
    last = None
    while not done.is_set():
        info = Info(); info.size = ctypes.sizeof(Info); user32.GetGUIThreadInfo(thread, ctypes.byref(info)); now = (w._front(), info.active or 0, info.focus or 0)
        if now != last: fronts.append((clock(), now)); last = now
        time.sleep(0.0005)
def work(owner, window, does):
    while not done.is_set():
        for name, step in does:
            t = clock()
            try: step(owner, window)
            except Exception as e: name += repr(e)[:80]
            steps.append((t, clock(), owner, name))
def follow(o, x):
    links = [e.index for e in d.snapshot(x.handle, o).elements if e.type == "Hyperlink"]
    if links: d.click(o, links[0], False, 28)
mode = sys.argv[1]
does = {"scroll": [[("down", lambda o, x: d.scroll(x.handle, "down")), ("top", lambda o, x: d.scroll(x.handle, "top"))]], "links": [[("link", follow), ("back", lambda o, x: d.press_keys(x.handle, "alt+left"))]]}
does["none"] = []; does["both"] = does["scroll"] + does["links"]
threads = [threading.Thread(target=work, args=(str(n), windows[n], job)) for n, job in enumerate(does[mode])]
threading.Thread(target=eyes, daemon=True).start(); [t.start() for t in threads]
while clock() < 40:
    c = "abcdefghijklmnopqrstuvwxyz"[len(typed) % 26]; key = ord(c.upper()); typed.append((clock(), c)); user32.keybd_event(key, 0, 0, 0); user32.keybd_event(key, 0, 2, 0); time.sleep(0.03)
done.set(); [t.join() for t in threads]; ended = clock(); time.sleep(1); early = len(saved.read_text()); same = 0
while same < 15 and clock() < ended + 60:
    n = len(saved.read_text()); time.sleep(0.2); same = same + 1 if len(saved.read_text()) == n else 0
print("after 1 s", early, "| after", round(clock() - ended, 1), "s", len(saved.read_text()), "of", len(typed))
text, all_ = saved.read_text(), "".join(c for _, c in typed); lost = []
for op, a, b, *_ in difflib.SequenceMatcher(None, all_, text, autojunk=False).get_opcodes():
    if op in ("delete", "replace"): lost += range(a, b)
away = [(t, fronts[i + 1][0] if i + 1 < len(fronts) else 99, f) for i, (t, f) in enumerate(fronts) if f[0] != users]; nofocus = [(t, fronts[i + 1][0] if i + 1 < len(fronts) else 99, f) for i, (t, f) in enumerate(fronts) if f[0] == users and not f[2]]
print(mode, sys.argv[2], "MISSING", len(all_) - len(text), "typed", len(all_), "lost", len(lost), "| away", len(away), "times,", round(sum(b - a for a, b, _ in away), 3), "s, longest", max((round(b - a, 3) for a, b, _ in away), default=0), "| in front but without focus", len(nofocus), "times,", round(sum(b - a for a, b, _ in nofocus), 3), "s, longest", max((round(b - a, 3) for a, b, _ in nofocus), default=0), "| given back", len(gives), "| steps", len(steps))
names = lambda f: tuple(w._title(x)[:18] if x != users else "USER" for x in f)
for i in lost[:3]:
    t = typed[i][0]; print("LOST", t, [(round(a - t, 3), round(b - t, 3)) for a, b in gives if abs(a - t) < .08][:3], "fronts", [(round(a - t, 3), names(f)) for a, f in fronts if -.06 < a - t < .04][:7], "step", [s for s in steps if s[0] <= t <= s[1]])
mine.kill()
