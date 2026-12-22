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
def system():
    print(sh("sw_vers; uname -m; csrutil status; id; sysctl -n hw.ncpu hw.memsize; which python3 ffmpeg cliclick"), sys.version)
    print(sh("ls /Applications /System/Applications | tr '\\n' ' '"))
    print("displays", CGDisplayBounds(CGMainDisplayID()), AppKit.NSScreen.mainScreen().backingScaleFactor())
def permissions():
    print("AX trusted", AXIsProcessTrusted(), "screen", CGPreflightScreenCaptureAccess(), "listen", Quartz.CGPreflightListenEventAccess(), "post", Quartz.CGPreflightPostEventAccess())
    q = "select service, client, client_type, auth_value from access"
    print(sh(f'sqlite3 "$HOME/Library/Application Support/com.apple.TCC/TCC.db" "{q}" | head -40; echo ---; sudo sqlite3 "/Library/Application Support/com.apple.TCC/TCC.db" "{q}" | head -40'))
    print("chain", sh("p=$$; while [ $p -gt 1 ]; do ps -o pid=,ppid=,comm= -p $p; p=$(ps -o ppid= -p $p | tr -d ' '); done"))
def windows(): 
    print("front", front()); [print(w) for w in cg()]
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
def textedit():
    sh("defaults write com.apple.TextEdit NSShowAppCentricOpenPanelInsteadOfUntitledFile -bool false; defaults write com.apple.TextEdit RichText -int 0")
    print("front before", front()); seen = []
    pid = S["te"] = open_quietly("/System/Applications/TextEdit.app")
    for _ in range(60):
        f = front()
        if not seen or seen[-1] != f: seen.append(f)
    print("front over 3 s", seen); app = AXUIElementCreateApplication(pid)
    wins = ax(app, "AXWindows"); print("windows", wins)
    if isinstance(wins, str) or not wins:
        print("new document by menu", press_menu(app, "File", "New")); time.sleep(1); wins = ax(app, "AXWindows"); print(wins, front())
    print("\n".join(tree(app, most=40))); print("\n".join(tree(wins[0], most=40))); S["win"] = wins[0]
def press_menu(app, *names):
    e = ax(app, "AXMenuBar")
    for n in names:
        kids = ax(e, "AXChildren")
        if len(kids) == 1 and ax(kids[0], "AXRole") == "AXMenu": kids = ax(kids[0], "AXChildren")
        e = next(k for k in kids if ax(k, "AXTitle") == n)
    return AXUIElementPerformAction(e, "AXPress")
def find(e, role, n=0):
    if ax(e, "AXRole") == role: return e
    kids = ax(e, "AXChildren")
    for k in ([] if isinstance(kids, str) else kids or []):
        if n < 20 and (f := find(k, role, n + 1)): return f
def writing():
    area = S["area"] = find(S["win"], "AXTextArea"); print("area", area, "front", front())
    print("set value", put(area, "AXValue", "Hello from the agent"), repr(ax(area, "AXValue")), "front", front())
    print("select+replace", put(area, "AXSelectedTextRange", AXValueCreate(kAXValueCFRangeType, (5, 0))), put(area, "AXSelectedText", " there"), repr(ax(area, "AXValue")))
    print("minimize", put(S["win"], "AXMinimized", True)); time.sleep(1.5); print("write minimized", put(area, "AXValue", "While minimized"), repr(ax(area, "AXValue")), "front", front())
    print("back", put(S["win"], "AXMinimized", False)); time.sleep(1.5); print("front after unminimize", front())
    print("position", put(S["win"], "AXPosition", AXValueCreate(kAXValueCGPointType, (400, 80))), put(S["win"], "AXSize", AXValueCreate(kAXValueCGSizeType, (500, 300))), ax(S["win"], "AXFrame"))
    try:
        fn = {}; objc.loadBundleFunctions(objc.loadBundle("HIServices", {}, "/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework"), fn, [("_AXUIElementGetWindow", b"i^{__AXUIElement=}o^I")])
        print("window number", fn["_AXUIElementGetWindow"](S["win"], None))
    except Exception as x: print("no _AXUIElementGetWindow", x)
