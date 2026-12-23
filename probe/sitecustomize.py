"""Temporary: the program that holds keys writes down where each letter went. Only on test machines, where a script types."""
import os, sys, time
if "--keys" in sys.orig_argv:
    sys.path.insert(0, os.getcwd())
    from panechorus.desktop import mac_keys as k
    H, out = k._Holder, open("/tmp/keys.log", "a", buffering=1)
    def letter(self, e):
        try: return self._q.CGEventKeyboardGetUnicodeString(e, 4, None, None)[1]
        except Exception as x: return repr(x)[:40]
    def wrap(name):
        old = getattr(H, name)
        def new(self, p, kind, e, m):
            got = old(self, p, kind, e, m)
            if kind == 10:
                q = self._q
                out.write(f"{time.time() % 1000:.3f} {name} {letter(self, e)!r} {'on' if got is not None else 'KEPT'} mark {q.CGEventGetIntegerValueField(e, q.kCGEventSourceUserData) & 15} app {q.CGEventGetIntegerValueField(e, q.kCGEventTargetUnixProcessID)} front {self._mac.front_app()} {list(self._guards.values())} off {max(0, self._off_until - time.monotonic()):.1f}\n")
            elif kind not in (10, 11, 12): out.write(f"{time.time() % 1000:.3f} {name} STOPPED {kind}\n")
            return got
        setattr(H, name, new)
    wrap("_typed"); wrap("_goes_to")
    hear = H._hear
    def heard(self, words): out.write(f"{time.time() % 1000:.3f} heard {words[1:] or 'done'}\n"); return hear(self, words)
    H._hear = heard
