"""Temporary: what happens on this Mac?"""
import os, subprocess, sys, threading, time, traceback
from http.server import ThreadingHTTPServer
sys.path[:0] = ["backend", "backend/tests"]
from shop import Shop
from panechorus.desktop import get_desktop, mac as m, mac_system as mac
d = get_desktop(); print(d.available, d.note, flush=True)
def part(f, *a):
    print(f"\n===== {f.__name__} {a}", flush=True); t = time.time()
    try: f(*a)
    except Exception: traceback.print_exc(file=sys.stdout)
    print(f"({time.time() - t:.1f} s)", flush=True)
sh = lambda c: subprocess.run(c, shell=True, capture_output=True, text=True).stdout
server = ThreadingHTTPServer(("127.0.0.1", 0), Shop); threading.Thread(target=server.serve_forever, daemon=True).start(); shop = f"http://127.0.0.1:{server.server_port}"
def first_start():
    c = "/Applications/Google Chrome.app"; t = time.time()
    p = subprocess.Popen([f"{c}/Contents/MacOS/Google Chrome", "--new-window", "--no-first-run", shop], stdout=-3, stderr=-3); last = None
    while time.time() - t < 150:
        pid = mac.running(c); now = (pid, mac.front_app() == pid, [(mac.number_of(w), mac.ask(w, "AXTitle"), mac.ask(w, "AXSubrole"), len(mac.children(w))) for w in (mac.ask(mac.app(pid), "AXWindows", ()) if pid else ())], [(w["kCGWindowNumber"], w["kCGWindowLayer"]) for w in __import__("Quartz").CGWindowListCopyWindowInfo(0, 0) if w["kCGWindowOwnerPID"] == pid])
        if now != last: print(round(time.time() - t, 1), now, flush=True); last = now
        if now[2] and now[2][0][1].startswith("Little"): break
        time.sleep(0.3)
def fields(w):
    s = d.snapshot(w.handle, "t"); return {e.name: d._controls["t"][1][e.index][0] for e in s.elements}
def title(w): return mac.ask(d._frames[w.handle][1], "AXTitle")
def bar_of(w):
    stack = [d._frames[w.handle][1]]; found = []
    while stack:
        e = stack.pop(0); role = mac.ask(e, "AXRole")
        if role == "AXWebArea": continue
        if role in ("AXTextField", "AXComboBox", "AXTextArea", "AXButton", "AXMenuButton"): found.append((role, mac.ask(e, "AXDescription"), mac.ask(e, "AXTitle"), mac.ask(e, "AXIdentifier"), str(mac.ask(e, "AXValue"))[:40], mac.actions(e), mac.can_put(e, "AXValue"), e))
        stack += mac.children(e)
    return found
def told(w, *names):
    pid = d._frames[w.handle][0]; mac.tell_focus(pid, w.handle, True); time.sleep(.05); [mac.keys(list(n), pid) for n in names]; time.sleep(.05)
    if mac.front_app() != pid: mac.tell_focus(pid, w.handle, False)
def look(name, w, what, before, t=2.5):
    end = time.time() + t
    while time.time() < end and title(w) == before: time.sleep(.05)
    print(f"   {name} {what}: title {before!r} -> {title(w)!r}", flush=True)
