"""What does this Mac allow? Temporary."""
import os, subprocess, sys, time, traceback
def sh(c, t=60):
    r = subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t); return (r.stdout + r.stderr).strip()
def part(f):
    print(f"\n===== {f.__name__}", flush=True); t = time.time()
    try: f()
    except Exception: traceback.print_exc(file=sys.stdout)
    print(f"({time.time()-t:.1f} s)", flush=True)
import AppKit, Quartz, objc
from ApplicationServices import *
import ApplicationServices as AS
ws = AppKit.NSWorkspace.sharedWorkspace()
def front():
    AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.05))
    a = ws.frontmostApplication(); return a and f"{a.localizedName()} {a.processIdentifier()}"
def ax(e, n):
    err, v = AXUIElementCopyAttributeValue(e, n, None); return v if err == 0 else f"<err {err}>"
def put(e, n, v): return AXUIElementSetAttributeValue(e, n, v)
def tree(e, depth=0, most=60, out=None):
    out = [] if out is None else out
    if len(out) >= most or depth > 14: return out
    acts = AXUIElementCopyActionNames(e, None)
    out.append("  " * depth + f"{ax(e,'AXRole')} sub={ax(e,'AXSubrole')} title={ax(e,'AXTitle')!r} desc={ax(e,'AXDescription')!r} value={str(ax(e,'AXValue'))[:50]!r} acts={list(acts[1] or []) if acts[0]==0 else acts[0]}")
    kids = ax(e, "AXChildren")
    if not isinstance(kids, str):
        for k in kids or []: tree(k, depth + 1, most, out)
    return out
def cg():
    return [(w["kCGWindowNumber"], w["kCGWindowOwnerName"], w["kCGWindowOwnerPID"], w.get("kCGWindowName"), w["kCGWindowLayer"], dict(w["kCGWindowBounds"]))
            for w in CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements, 0)]
S = {}
def open_quietly(path, args=(), new=False, urls=()):
    c = AppKit.NSWorkspaceOpenConfiguration.configuration(); c.setActivates_(False); c.setAddsToRecentItems_(False); c.setCreatesNewApplicationInstance_(new); c.setArguments_(list(args))
    got = []
    app = AppKit.NSURL.fileURLWithPath_(path); done = lambda a, e: got.append((a, e))
    if urls: ws.openURLs_withApplicationAtURL_configuration_completionHandler_([AppKit.NSURL.URLWithString_(u) if ":" in u else AppKit.NSURL.fileURLWithPath_(u) for u in urls], app, c, done)
    else: ws.openApplicationAtURL_configuration_completionHandler_(app, c, done)
    end = time.time() + 20
    while not got and time.time() < end: AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(0.05))
    print("opened", path, got, "front", front()); return got[0][0].processIdentifier() if got and got[0][0] else 0
def find(e, role, n=0):
    if ax(e, "AXRole") == role: return e
    kids = ax(e, "AXChildren")
    for k in ([] if isinstance(kids, str) else kids or []):
        if n < 20 and (f := find(k, role, n + 1)): return f
PAGE = "<title>Shop</title><h1>Kites</h1><form action=/found><input name=q aria-label='Search the shop' oninput='document.title=this.value'><button>Search</button></form><a href='/two'>Second page</a><select aria-label=Color><option>Red<option>Blue</select><label><input type=checkbox> Gift</label>" + "<p>Line</p>" * 80 + "<h2>The end</h2>"
def serve():
    import http.server, threading
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self): self.send_response(200); self.send_header("content-type", "text/html"); self.end_headers(); self.wfile.write((PAGE if self.path == "/" else f"<title>At {self.path}</title><h1>{self.path}</h1>").encode())
        def log_message(self, *a): print("   GET", self.path, flush=True)
    threading.Thread(target=http.server.HTTPServer(("127.0.0.1", 8123), H).serve_forever, daemon=True).start()