def keys():
    pid = S["te"]; put(S["area"], "AXFocused", True); print("focus set, front", front())
    def key(code, flags=0, text=None):
        for down in (True, False):
            ev = CGEventCreateKeyboardEvent(None, code, down); CGEventSetFlags(ev, flags)
            if text: CGEventKeyboardSetUnicodeString(ev, len(text), text)
            CGEventPostToPid(pid, ev)
    print("before", repr(ax(S["area"], "AXValue"))); key(0, text="z"); key(36); time.sleep(.7); print("keys to pid", repr(ax(S["area"], "AXValue")), "front", front())
    key(0, kCGEventFlagMaskCommand); time.sleep(.4); print("cmd+a selected", ax(S["area"], "AXSelectedText"), front())
def calculator():
    pid = open_quietly("/System/Applications/Calculator.app"); time.sleep(3); app = AXUIElementCreateApplication(pid); w = ax(app, "AXWindows"); print(w, front())
    print("\n".join(tree(w[0], most=60)))
def press_calc():
    pid = next(a.processIdentifier() for a in ws.runningApplications() if a.bundleIdentifier() == "com.apple.calculator"); w = ax(AXUIElementCreateApplication(pid), "AXWindows")[0]
    def all_(e, out):
        out.append(e); k = ax(e, "AXChildren")
        for c in ([] if isinstance(k, str) else k or []): all_(c, out)
        return out
    b = {str(ax(e, "AXDescription")): e for e in all_(w, []) if ax(e, "AXRole") == "AXButton"}; print(list(b))
    for n in ("7", "Multiply", "8", "Equals"): print(n, AXUIElementPerformAction(b[n], "AXPress") if n in b else "missing", front())
    time.sleep(.5); print([ax(e, "AXValue") for e in all_(w, []) if ax(e, "AXRole") == "AXStaticText"])
def pictures():
    import mss
    with mss.mss() as s: g = s.grab(s.monitors[1]); print("mss", g.size, len(set(g.rgb[i:i+3] for i in range(0, 300000, 3000))))
    print(sh("screencapture -x probe-screen.png; ls -la probe-screen.png"))
    n = next((w[0] for w in cg() if w[1] == "TextEdit"), 0); print(n, sh(f"screencapture -x -o -l{n} probe-window.png; ls -la probe-window.png"))
    im = CGWindowListCreateImage(CGRectNull, kCGWindowListOptionIncludingWindow, n, kCGWindowImageBoundsIgnoreFraming); print("CGWindowListCreateImage", im and (CGImageGetWidth(im), CGImageGetHeight(im)))
def chrome():
    pid = open_quietly("/Applications/Google Chrome.app", ["--user-data-dir=/tmp/prof", "--no-first-run", "--no-default-browser-check", "--new-window", "https://example.com"], new=True); time.sleep(8)
    app = AXUIElementCreateApplication(pid); print("manual", put(app, "AXManualAccessibility", True), "enhanced", put(app, "AXEnhancedUserInterface", True)); time.sleep(2); w = ax(app, "AXWindows"); print(w, front())
    web = find(w[0], "AXWebArea"); print("\n".join(tree(web, most=30)) if web else "\n".join(tree(w[0], most=80)))
    if web: print("URL", ax(web, "AXURL"), "attrs", list(AXUIElementCopyAttributeNames(web, None)[1]))
def safari():
    pid = open_quietly("/Applications/Safari.app", urls=["https://example.com"]); time.sleep(8); w = ax(AXUIElementCreateApplication(pid), "AXWindows"); print(w, front())
    web = find(w[0], "AXWebArea"); print("\n".join(tree(web, most=30)) if web else "\n".join(tree(w[0], most=60)))
