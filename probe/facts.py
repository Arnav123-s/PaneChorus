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
def about(ref): return ask(ref, "AXRole"), ask(ref, "AXDescription") or ask(ref, "AXTitle"), str(ask(ref, "AXValue"))[:70], "actions", mac.actions(ref), "value", mac.can_put(ref, "AXValue"), "focus", mac.can_put(ref, "AXFocused")
ask = mac.ask
def the_bar(handle):
    level = [d._frames[handle][1]]
    for _ in range(16):
        for ref in level:
            if ask(ref, "AXRole") == "AXTextField": return ref
        level = [c for r in level if ask(r, "AXRole") not in ("AXWebArea",) for c in mac.children(r)][:300]
def quit_it(name): subprocess.run(["pkill", "-TERM", "-f", f"MacOS/{name}"]); time.sleep(3)
def a_user():
    from test_mac import USER_APP
    me = subprocess.Popen([sys.executable, "-c", USER_APP, "/tmp/me.txt", "My own work", "-ApplePersistenceIgnoreState", "YES"]); time.sleep(3); mac.put(mac.app(me.pid), "AXFrontmost", True); time.sleep(.5); return me
class Fronts:
    """Who has the keyboard, and for how long at a time."""
    def __enter__(self):
        self.on, self.seen, self.t = True, [], time.time(); self.h = threading.Thread(target=self.look); self.h.start(); return self
    def look(self):
        with mac.pool():
            while self.on:
                now = m._focus()
                if not self.seen or self.seen[-1][1] != now: self.seen.append((round(time.time() - self.t, 2), now))
                time.sleep(.008)
    def __exit__(self, *a): self.on = False; self.h.join(); print("      fronts:", self.seen[:24], flush=True)
def address(name, process):
    """Can an address be put into the address bar without keys, and confirmed?"""
    m.APPS["browser"] = [name]; me = a_user()
    try:
        mine, his = d.open_url(shop), d.open_url(shop); pid = d._frames[his.handle][0]
        bar = the_bar(his.handle); print("bar", about(bar), "its window", ask(bar, "AXWindow") is not None)
        for front in ("another app", "minimized", "the same browser"):
            if front == "the same browser": mac.put(d._frames[his.handle][1], "AXMinimized", False); time.sleep(1); d._bring_to_front(mine.handle); note = d._control("u", next(e.index for e in d.snapshot(mine.handle, "u").elements if e.name == "Note"))[1]; mac.put(note, "AXFocused", True)
            else: mac.put(mac.app(me.pid), "AXFrontmost", True)
            time.sleep(.6)
            if name == "Safari" and front == "minimized": mac.put(d._frames[his.handle][1], "AXMinimized", True); time.sleep(1.5); mac.put(mac.app(me.pid), "AXFrontmost", True); time.sleep(.5)
            for n, confirm in enumerate(("told cmdL value enter", "focus value AXConfirm", "told focus value AXConfirm", "told focus value enter", "told cmdL value AXConfirm")):
                url = f"{shop}/search?q=v{n}{front[:3]}"; bar = the_bar(his.handle); was = d._face(his.handle); did = []
                with Fronts():
                    for step in confirm.split():
                        if step == "told": mac.tell_focus(pid, his.handle, True); time.sleep(.03)
                        if step == "cmdL": mac.keys(["cmd", "l"], pid); time.sleep(.12)
                        if step == "focus": did.append(mac.put(bar, "AXFocused", True)); time.sleep(.05)
                        if step == "value": did.append(mac.put(bar, "AXValue", url)); time.sleep(.05); did.append(str(ask(bar, "AXValue"))[-16:])
                        if step == "AXConfirm": did.append(mac.do(bar, "AXConfirm"))
                        if step == "enter": mac.keys(["enter"], pid)
                    time.sleep(.03); mac.tell_focus(pid, his.handle, False); time.sleep(2)
                got, put, holds = did, "", ask(his and d._frames[his.handle][1], "AXMinimized")
                print(f"   {front}, {confirm}: minimized {holds} did {got} now {(d._face(his.handle) or ['?'])[0][-24:]!r} was {(was or ['?'])[0][-14:]!r}", flush=True)
                if front != "another app": mac.tell_focus(pid, mine.handle, True); d._bring_to_front(mine.handle)
    finally: me.kill(); quit_it(name)
def has_page(handle):
    level = [d._frames[handle][1]]
    for _ in range(16):
        if any(ask(r, "AXRole") == "AXWebArea" for r in level): return True
        level = [c for r in level if ask(r, "AXRole") not in m.SKIP for c in mac.children(r)][:300]
    return False
def names():
    """Which path does the Mac give for a running Chrome?"""
    import ctypes
    m.APPS["browser"] = ["Google Chrome"]; chrome = m._bundle(["Google Chrome"]) + "/Contents/MacOS/Google Chrome"
    for n in range(4):
        p = subprocess.Popen([chrome, "--new-window", "--no-first-run", shop], stdout=-3, stderr=-3)
        for _ in range(8):
            time.sleep(1); b = ctypes.create_string_buffer(4096); k = mac._proc.proc_pidpath(p.pid, b, 4096); print("  ", n, p.poll(), k, b.value, mac.begun_from(p.pid), mac.running(m._bundle(["Google Chrome"])) == p.pid, flush=True)
        quit_it("Google Chrome")
