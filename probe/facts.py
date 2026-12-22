"""Temporary: what happens on this Mac?"""
import ctypes, os, subprocess, sys, threading, time, traceback
from http.server import ThreadingHTTPServer
sys.path[:0] = ["backend", "backend/tests"]
import objc, Quartz
from shop import Shop
from panechorus.desktop import get_desktop, mac as m, mac_system as mac
def part(f, *a):
    print(f"\n===== {f.__name__} {a}", flush=True); t = time.time()
    try: f(*a)
    except Exception: traceback.print_exc(file=sys.stdout)
    print(f"({time.time() - t:.1f} s)", flush=True)
server = ThreadingHTTPServer(("127.0.0.1", 0), Shop); threading.Thread(target=server.serve_forever, daemon=True).start(); shop = f"http://127.0.0.1:{server.server_port}"
d = get_desktop(); LETTER = "import AppKit; a=AppKit.NSApplication.sharedApplication(); a.setActivationPolicy_(0); w=AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((560,30),(300,150)),15,2,False); w.makeKeyAndOrderFront_(None); a.activateIgnoringOtherApps_(True); a.run()"
def first_start(kill):
    c = "/Applications/Google Chrome.app"
    if kill: subprocess.run(["pkill", kill, "-f", "/Google Chrome.app/Contents/MacOS/"]); time.sleep(3)
    t = time.time(); print("running before", mac.running(c)); subprocess.Popen([f"{c}/Contents/MacOS/Google Chrome", "--new-window", "--no-first-run", shop], stdout=-3, stderr=-3); last = None
    while time.time() - t < 45:
        pid = mac.running(c); now = (pid, [(mac.number_of(w), mac.ask(w, "AXTitle"), mac.ask(w, "AXSubrole"), len(mac.children(w)), [(mac.ask(x, "AXRole"), mac.ask(x, "AXTitle"), mac.ask(x, "AXValue")) for x in mac.children(w)][:6]) for w in (mac.ask(mac.app(pid), "AXWindows", ()) if pid else ())])
        if now != last: print(round(time.time() - t, 1), str(now)[:900], flush=True); last = now
        if now[1] and str(now[1][0][1]).startswith("Little"): break
        time.sleep(0.3)
sky = ctypes.CDLL("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight"); rt = ctypes.CDLL("/usr/lib/libobjc.dylib")
def post(way, pid, event):
    if way == "plain": Quartz.CGEventPostToPid(pid, event); return
    p = objc.pyobjc_id(event); sky.SLEventPostToPid.argtypes = [ctypes.c_int32, ctypes.c_void_p]
    if way == "signed":
        rt.objc_getClass.restype = rt.sel_registerName.restype = ctypes.c_void_p; rt.objc_getClass.argtypes = rt.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int32, ctypes.c_uint32)(("objc_msgSend", rt))
        record = ctypes.c_void_p.from_address(p + 24).value; cls = rt.objc_getClass(b"SLSEventAuthenticationMessage"); note = cls and record and send(cls, rt.sel_registerName(b"messageWithEventRecord:pid:version:"), record, pid, 0)
        if not note: print("   no note", cls, record); return
        sky.SLEventSetAuthenticationMessage.argtypes = [ctypes.c_void_p, ctypes.c_void_p]; sky.SLEventSetAuthenticationMessage(p, note)
    sky.SLEventPostToPid(pid, p)
def stroke(way, pid, code, flags=0, text=""):
    for down in (True, False):
        e = Quartz.CGEventCreateKeyboardEvent(None, code, down); Quartz.CGEventSetFlags(e, flags)
        if text: Quartz.CGEventKeyboardSetUnicodeString(e, 1, text)
        post(way, pid, e); time.sleep(.01)
def keys_to_chrome(way):
    m.APPS["browser"] = ["Google Chrome"]; other = subprocess.Popen([sys.executable, "-c", LETTER]); time.sleep(2); w = d.open_url(shop); pid, frame = d._frames[w.handle]
    s = d.snapshot(w.handle, "t"); f = {e.name: d._controls["t"][1][e.index][0] for e in s.elements}; field = f["Search"]
    with d._told_it_has_focus(w.handle):
        print("focused", mac.put(field, "AXFocused", True)); time.sleep(.2); print(mac.ask(field, "AXFocused"), "front", m._focus(), "it", (pid, w.handle))
        for code, text in ((0, ""), (11, ""), (0, "ü")): stroke(way, pid, code, 0, text)
        for _ in range(4): time.sleep(.25); print("   value", repr(mac.ask(field, "AXValue")))
        stroke(way, pid, 36); time.sleep(1.5); print("   after Enter", mac.ask(frame, "AXTitle"))
        stroke(way, pid, 37, Quartz.kCGEventFlagMaskCommand); time.sleep(.3); bar = mac.ask(mac.app(pid), "AXFocusedUIElement"); print("   cmd+L ->", bar and (mac.ask(bar, "AXRole"), mac.ask(bar, "AXDescription")))

    stack = [(frame, ())]
    while stack:
        e, over = stack.pop(0); role = mac.ask(e, "AXRole")
        if role == "AXWebArea": continue
        if mac.ask(e, "AXDescription") in ("Back", "Address and search bar"): print("  ", mac.ask(e, "AXDescription"), "in", over)
        stack += [(c, (*over, role)) for c in mac.children(e)]
    print("front", m._focus()); other.kill()