def web(name, place):
    m.APPS["browser"] = [name]; other = subprocess.Popen([sys.executable, "-c", "import AppKit; a=AppKit.NSApplication.sharedApplication(); a.setActivationPolicy_(0); w=AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((560,30),(300,150)),15,2,False); w.makeKeyAndOrderFront_(None); a.activateIgnoringOtherApps_(True); a.run()"])
    time.sleep(2); w = d.open_url(shop); mine = d.open_url(shop + "/item?name=mine&n=1") if place == "same" else None
    if mine: d._bring_to_front(mine.handle)
    if place == "minimized": print("minimize", mac.put(d._frames[w.handle][1], "AXMinimized", True)); time.sleep(1.5)
    print("focus", m._focus(), "agent's", d._frames[w.handle][0], w.handle, "mine", mine and mine.handle, flush=True)
    if place == "behind": [print("   ", x[:-1]) for x in bar_of(w)]
    f = fields(w)
    for n, text in (("Note", "two\nlines ünï ✓"), ("Search", "kite")): print(n, "actions", mac.actions(f[n]), "put", mac.put(f[n], "AXValue", text), flush=True); time.sleep(.3); print("   ", repr(mac.ask(f[n], "AXValue")), "focused", mac.ask(f[n], "AXFocused"), "front", m._focus(), flush=True)
    before = title(w)
    if "AXConfirm" in mac.actions(f["Search"]): print("confirm", mac.do(f["Search"], "AXConfirm")); look(name, w, "AXConfirm", before)
    if title(w) == before: print("AXFocused", mac.put(f["Search"], "AXFocused", True), mac.ask(f["Search"], "AXFocused")); told(w, ["enter"]); look(name, w, "told Enter", before)
    if title(w) == before: print("press Go", mac.do(f["Go"], "AXPress")); look(name, w, "Go", before)
    print("focus", m._focus()); before = title(w)
    back = next((x for x in bar_of(w) if x[0] in ("AXButton", "AXMenuButton") and any(b in str(x[1:4]).lower() for b in ("back",))), None); print("back", back and back[:-1])
    if back: print(mac.do(back[-1], "AXPress")); look(name, w, "Back button", before)
    if title(w) == before: told(w, ["cmd", "["]); look(name, w, "told cmd+[", before)
    before = title(w); bar = next((x for x in bar_of(w) if x[0] in ("AXTextField", "AXComboBox")), None); print("bar", bar and bar[:-1])
    if bar:
        print("put", mac.put(bar[-1], "AXValue", shop + "/item?name=red&n=5")); time.sleep(.2); print("   ", mac.ask(bar[-1], "AXValue"), mac.actions(bar[-1]))
        for a in ("AXConfirm", "AXPress"):
            if a in mac.actions(bar[-1]) and title(w) == before: print(a, mac.do(bar[-1], a)); look(name, w, a, before)
        if title(w) == before: print("AXFocused", mac.put(bar[-1], "AXFocused", True), mac.ask(bar[-1], "AXFocused"), mac.ask(bar[-1], "AXValue")); told(w, ["enter"]); look(name, w, "bar, told Enter", before)
        if title(w) == before: pid = d._frames[w.handle][0]; mac.tell_focus(pid, w.handle, True); time.sleep(.05); mac.keys(["cmd", "l"], pid); time.sleep(.15); mac.type_text(shop + "/item?name=red&n=6", pid); mac.keys(["enter"], pid); look(name, w, "cmd+L, typed", before)
    print("focus", m._focus(), "minimized", mac.ask(d._frames[w.handle][1], "AXMinimized"), mine and title(mine)); other.kill()
    subprocess.run(["pkill", "-9", "-f", f"/{name}.app/Contents/MacOS/"]); time.sleep(1.5)
def apps():
    for app in ("explorer", "settings", "calculator", "notepad"):
        t = time.time()
        try: w = d.open_app(app); print(app, w, round(time.time() - t, 1), flush=True)
        except Exception as e:
            print(app, repr(e), round(time.time() - t, 1), flush=True)
            for pid in {x["kCGWindowOwnerPID"] for x in mac.window_list(True)}: print("   ", pid, mac.program(pid), [(mac.number_of(x), mac.ask(x, "AXTitle"), mac.ask(x, "AXSubrole"), len(mac.children(x))) for x in mac.ask(mac.app(pid), "AXWindows", ())])
    os.makedirs("/tmp/things", exist_ok=True); open("/tmp/things/cake.txt", "w").write("x"); w = d.open_app("explorer", "/tmp/things"); time.sleep(2); s = d.snapshot(w.handle, "t"); print(w, [(e.type, e.name, e.value) for e in s.elements])
    stack = [(d._frames[w.handle][1], 0)]; n = 0
    while stack and n < 160:
        e, deep = stack.pop(); n += 1; print("  " * deep, mac.ask(e, "AXRole"), mac.ask(e, "AXSubrole"), repr(str(mac.ask(e, "AXTitle"))[:30]), repr(str(mac.ask(e, "AXDescription"))[:30]), repr(str(mac.ask(e, "AXValue"))[:30])); stack += [(c, deep + 1) for c in reversed(mac.children(e)[:12])]
for job in ((first_start,), (apps,), *((web, b, p) for b in ("Google Chrome", "Safari") for p in ("behind", "minimized", "same"))): part(*job)
print(sh("screencapture -x facts.png; ls -la facts.png"))
os._exit(0)