def no_page():
    """A minimized Chrome goes to another page and does not say what is on it. What makes it?"""
    m.APPS["browser"] = ["Google Chrome"]; me = a_user()
    try:
        w = d.open_url(shop); pid, frame = d._frames[w.handle]; mac.put(frame, "AXMinimized", True); time.sleep(1.5); app = mac.app(pid)
        def toggle(name):
            print("     ", name, "off", mac.put(app, name, False)); time.sleep(.3); print("     ", name, "on", mac.put(app, name, True))
        def hit():
            from ApplicationServices import AXUIElementCopyElementAtPosition
            x, y = 400, 400; e, r = AXUIElementCopyElementAtPosition(app, x, y, None); print("      hit", e, r and about(r))
        def look_at_all():
            stack, n = [frame], 0
            while stack and n < 400:
                r = stack.pop(); n += 1; ask(r, "AXFocusedUIElement"); [ask(r, a) for a in ("AXSelectedText", "AXVisibleChildren", "AXContents")]; stack += mac.children(r)
        ways = {"wait 2 s more": lambda: time.sleep(2), "manual off/on": lambda: toggle("AXManualAccessibility"), "enhanced off/on": lambda: toggle("AXEnhancedUserInterface"), "hit": hit, "look at everything": look_at_all,
                "reload": lambda: next((mac.do(b, "AXPress") for b in [x for x in walk(frame) if ask(x, "AXDescription") == "Reload"]), None), "unminimize": lambda: (mac.put(frame, "AXMinimized", False), time.sleep(1), mac.put(frame, "AXMinimized", True))}
        for n in range(10):
            word = f"kite{n}"
            try:
                field = next(e.index for e in d.snapshot(w.handle, "t").elements if e.type == "Edit" and e.name == "Search"); d.write_text("t", field, word)
                how = "address" if n % 3 == 2 else "enter"; t = time.time()
                d._go_to(w.handle, f"{shop}/search?q={word}") if how == "address" else d.press_keys(w.handle, "enter")
            except Exception as e: print("   ", n, repr(e))
            there = has_page(w.handle); face = d._face(w.handle); print(f"   {n} {how}: page {there} after {time.time() - t:.1f} s", face, flush=True)
            if not there or word not in str(face):
                for name in [*list(ways)[n % 2 * 2:], *list(ways)]:
                    ways[name](); time.sleep(.7); there = has_page(w.handle); face = d._face(w.handle); print(f"      {name}: page {there}", face, flush=True)
                    if there and word in str(face): break
    finally: me.kill(); quit_it("Google Chrome")
def walk(ref, n=300):
    stack, found = [ref], []
    while stack and len(found) < n: r = stack.pop(); found.append(r); stack += mac.children(r)
    return found
def spans():
    """How long does an agent's window have the keyboard at a time?"""
    for name in ("Safari", "Google Chrome"):
        m.APPS["browser"] = [name]; me = a_user()
        try:
            with Fronts(): w = d.open_url(shop); print(name, "opened", w)
            for minimized in (False, True):
                if minimized: mac.put(d._frames[w.handle][1], "AXMinimized", True); time.sleep(1.5); mac.put(mac.app(me.pid), "AXFrontmost", True); time.sleep(.5)
                print("   to the start:", d._go_to(w.handle, shop)); field = next((e.index for e in d.snapshot(w.handle, "t").elements if e.type == "Edit" and e.name == "Search"), None)
                if field is None: print("   no field", d._face(w.handle)); continue
                for what, work in (("write", lambda: d.write_text("t", field, "red kite")), ("enter", lambda: d.press_keys(w.handle, "enter")), ("back", lambda: d.press_keys(w.handle, "alt+left")), ("address", lambda: d.open_url(f"{shop}/search?q=x", frozenset(), w.handle))):
                    t = time.time()
                    try:
                        with Fronts(): work()
                        print(f"   {name} minimized {minimized} {what}: {time.time() - t:.1f} s", flush=True)
                    except Exception as e: print(f"   {name} minimized {minimized} {what}:", repr(e), flush=True)
        finally: me.kill(); quit_it(name)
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
def listening():
    """Are letters lost when the listening for keys begins or ends? Bursts of 2 s with pauses of 1.5 s."""
    from panechorus.desktop import mac_keys
    me = a_user(); real, rule = subprocess.Popen, mac_keys.QUIET
    try:
        for quiet in (0, rule, 0, rule):
            keys = mac_keys.Keys(); mac_keys.subprocess.Popen = lambda command, **more: real([sys.executable, "-c", f"from panechorus.desktop import mac_keys as k; k.QUIET = {quiet}; k.serve()"], **more)
            on, sent, times = [True], [0], [0]
            def toggles():
                while on[0]: keys.guard(5, me.pid, False, wait=True); time.sleep(.03); keys.done(5); times[0] += 1; time.sleep(.04)
            h = threading.Thread(target=toggles); had = len(open("/tmp/me.txt").read()); h.start(); end = time.time() + 26
            while time.time() < end:
                burst = time.time() + 2
                while time.time() < burst: mac.type_text("x"); sent[0] += 1; time.sleep(.006)
                time.sleep(1.5)
            on[0] = False; h.join(); mac_keys.subprocess.Popen = real; time.sleep(.5)
            print(f"ends after {quiet} s without a key: sent {sent[0]}, arrived {len(open('/tmp/me.txt').read()) - had}, guards {times[0]}", flush=True); keys._program.stdin.close(); time.sleep(.5)
    finally: me.kill()
JOBS = {"names": [(names,)], "safari address": [(address, "Safari", "")], "no page": [(no_page,)], "spans": [(spans,)]}
if len(sys.argv) < 2:
    for name in JOBS:
        try: print(f"\n######## {name}", "ended with", subprocess.run([sys.executable, __file__, name], timeout=150).returncode, flush=True)
        except subprocess.TimeoutExpired: print(f"\n######## {name} took too long", flush=True)
else:
    for job in JOBS[sys.argv[1]]: part(*job)
    sys.stdout.flush(); os._exit(0)