def asleep(flags):
    subprocess.run(["pkill", "-TERM", "-f", "/Google Chrome.app/Contents/MacOS/Google Chrome"]); time.sleep(4); m.APPS["browser"] = ["Google Chrome"]; keep = list(m.WHILE_COVERED); m.WHILE_COVERED[:] = keep if flags else keep[:1]
    w = d.open_url(shop); m.WHILE_COVERED[:] = keep; frame = d._frames[w.handle][1]; mac.put(frame, "AXMinimized", True); time.sleep(2); s = d.snapshot(w.handle, "t"); f = {e.name: d._controls["t"][1][e.index][0] for e in s.elements}; print(list(f))
    t = time.time(); print("put", mac.put(f["Search"], "AXValue", "kite")); last = None
    while time.time() - t < 5:
        now = mac.ask(f["Search"], "AXValue")
        if now != last: print("  ", round(time.time() - t, 2), repr(now)); last = now
        time.sleep(.03)
    t = time.time(); print("Go", mac.do(f["Go"], "AXPress"))
    while time.time() - t < 6 and not str(mac.ask(frame, "AXTitle")).startswith("kite"): time.sleep(.05)
    print("  ", round(time.time() - t, 2), mac.ask(frame, "AXTitle"), "minimized", mac.ask(frame, "AXMinimized"), "elements", len(d.snapshot(w.handle, "t").elements))
def safari(place):
    m.APPS["browser"] = ["Safari"]; other = subprocess.Popen([sys.executable, "-c", LETTER]); time.sleep(2); w = d.open_url(shop); mine = d.open_url(shop + "/item?name=mine&n=1") if place == "same" else None; pid, frame = d._frames[w.handle]
    if mine: d._bring_to_front(mine.handle)
    if place == "minimized": mac.put(frame, "AXMinimized", True); time.sleep(1.5)
    f = {e.name: d._controls["t"][1][e.index][0] for e in d.snapshot(w.handle, "t").elements}
    for name, text in (("Search", "red kite"), ("Note", "Dear shop,\nünïcode ✓\nBye")):
        field = f[name]; t = time.time(); say = lambda *a: print("  ", round(time.time() - t, 2), *a, "| focused", mac.ask(field, "AXFocused"), "value", repr(mac.ask(field, "AXValue")), "front", m._focus(), "minimized", mac.ask(frame, "AXMinimized"), flush=True)
        for first in (False, True):
            print(name, "AXValue first" if first else "only keys")
            if first: print("   put", mac.put(field, "AXValue", text)); time.sleep(.5); say("after put")
            with d._told_it_has_focus(w.handle):
                say("told"); mac.put(field, "AXFocused", True); time.sleep(.1); say("focused"); mac.keys(["cmd", "a"], pid); say("cmd+a"); mac.type_text(text, pid)
                for _ in range(6): say("typed"); time.sleep(.3)
            say("end")
    print("title", mac.ask(frame, "AXTitle")); other.kill(); subprocess.run(["pkill", "-TERM", "-f", "/Safari.app/Contents/MacOS/Safari"]); time.sleep(3)
def help_page(place):
    sys.path.insert(0, "demo"); import kiteshop
    m.APPS["browser"] = ["Google Chrome"]; w = d.open_url(kiteshop.start() + "/help")
    if place: mac.put(d._frames[w.handle][1], "AXMinimized", True); time.sleep(1.5)
    for n in range(3):
        page, view = d._page(w.handle); around = mac.ask(page, "AXParent"); s = d.snapshot(w.handle, "t"); whole = d._whole_page(page)
        print("window", s.window.rect, "page", m._box({k: mac.ask(page, k) for k in ("AXPosition", "AXSize")}), "in", mac.ask(around, "AXRole"), "view", view, "above/below", s.above, s.below, "parts", len(whole), [(t[:22], b) for _, t, b in whole][-4:], "elements", len(s.elements)); print("  ", d.scroll(w.handle, "down"), flush=True)
JOBS = {"help": [(help_page, ""), (help_page, "minimized")], "start": [(first_start, ""), (first_start, "-TERM"), (first_start, "-9")], "plain": [(keys_to_chrome, "plain")], "sky": [(keys_to_chrome, "sky")], "signed": [(keys_to_chrome, "signed")], "asleep": [(asleep, True), (asleep, False)], "safari": [(safari, p) for p in ("beside", "minimized", "same")]}
if len(sys.argv) < 2:
    for name in JOBS: print(f"\n######## {name}", "ended with", subprocess.run([sys.executable, __file__, name], timeout=200).returncode, flush=True)
else:
    for job in JOBS[sys.argv[1]]: part(*job)
    sys.stdout.flush(); os._exit(0)
