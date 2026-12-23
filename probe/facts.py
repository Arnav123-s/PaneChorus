"""Temporary: does macOS say which app a key goes to, and is that ever another one than the app in front when the key went by?"""
import os, subprocess, sys, threading, time
sys.path[:0] = ["backend", "backend/tests"]
import Quartz as q
from test_mac import USER_APP
from panechorus.desktop import get_desktop, mac as m, mac_system as mac
d = get_desktop(); m.APPS["browser"] = ["Safari"]
me = subprocess.Popen([sys.executable, "-c", USER_APP, "/tmp/me.txt", "My own work", "-ApplePersistenceIgnoreState", "YES"]); time.sleep(3); mac.put(mac.app(me.pid), "AXFrontmost", True); time.sleep(.5)
passed, goes, on = [], [], [True]
def first(_p, kind, event, _m): passed.append((time.time(), mac.front_app())); return event
def second(_p, kind, event, _m): goes.append((time.time(), q.CGEventGetIntegerValueField(event, q.kCGEventTargetUnixProcessID), mac.front_app())); return event
def listen():
    kinds = q.CGEventMaskBit(q.kCGEventKeyDown) | q.CGEventMaskBit(q.kCGEventKeyUp)
    for place, call in ((q.kCGSessionEventTap, first), (q.kCGAnnotatedSessionEventTap, second)):
        tap = q.CGEventTapCreate(place, q.kCGHeadInsertEventTap, 0, kinds, call, None); print("tap", tap is not None, flush=True)
        q.CFRunLoopAddSource(q.CFRunLoopGetCurrent(), q.CFMachPortCreateRunLoopSource(None, tap, 0), q.kCFRunLoopDefaultMode); q.CGEventTapEnable(tap, True)
    while on[0]: q.CFRunLoopRunInMode(q.kCFRunLoopDefaultMode, .05, False)
def hands():
    while on[0]: mac.type_text("x"); time.sleep(.01)
threading.Thread(target=listen).start(); time.sleep(1); threading.Thread(target=hands, daemon=True).start()
for n in range(4):
    subprocess.run(["open", "-a", "Safari"]); time.sleep(1.5); mac.put(mac.app(me.pid), "AXFrontmost", True); time.sleep(1.5)
on[0] = False; time.sleep(.5); me.kill(); subprocess.run(["pkill", "-x", "Safari"])
print("me", me.pid, "passed", len(passed), "handed on", len(goes), "to", {a: sum(g[1] == a for g in goes) for a in {g[1] for g in goes}})
odd = [(k, passed[k][1], goes[k][1], goes[k][2], round((goes[k][0] - passed[k][0]) * 1000, 1)) for k in range(min(len(passed), len(goes))) if passed[k][1] != goes[k][1]]
print("number, front when it went by, goes to, front then, ms between:", odd[:30], flush=True); os._exit(0)