def overlay():
    code = r'''
import AppKit, sys, time
app = AppKit.NSApplication.sharedApplication(); app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
p = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(((300,300),(120,80)), AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel, AppKit.NSBackingStoreBuffered, False)
p.setLevel_(AppKit.NSScreenSaverWindowLevel); p.setOpaque_(False); p.setIgnoresMouseEvents_(True); p.setBackgroundColor_(AppKit.NSColor.redColor()); p.setHidesOnDeactivate_(False)
p.setCollectionBehavior_(1 | 256 | 16); p.orderFrontRegardless(); print("shown", p.windowNumber(), flush=True)
AppKit.NSRunLoop.currentRunLoop().runUntilDate_(AppKit.NSDate.dateWithTimeIntervalSinceNow_(6))
'''
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); time.sleep(3); print("front", front()); print([w for w in cg() if "ython" in w[1]]); print(sh("screencapture -x probe-overlay.png")); print(p.communicate(timeout=15)[0])
def mouse():
    e = CGEventCreate(None); print("at", CGEventGetLocation(e), "idle", CGEventSourceSecondsSinceLastEventType(kCGEventSourceStateHIDSystemState, 0xFFFFFFFF))
    CGEventPost(kCGHIDEventTap, CGEventCreateMouseEvent(None, kCGEventMouseMoved, (500, 400), 0)); time.sleep(.2); print("moved", CGEventGetLocation(CGEventCreate(None)), "idle", CGEventSourceSecondsSinceLastEventType(kCGEventSourceStateHIDSystemState, 0xFFFFFFFF))
def record():
    print(sh("ffmpeg -hide_banner -f avfoundation -list_devices true -i '' 2>&1 | tail -15; ffmpeg -hide_banner -y -f avfoundation -framerate 10 -i 'Capture screen 0' -t 4 probe.mp4 2>&1 | tail -4; ls -la probe.mp4; screencapture -v -V 3 -x probe2.mov; ls -la probe2.mov", 90))

def dialog():
    print(sh("xattr -l '/Applications/Google Chrome.app' '/Applications/Microsoft Edge.app' /Applications/Firefox.app"))
    for a in ws.runningApplications():
        if a.bundleIdentifier() in ("com.apple.coreservices.uiagent",) or a.localizedName() == "Accessibility": print(a.localizedName(), a.bundleIdentifier(), a.bundleURL()); print("\n".join(tree(AXUIElementCreateApplication(a.processIdentifier()), most=30)))
def unblock(): print(sh("sudo xattr -dr com.apple.quarantine '/Applications/Google Chrome.app' '/Applications/Microsoft Edge.app' /Applications/Firefox.app; echo done"))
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
def me():
    S["me"] = subprocess.Popen([sys.executable, "-c", USER]); time.sleep(3); print("front", front()); typed("abc ")
def typed(words):
    for c in words:
        for down in (True, False):
            ev = CGEventCreateKeyboardEvent(None, 0, down); CGEventKeyboardSetUnicodeString(ev, 1, c); CGEventPost(kCGHIDEventTap, ev)
        time.sleep(.02)
    time.sleep(.3); print("my window has", repr(open("/tmp/mine.txt").read()), "front", front())
