"""Temporary: what happens on this Mac?"""
import os, subprocess, sys, threading, time, traceback
from http.server import ThreadingHTTPServer
sys.path[:0] = ["backend", "backend/tests"]
from shop import Shop
from panechorus.desktop import get_desktop, mac as m, mac_system as mac
import ast
d = get_desktop(); print(d.available, d.note, flush=True)
def part(f):
    print(f"\n===== {f.__name__}", flush=True); t = time.time()
    try: f()
    except Exception: traceback.print_exc(file=sys.stdout)
    print(f"({time.time() - t:.1f} s)", flush=True)
sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout
def letter():
    code = next(n.value.value for n in ast.parse(open("backend/tests/test_mac.py").read()).body if isinstance(n, ast.Assign) and n.targets[0].id == "USER_APP")
    for name, text in (("as it is", code), ("target", code.replace("def save(_timer):", "def save(_timer):\n    print('saving', flush=True)").replace("repeats_block_(0.05", "repeats_block_(0.5"))):
        path = f"/tmp/{len(name)}.txt"; p = subprocess.Popen([sys.executable, "-c", text, path, "Letter by the user"], stdout=sys.stdout, stderr=sys.stdout)
        for _ in range(8): time.sleep(0.5); print(name, os.path.exists(path), os.path.exists(path + "~"), "front", mac.front_app() == p.pid, "ends", p.poll(), flush=True)
        if not os.path.exists(path): print(sh(f"sample {p.pid} 1 -mayDie | head -60"))
        p.kill()
server = ThreadingHTTPServer(("127.0.0.1", 0), Shop); threading.Thread(target=server.serve_forever, daemon=True).start(); shop = f"http://127.0.0.1:{server.server_port}"
def chrome():
    m.APPS["browser"] = ["Google Chrome"]
    m.PATIENCE = 90
    for _ in range(3): t = time.time(); w = d.open_url(shop); print("opened", w, round(time.time() - t, 1), flush=True)
    s = d.snapshot(w.handle, "t"); note = next(e for e in s.elements if e.name == "Note"); ref = d._controls["t"][1][note.index][0]; print(note, mac.actions(ref))
    for text in ("one line", "two\nlines", "ünïcode ✓ {x}"):
        with d._told_it_has_focus(w.handle) as pid:
            print("focus", mac.put(ref, "AXFocused", True)); time.sleep(.2); print(mac.ask(ref, "AXFocused")); mac.keys(["cmd", "a"], pid); mac.type_text(text, pid)
            for _ in range(5): time.sleep(.2); print(repr(mac.ask(ref, "AXValue")), flush=True)
def safari():
    m.APPS["browser"] = ["Safari"]; print(os.path.realpath("/Applications/Safari.app"), m._bundle(["Safari"]))
    t = time.time(); p = subprocess.run(["/usr/bin/open", "-g", "-a", "/Applications/Safari.app"], capture_output=True, text=True); print(p, round(time.time() - t, 1))
    for _ in range(12):
        time.sleep(1); pid = mac.running("/Applications/Safari.app"); print(round(time.time() - t, 1), pid, mac.program(pid), [(mac.number_of(w), mac.ask(w, "AXTitle"), mac.ask(w, "AXSubrole")) for w in (mac.ask(mac.app(pid), "AXWindows", ()) if pid else ())], flush=True)
    print([w for w in d.windows()])
    t = time.time(); w = d.open_url(shop); print("opened", w, round(time.time() - t, 1), flush=True)
    s = d.snapshot(w.handle, "t"); print([(e.type, e.name) for e in s.elements][:20]); print(d.write_text("t", next(e.index for e in s.elements if e.name == "Note"), "two\nlines"))
for f in (letter, chrome, safari): part(f)
print(sh("screencapture -x facts.png; ls -la facts.png"))
os._exit(0)
