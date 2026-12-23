"""Temporary: says more when something goes wrong in the tests on the Mac."""
import subprocess, sys, time
from panechorus.desktop import DesktopError, mac as m, mac_system as mac
def say(*a): print("SPY", round(time.time() % 1000, 2), *a, file=sys.stderr, flush=True)
def outline(ref, depth=0, left=None):
    left = left if left is not None else [60]
    if left[0] <= 0 or depth > 14: return ""
    left[0] -= 1
    return f"{ask(ref, 'AXRole')}{str(ask(ref, 'AXTitle') or ask(ref, 'AXDescription') or '')[:16]!r}({''.join(outline(c, depth + 1, left) for c in mac.children(ref)[:12] if ask(c, 'AXRole') not in ('AXMenuBar', 'AXTabGroup'))})"
ask, D = mac.ask, m.MacDesktop
def wrap(name, bad, tell):
    old = getattr(D, name)
    def new(self, *a, **k):
        t = time.time()
        try: got = old(self, *a, **k)
        except DesktopError as e:
            say(name, "raised", e, f"{time.time() - t:.1f} s", tell(self, a)); raise
        if bad(got): say(name, "gave", got, f"{time.time() - t:.1f} s", tell(self, a))
        return got
    setattr(D, name, new)
def about_bar(self, a):
    pid, frame = self._frames[a[0]]; bar = ask(mac.app(pid), "AXFocusedUIElement")
    return a, "front", mac.front_app(), "it", pid, "focused", bar and (ask(bar, "AXRole"), ask(bar, "AXDescription"), ask(bar, "AXValue")), "minimized", ask(frame, "AXMinimized"), self._face(a[0])
def about_start(self, a):
    ps = subprocess.run("ps -axo pid,ppid,etime,state,command | grep -v grep | grep -E 'MacOS/(Google Chrome|Safari)( |$)' | cut -c1-300", shell=True, capture_output=True, text=True).stdout
    pid = mac.running(a[0])
    return "pid", pid, "\n", ps, "windows", [(w["kCGWindowNumber"], w.get("kCGWindowLayer"), mac.box_of(w), w.get("kCGWindowOwnerPID")) for w in mac.window_list(everything=True) if w.get("kCGWindowOwnerPID") == pid], \
        "tree", [(mac.number_of(f), ask(f, "AXTitle"), ask(f, "AXSubrole"), len(mac.children(f))) for f in ask(mac.app(pid), "AXWindows", ()) or ()] if pid else None, "silent", self._silent, outline(mac.app(pid)) if pid else ""
wrap("_go_to", lambda got: not got, about_bar)
wrap("_launch", lambda got: False, about_start)
wrap("_page", lambda got: got[0] is None, lambda self, a: outline(self._frames[a[0]][1]))
wrap("_enter", lambda got: not got, about_bar)
import re, pytest
@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if call.when == "setup": open("/tmp/keys.log", "w").close()
    if call.when == "call" and call.excinfo and (found := re.search(r"\('(.*?)', '(.*?)', Counter", str(call.excinfo.value).replace("\n", ""))):
        got, _ = found.groups()
        lines, n, want = open("/tmp/keys.log").read().splitlines(), 0, "my own words "
        wrong = next((i for i, c in enumerate(got) if c != want[i % 13]), len(got))
        shown = [l for l in lines if "_goes_to" in l and " on " in l and "mark 15" not in l or "heard" in l]
        users = [i for i, l in enumerate(lines) if "_goes_to" in l and " on " in l]
        # the letters of the file that came before anybody listened are not in the log, so show all that is not plain
        plain = [i for i, l in enumerate(lines) if not ("mark 0" in l and " on " in l)]
        near = sorted({j for i in plain for j in range(i - 2, i + 3) if 0 <= j < len(lines)})
        report.sections.append(("keys", f"first wrong letter: {wrong}\n" + "\n".join(lines[j] for j in near[:260])))
    return report