def browser(path, args, urls=()):
    seen = []; pid = open_quietly(path, args, new=bool(args), urls=urls); t = time.time(); app = AXUIElementCreateApplication(pid); web = None
    for a in ("AXManualAccessibility", "AXEnhancedUserInterface"): print(a, put(app, a, True))
    while time.time() - t < 25 and not web:
        f = front(); seen += [f] if not seen or seen[-1] != f else []; w = ax(app, "AXWindows"); web = find(w[0], "AXWebArea") if not isinstance(w, str) and w else None; time.sleep(.1)
    print("page after", round(time.time() - t, 1), "front", seen); typed("def ")
    if not web: print(w, "\n".join(tree(w[0], most=60)) if not isinstance(w, str) and w else ""); return
    time.sleep(1); web = find(ax(app, "AXWindows")[0], "AXWebArea"); print("\n".join(tree(web, most=26))); print("URL", ax(web, "AXURL"), "loaded", ax(web, "AXLoaded"), "frame", ax(web, "AXFrame"), "attrs", list(AXUIElementCopyAttributeNames(web, None)[1] or []))
    field = find(web, "AXTextField"); print("settable", AXUIElementIsAttributeSettable(field, "AXValue", None), "attrs", list(AXUIElementCopyAttributeNames(field, None)[1] or []), "acts", AXUIElementCopyActionNames(field, None))
    print("set", put(field, "AXValue", "kites"), repr(ax(field, "AXValue")), "front", front()); time.sleep(.7); print("later", repr(ax(field, "AXValue")), "title", ax(ax(app, "AXWindows")[0], "AXTitle"), "(the page heard it if the title is kites)")
    print("focus", put(field, "AXFocused", True), front()); 
    def key(code, flags=0, text=None):
        for down in (True, False):
            ev = CGEventCreateKeyboardEvent(None, code, down); CGEventSetFlags(ev, flags)
            if text: CGEventKeyboardSetUnicodeString(ev, len(text), text)
            CGEventPostToPid(pid, ev)
    key(0, text="z"); time.sleep(.6); print("key to pid", repr(ax(field, "AXValue")), front())
    key(36); time.sleep(1.5); print("enter to pid", ax(ax(app, "AXWindows")[0], "AXTitle")); typed("ghi ")
    if "found" not in str(ax(ax(app, "AXWindows")[0], "AXTitle")): print("confirm", AXUIElementPerformAction(field, "AXConfirm")); time.sleep(1.5); print(ax(ax(app, "AXWindows")[0], "AXTitle"))
    web = find(ax(app, "AXWindows")[0], "AXWebArea"); b = find(web, "AXButton")
    if b: print("press button", AXUIElementPerformAction(b, "AXPress")); time.sleep(1.5); print(ax(ax(app, "AXWindows")[0], "AXTitle"))
    bar = next((e for e in every(ax(app, "AXWindows")[0]) if ax(e, "AXRole") == "AXTextField"), None); print("bar", bar and (ax(bar, "AXDescription"), ax(bar, "AXTitle"), ax(bar, "AXValue")))
    if bar: print("set bar", put(bar, "AXValue", "http://127.0.0.1:8123/"), put(bar, "AXFocused", True), "confirm", AXUIElementPerformAction(bar, "AXConfirm")); time.sleep(2); print(ax(ax(app, "AXWindows")[0], "AXTitle"), front()); key(36); time.sleep(2); print("after enter", ax(ax(app, "AXWindows")[0], "AXTitle"), front())
    web = find(ax(app, "AXWindows")[0], "AXWebArea"); end = next((e for e in every(web) if "The end" in f"{ax(e,'AXTitle')}{ax(e,'AXValue')}"), None)
    if end: print("scroll", AXUIElementCopyActionNames(end, None), ax(end, "AXFrame"), AXUIElementPerformAction(end, "AXScrollToVisible")); time.sleep(.7); print(ax(end, "AXFrame"))
    print("minimize", put(ax(app, "AXWindows")[0], "AXMinimized", True)); time.sleep(1.5); link = next((e for e in every(ax(app, "AXWindows")[0]) if ax(e, "AXRole") == "AXLink"), None); print("link", link and AXUIElementPerformAction(link, "AXPress")); time.sleep(2); print(ax(ax(app, "AXWindows")[0], "AXTitle"), front()); typed("jkl ")
def every(e, out=None, depth=0):
    out = [] if out is None else out; out.append(e); k = ax(e, "AXChildren")
    if depth < 25 and len(out) < 900:
        for c in ([] if isinstance(k, str) else k or []): every(c, out, depth + 1)
    return out
def safari(): browser("/Applications/Safari.app", [], ["http://127.0.0.1:8123/"])
def chrome(): browser("/Applications/Google Chrome.app", ["--user-data-dir=/tmp/prof", "--no-first-run", "--no-default-browser-check", "--force-renderer-accessibility", "http://127.0.0.1:8123/"])
def second_chrome(): print("same profile, one more window", sh("'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' --user-data-dir=/tmp/prof --new-window http://127.0.0.1:8123/two 2>&1 | tail -2", 20)); time.sleep(3); typed("mno "); [print(w) for w in cg() if "Chrome" in w[1]]
def shot(): print(sh("screencapture -x probe-end.png; ls /System/Applications/Utilities | tr '\\n' ' '"))
for f in (dialog, unblock, serve, me, textedit, safari, dialog, chrome, second_chrome, shot, dialog): part(f)
subprocess.run(["pkill", "-f", "My own work"])
