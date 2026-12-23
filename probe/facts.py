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
def slow_chrome():
    m.APPS["browser"] = ["Google Chrome"]; w = d.open_url(shop); frame = d._frames[w.handle][1]; mac.put(frame, "AXMinimized", True); time.sleep(1.5)
    for again in range(3):
        s = d.snapshot(w.handle, "t"); f = {e.name: d._controls["t"][1][e.index][0] for e in s.elements}; ref = f["Note"]; t = time.time()
        if again < 2: print("put", mac.put(ref, "AXValue", f"text {again}"))
        else:
            with d._told_it_has_focus(w.handle) as pid: print("focus", mac.put(ref, "AXFocused", True)); time.sleep(.3); print(mac.ask(ref, "AXFocused")); mac.type_text("typed", pid); time.sleep(.5)
        for wait in (.1, .5, 1, 2):
            time.sleep(wait); print("  ", round(time.time() - t, 1), "same ref", repr(mac.ask(ref, "AXValue")), "characters", mac.ask(ref, "AXNumberOfCharacters"), "looked again", [e.value for e in d.snapshot(w.handle, "x").elements if e.name == "Note"], "minimized", mac.ask(frame, "AXMinimized"), flush=True)
JOBS = {"help": [(help_page, ""), (help_page, "minimized"), (help_page, "safari")], "slow": [(slow_chrome,)]}
if len(sys.argv) < 2:
    for name in JOBS: print(f"\n######## {name}", "ended with", subprocess.run([sys.executable, __file__, name], timeout=200).returncode, flush=True)
else:
    for job in JOBS[sys.argv[1]]: part(*job)
    sys.stdout.flush(); os._exit(0)