USER = r"""
import AppKit
app = AppKit.NSApplication.sharedApplication(); app.setActivationPolicy_(0)
w = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((40, 40), (500, 200)), 15, 2, False); w.setTitle_("My own work")
f = AppKit.NSTextView.alloc().initWithFrame_(((0, 0), (500, 200))); w.setContentView_(f); w.makeKeyAndOrderFront_(None); w.makeFirstResponder_(f); app.activateIgnoringOtherApps_(True)
def save(_t): open("/tmp/mine.txt", "w").write(f.string())
AppKit.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.1, True, save); app.run()
"""

import ctypes, threading
lib = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"); sky = ctypes.CDLL("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight"); proc = ctypes.CDLL("/usr/lib/libproc.dylib")
class PSN(ctypes.Structure): _fields_ = [("hi", ctypes.c_uint32), ("lo", ctypes.c_uint32)]
def path_of(pid): b = ctypes.create_string_buffer(4096); proc.proc_pidpath(pid, b, 4096); return b.value.decode()
def carbon(getter=None):
    p, pid = PSN(), ctypes.c_int(); (getter or lib.GetFrontProcess)(ctypes.byref(p)); lib.GetProcessPID(ctypes.byref(p), ctypes.byref(pid)); return pid.value
def by_ax():
    e = AXUIElementCreateSystemWide(); a = ax(e, "AXFocusedApplication"); return a if isinstance(a, str) else AXUIElementGetPid(a, None)[1]
def by_ws(): a = ws.frontmostApplication(); return a and a.processIdentifier()
def by_list(): return next((w[2] for w in cg() if w[4] == 0), 0)
WAYS = dict(workspace=by_ws, carbon=carbon, skylight=lambda: carbon(sky._SLPSGetFrontProcess), ax=by_ax, list=by_list)
def in_thread(f):
    out = []; t = threading.Thread(target=lambda: out.append(f())); t.start(); t.join(); return out and out[0]
def fronts(note):
    def look():
        r = {}
        for n, w in WAYS.items():
            t = time.perf_counter()
            try: r[n] = (w(), round((time.perf_counter() - t) * 1000, 2))
            except Exception as e: r[n] = repr(e)
        return r
    print(note, in_thread(look), flush=True)
def psn_of(pid): p = PSN(); lib.GetProcessForPID(pid, ctypes.byref(p)); return p
def number(e): 
    f = {}; objc.loadBundleFunctions(objc.loadBundle("HIServices", {}, "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework"), f, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")]); return f["_AXUIElementGetWindow"](e, None)[1]
USER = r"""
import AppKit, sys
app = AppKit.NSApplication.sharedApplication(); app.setActivationPolicy_(0)
w = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(((40, 40), (400, 150)), 15, 2, False); w.setTitle_("My own work")
f = AppKit.NSTextView.alloc().initWithFrame_(((0, 0), (400, 150))); w.setContentView_(f); w.makeKeyAndOrderFront_(None); w.makeFirstResponder_(f); app.activateIgnoringOtherApps_(True)
def save(_t): open("/tmp/mine.txt", "w").write(f.string())
AppKit.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.05, True, save); app.run()
"""
def mine(): time.sleep(.2); return repr(open("/tmp/mine.txt").read())
def typed(words):
    for c in words:
        for down in (True, False):
            ev = CGEventCreateKeyboardEvent(None, 0, down); CGEventKeyboardSetUnicodeString(ev, 1, c); CGEventPost(kCGHIDEventTap, ev)
        time.sleep(.02)
    time.sleep(.2); print("   mine", mine(), "front", carbon(), flush=True)
def me():
    fronts("before"); S["me"] = subprocess.Popen([sys.executable, "-c", USER]); time.sleep(3); fronts(f"my window {S['me'].pid} should be in front"); typed("abc ")
def names():
    for pid in {w["kCGWindowOwnerPID"] for w in CGWindowListCopyWindowInfo(kCGWindowListOptionAll, 0)}: print(pid, path_of(pid))
    print(sh("sysctl kern.memorystatus_vm_pressure_level kern.memorystatus_level vm.swapusage; vm_stat | head -5"))
def activation():
    te = S["te"] = open_quietly("/System/Applications/TextEdit.app"); time.sleep(1); fronts("textedit opened quietly"); typed("def ")
    mine_pid = S["me"].pid; a = AXUIElementCreateApplication
    def slps(pid, win=0): return sky._SLPSSetFrontProcessWithOptions(ctypes.byref(psn_of(pid)), ctypes.c_uint32(win), ctypes.c_uint32(0x200))
    ways = {"AXFrontmost": lambda pid: put(a(pid), "AXFrontmost", True), "NSRunningApplication": lambda pid: AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid).activateWithOptions_(0),
            "all windows": lambda pid: AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid).activateWithOptions_(3), "SetFrontProcess": lambda pid: lib.SetFrontProcess(ctypes.byref(psn_of(pid))), "SLPS": slps}
    for n, w in ways.items():
        for who, pid in (("textedit", te), ("mine", mine_pid)):
            t = time.perf_counter(); r = in_thread(lambda: w(pid)); done = None
            while time.perf_counter() - t < 1.5 and done is None:
                if carbon() == pid: done = round((time.perf_counter() - t) * 1000)
                time.sleep(.002)
            print(n, who, "returned", r, "front after ms", done, "ax", in_thread(by_ax), flush=True); time.sleep(.3)
        if carbon() != mine_pid: put(a(mine_pid), "AXFrontmost", True); time.sleep(.5)
    typed("ghi ")
