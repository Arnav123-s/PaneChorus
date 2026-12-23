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
def mouse_waits():
    """Does the mouse stand still while Chrome opens a window, and is it because of us?"""
    from test_mac import USER_APP, Typing
    m.APPS["browser"] = ["Google Chrome"]; chrome = m._bundle(["Google Chrome"]) + "/Contents/MacOS/Google Chrome"
    me = subprocess.Popen([sys.executable, "-c", USER_APP, "/tmp/me.txt", "My own work", "-ApplePersistenceIgnoreState", "YES"]); time.sleep(3)
    busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(3)]
    def plain(url): subprocess.Popen([chrome, "--new-window", "--no-first-run", url], stdout=-3, stderr=-3)
    def quit_chrome(): subprocess.run(["pkill", "-TERM", "-f", "MacOS/Google Chrome"]); time.sleep(3)
    def measure(name, work):
        mac.put(mac.app(me.pid), "AXFrontmost", True); time.sleep(.5); on, waits, sent = [True], [], []
        def hand():
            n = 0
            while on[0]:
                n += 1; at = (300 + n % 200, 500); t = time.time(); mac.move(*at); mac.type_text("x")
                while mac.pointer() != at and time.time() < t + 3: time.sleep(.002)
                waits.append((time.time() - t, round(t - began, 2))); time.sleep(.03)
        began = time.time(); h = threading.Thread(target=hand); h.start(); err = ""
        try: work()
        except Exception as e: err = repr(e)
        time.sleep(3); on[0] = False; h.join(); waits.sort(reverse=True)
        print(f"{name}: {len(waits)} moves, longest waits (s, when):", [(round(a, 3), b) for a, b in waits[:5]], "over 0.1 s:", sum(a > .1 for a, _ in waits), err, flush=True)
    try:
        measure("nothing happens", lambda: time.sleep(3))
        for turn in range(2):
            measure("Chrome starts by itself", lambda: (plain(shop), time.sleep(4))); measure("one more window by itself", lambda: (plain(shop), time.sleep(3))); quit_chrome()
            measure("an agent starts Chrome", lambda: d.open_url(shop)); measure("an agent opens one more window", lambda: d.open_url(shop)); quit_chrome()
        real = m.held_keys.guard; m.held_keys.guard = lambda *a, **k: None
        measure("an agent starts Chrome, without held keys", lambda: d.open_url(shop)); measure("one more, without held keys", lambda: d.open_url(shop)); m.held_keys.guard = real; quit_chrome()
    finally:
        for b in busy: b.kill()
        me.kill()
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
JOBS = {"mouse": [(mouse_waits,)], "letters": [(lost_letters,)]}
if len(sys.argv) < 2:
    for name in JOBS: print(f"\n######## {name}", "ended with", subprocess.run([sys.executable, __file__, name], timeout=200).returncode, flush=True)
else:
    for job in JOBS[sys.argv[1]]: part(*job)
    sys.stdout.flush(); os._exit(0)
