"""Why does a Notepad look empty for seconds? Temporary: the same test again and again, with a note of what each look at the window ran into."""
import subprocess, sys, threading, time
import pytest
sys.path[:0] = [".", "tests"]
from panechorus.desktop import windows
import uiautomation as auto
real, log = windows.WindowsDesktop.snapshot, []
def snapshot(self, handle, owner):
    began = time.time(); shot = real(self, handle, owner)
    if not shot.elements:
        why = []
        try:
            root = auto.ControlFromHandle(handle); why.append(f"type {root.ControlTypeName} off {root.IsOffscreen} kids {[(c.ControlTypeName, c.IsOffscreen) for c in root.GetChildren()]}")
        except Exception as x: why.append(repr(x))
        u = windows.user32; why.append(f"visible {u.IsWindowVisible(handle)} hung {u.IsHungAppWindow(handle)} iconic {u.IsIconic(handle)} cloaked {windows._cloaked(handle)} parts {len(windows._child_windows(handle))}")
        log.append((round(began - START, 2), round(time.time() - began, 2), owner, *why))
    return shot
windows.WindowsDesktop.snapshot = snapshot
bad = 0; END = time.time() + 700; n = 0
burn = [subprocess.Popen([sys.executable, "-c", "while 1: pass"]) for _ in range(4)]
while time.time() < END:
    START = time.time(); log.clear(); n += 1
    code = pytest.main(["-q", "-x", "--no-header", "--tb=no", "-p", "no:cacheprovider", "tests/test_windows.py", "-k", "one_window or same_document"])
    if code or log: bad += bool(code); print("ROUND", n, "code", code, *log, sep="\n   ", flush=True)
print("ROUNDS", n, "BAD", bad)
for b in burn: b.kill()