def event(pid, wid, kind, which):
    b = (ctypes.c_uint8 * 0xf8)(); b[4] = 0xf8; b[8] = kind
    if kind == 0x0d: b[0x8a] = which
    else:
        b[0x3a] = 0x10
        for i in range(0x20, 0x30): b[i] = 0xff
    ctypes.memmove(ctypes.addressof(b) + 0x3c, ctypes.byref(ctypes.c_uint32(wid)), 4); return sky.SLPSPostEventRecordTo(ctypes.byref(psn_of(pid)), b)
def tell(pid, wid, on=True, key=True):
    r = [event(pid, wid, 0x0d, 1 if on else 2)]
    if on and key: r += [event(pid, wid, 1, 0), event(pid, wid, 2, 0)]
    return r
def press(pid, text="", code=0, flags=0, sky_post=False, wid=0):
    for down in (True, False):
        ev = CGEventCreateKeyboardEvent(None, code, down); CGEventSetFlags(ev, flags)
        if text: CGEventKeyboardSetUnicodeString(ev, len(text), text)
        if wid: Quartz.CGEventSetIntegerValueField(ev, 51, wid)
        CGEventPostToPid(pid, ev); time.sleep(.005)
def windows_of(pid): w = ax(AXUIElementCreateApplication(pid), "AXWindows"); return [] if isinstance(w, str) else list(w or [])
def quiet_textedit():
    pid = S["te"]; w = windows_of(pid)[0]; area = find(w, "AXTextArea"); wid = number(w); app = AXUIElementCreateApplication(pid); print("window", wid, put(area, "AXValue", "start "), "focused", put(area, "AXFocused", True))
    press(pid, "1"); time.sleep(.3); print("1 plain", repr(ax(area, "AXValue")))
    for key in (False, True):
        print("tell", tell(pid, wid, True, key), "front", carbon(), "main/focused", ax(w, "AXMain"), ax(w, "AXFocused"), "ax says", by_ax()); press(pid, "2" if not key else "3"); time.sleep(.3); print("after", repr(ax(area, "AXValue")), "front", carbon()); typed("x")
    press(pid, "", 0, kCGEventFlagMaskCommand); time.sleep(.2); print("cmd+a selected", repr(ax(area, "AXSelectedText"))); press(pid, "", 36); time.sleep(.2); print("enter", repr(ax(area, "AXValue")))
    print("untell", tell(pid, wid, False)); press(pid, "4"); time.sleep(.3); print("after untell", repr(ax(area, "AXValue"))); typed("y")
