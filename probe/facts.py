"""Temporary: what happens on this Mac?"""
import os, subprocess, sys, threading, time, traceback
from http.server import ThreadingHTTPServer
sys.path[:0] = ["backend", "backend/tests"]
from shop import Shop
from panechorus.desktop import get_desktop, mac as m, mac_system as mac
def part(f, *a):
    print(f"\n===== {f.__name__} {a}", flush=True); t = time.time()
    try: f(*a)
    except Exception: traceback.print_exc(file=sys.stdout)
    print(f"({time.time() - t:.1f} s)", flush=True)
server = ThreadingHTTPServer(("127.0.0.1", 0), Shop); threading.Thread(target=server.serve_forever, daemon=True).start(); shop = f"http://127.0.0.1:{server.server_port}"
d = get_desktop()
def help_page(place):
    sys.path.insert(0, "demo"); import kiteshop
    m.APPS["browser"] = ["Google Chrome"] if place != "safari" else ["Safari"]; w = d.open_url(kiteshop.start() + "/help")
    if place == "minimized": mac.put(d._frames[w.handle][1], "AXMinimized", True); time.sleep(1.5)
    page, view = d._page(w.handle); print("view", view, "page", mac.ask(page, "AXPosition"), mac.ask(page, "AXSize"), mac.ask(page, "AXFrame"))
    for ref, words, box in d._whole_page(page): print("  ", words[:30], box, "raw", mac.ask(ref, "AXPosition"), mac.ask(ref, "AXSize"), mac.ask(ref, "AXFrame"), mac.ask(ref, "AXRole"))
    for n in range(4):
        s = d.snapshot(w.handle, "t"); print("above/below", s.above, s.below, [e.name[:20] for e in s.elements][-5:]); print("  ", d.scroll(w.handle, "down"), flush=True)
def lost_letters():
    """Where do letters of a user get lost who types in another window of the same app?"""
    from test_mac import Typing, editor
    for name, value in (("NSShowAppCentricOpenPanelInsteadOfUntitledFile", "false"), ("NSQuitAlwaysKeepsWindows", "false"), ("ApplePersistenceIgnoreState", "true")): subprocess.run(["defaults", "write", "com.apple.TextEdit", name, "-bool", value])
    keys = m.held_keys; real = keys.guard, keys.done
    theirs, mine = d.open_app("notepad"), d.open_app("notepad"); field = d._control("u", editor(d, mine, "u").index)[1]
    for turn in range(3):
        for how in ("nobody", "guard on and off", "agent without held keys", "agent"):
            d._bring_to_front(mine.handle); mac.put(field, "AXFocused", True); mac.put(field, "AXValue", ""); time.sleep(.4)
            keys.guard, keys.done = (lambda *a, **k: None, lambda *a: None) if how == "agent without held keys" else real
            typing, until, n = Typing(), time.time() + 5, 0
            while time.time() < until:
                n += 1
                if how == "guard on and off": keys.guard(7, mac.front_app(), False, wait=True); time.sleep(.05); keys.done(7)
                elif how != "nobody": d.write_text("t", editor(d, theirs).index, f"line {n} by the agent")
                time.sleep(.1)
            typed = typing.stop(); there = str(mac.ask(field, "AXValue")).lower(); other = str(mac.ask(d._control("t", editor(d, theirs).index)[1], "AXValue"))
            import difflib
            gone = [(op, a, typed[max(a - 6, 0):b + 6], there[max(c - 6, 0):e + 6]) for op, a, b, c, e in difflib.SequenceMatcher(None, typed, there, autojunk=False).get_opcodes() if op != "equal"]
            print(f"{how}: typed {len(typed)}, arrived {len(there)}, steps {n}", gone[:8], "the other window:", other[:40], flush=True)
JOBS = {"help": [(help_page, ""), (help_page, "minimized")], "letters": [(lost_letters,)]}
if len(sys.argv) < 2:
    for name in JOBS: print(f"\n######## {name}", "ended with", subprocess.run([sys.executable, __file__, name], timeout=200).returncode, flush=True)
else:
    for job in JOBS[sys.argv[1]]: part(*job)
    sys.stdout.flush(); os._exit(0)