def same_app():
    pid = S["te"]; print("one more window by menu"); app = AXUIElementCreateApplication(pid); bar = ax(app, "AXMenuBar"); item = next((e for e in every(bar) if ax(e, "AXTitle") == "New"), None); print(item and AXUIElementPerformAction(item, "AXPress")); time.sleep(1); print("front", carbon(), [(number(w), ax(w, "AXTitle"), ax(w, "AXMain")) for w in windows_of(pid)])
    a, b = windows_of(pid)[:2]; put(find(a, "AXTextArea"), "AXValue", ""); put(find(b, "AXTextArea"), "AXValue", ""); put(app, "AXFrontmost", True); time.sleep(.5); put(a, "AXMain", True); AXUIElementPerformAction(a, "AXRaise"); put(find(a, "AXTextArea"), "AXFocused", True); time.sleep(.4); show = lambda n: print(n, "user's", repr(ax(find(a, "AXTextArea"), "AXValue")), "agent's", repr(ax(find(b, "AXTextArea"), "AXValue")), "main", ax(a, "AXMain"), ax(b, "AXMain"), flush=True)
    typed("user "); show("typed"); put(find(b, "AXTextArea"), "AXFocused", True); time.sleep(.3); typed("u2 "); show("focused the agent's field"); put(a, "AXMain", True); AXUIElementPerformAction(a, "AXRaise"); put(find(a, "AXTextArea"), "AXFocused", True); time.sleep(.3)
    put(find(b, "AXTextArea"), "AXValue", "set "); time.sleep(.2); typed("u3 "); show("set only"); press(pid, "Z", wid=number(b)); time.sleep(.3); show("Z with window number"); print("tell", tell(pid, number(b), True, True)); press(pid, "Q"); time.sleep(.3); show("Q after tell"); typed("u4 "); show("then")
    put(AXUIElementCreateApplication(S["me"].pid), "AXFrontmost", True); time.sleep(.6); typed("jkl ")
def web(path, args, urls, name):
    pid = S[name] = open_quietly(path, args, new=bool(args), urls=urls); app = AXUIElementCreateApplication(pid); put(app, "AXManualAccessibility", True); put(app, "AXEnhancedUserInterface", True); t = time.time(); page = None
    while time.time() - t < 25 and not page: w = windows_of(pid); page = find(w[0], "AXWebArea") if w else None; time.sleep(.2)
    print("page", bool(page), round(time.time() - t, 1), "front", carbon())
    if not page: print([("\n".join(tree(x))) for x in windows_of(pid)]); [print(x) for x in cg()]; return
    time.sleep(1); w = windows_of(pid)[0]; wid = number(w); page = find(w, "AXWebArea"); field = find(page, "AXTextField"); title = lambda: ax(windows_of(pid)[0], "AXTitle"); t = time.perf_counter(); e = every(w); print(len(e), "parts read twice in", round(time.perf_counter() - t, 2)); names = ["AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXValue", "AXEnabled", "AXFrame", "AXChildren"]; t = time.perf_counter(); [AXUIElementCopyMultipleAttributeValues(x, names, 0, None) for x in e]; print("all of 8 attributes in", round(time.perf_counter() - t, 2)); print(AXUIElementCopyMultipleAttributeValues(field, names, 0, None))
    print("set", put(field, "AXValue", "kites")); time.sleep(.6); print(repr(ax(field, "AXValue")), "title", title())
    print("focus", put(field, "AXFocused", True), "front", carbon()); press(pid, "1"); time.sleep(.4); print("plain key", repr(ax(field, "AXValue"))); typed("a")
    print("tell", tell(pid, wid), "front", carbon()); press(pid, "2"); time.sleep(.4); print("told key", repr(ax(field, "AXValue")), "title", title(), "front", carbon()); typed("b")
    press(pid, "", 0, kCGEventFlagMaskCommand); [press(pid, c) for c in "red kite é✓"]; time.sleep(.4); print("cmd+a and words", repr(ax(field, "AXValue"))); press(pid, "\r", 36); time.sleep(1.5); print("enter", title(), "front", carbon()); typed("c")
    press(pid, "", 33, kCGEventFlagMaskCommand); time.sleep(1.2); print("cmd+[", title()); press(pid, "", 37, kCGEventFlagMaskCommand); time.sleep(.3); [press(pid, c) for c in "http://127.0.0.1:8123/two"]; press(pid, "\r", 36); time.sleep(1.5); print("cmd+l address", title(), "front", carbon()); typed("d"); tell(pid, wid, False)
    print("minimize", put(windows_of(pid)[0], "AXMinimized", True)); time.sleep(1.5); print("minimized page", bool(find(windows_of(pid)[0], "AXWebArea")), [x for x in CGWindowListCopyWindowInfo(kCGWindowListOptionAll, 0) if x["kCGWindowNumber"] == wid]); tell(pid, wid); press(pid, "", 33, kCGEventFlagMaskCommand); time.sleep(1.5); print("keys while minimized", title(), "front", carbon()); typed("e")
def web_safari(): web("/Applications/Safari.app", [], ["http://127.0.0.1:8123/"], "safari")
def web_chrome(): print(sh("sudo xattr -dr com.apple.quarantine '/Applications/Google Chrome.app'")); web("/Applications/Google Chrome.app", ["--user-data-dir=/tmp/prof", "--no-first-run", "--no-default-browser-check", "http://127.0.0.1:8123/"], [], "chrome")
def one_more():
    for n, u in (("chrome", "http://127.0.0.1:8123/two"),):
        pid = S.get(n); print("before", [(number(w), ax(w, "AXTitle")) for w in windows_of(pid)]); seen = []; p = subprocess.Popen(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "--user-data-dir=/tmp/prof", "--new-window", u], stdout=-3, stderr=-3); t = time.time()
        while time.time() - t < 4: f = carbon(); seen += [(round(time.time() - t, 2), f)] if not seen or seen[-1][1] != f else []; time.sleep(.005)
        print("front over time", seen, "mine", S["me"].pid, "after", [(number(w), ax(w, "AXTitle")) for w in windows_of(pid)]); typed("f")
def finder():
    r = ws.selectFile_inFileViewerRootedAtPath_(None, "/Applications"); time.sleep(2); print("finder", r, carbon()); typed("g"); print([(w[1], w[3]) for w in cg() if w[4] == 0]); p = sh("open -g -a Finder /System; open -g -b com.apple.systempreferences"); time.sleep(3); print(p, "front", carbon(), [(w[0], w[1], w[3]) for w in cg() if w[4] == 0]); typed("h")
    pid = next((w[2] for w in cg() if w[1] == "Finder" and w[4] == 0), 0); w = windows_of(pid); print("\n".join(tree(w[0], most=40)) if w else "no finder window")
    pid = next((w[2] for w in cg() if "Settings" in w[1] and w[4] == 0), 0); w = windows_of(pid); print("\n".join(tree(w[0], most=40)) if w else "no settings window")
def menus():
    bar = ax(AXUIElementCreateApplication(S["te"]), "AXMenuBar"); [print(ax(x, "AXTitle"), [(ax(i, "AXTitle"), ax(i, "AXEnabled"), ax(i, "AXMenuItemCmdChar")) for m in (ax(x, "AXChildren") or []) for i in (ax(m, "AXChildren") or [])][:14]) for x in ax(bar, "AXChildren")]
def save_dialog():
    pid = S["te"]; bar = ax(AXUIElementCreateApplication(pid), "AXMenuBar"); item = next((e for e in every(bar) if str(ax(e, "AXTitle")).startswith("Save")), None); print(ax(item, "AXTitle"), AXUIElementPerformAction(item, "AXPress")); time.sleep(2); print("front", carbon()); typed("i"); [print("\n".join(tree(w, most=60))) for w in windows_of(pid)[:2]]; [print(w) for w in cg() if w[4] == 0]
def end(): print(sh("screencapture -x probe-end.png")); fronts("end")
for f in (serve, names, me, activation, quiet_textedit, web_safari, web_chrome, one_more, same_app, finder, menus, save_dialog, end): part(f)
S["me"].kill()
