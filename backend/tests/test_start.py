import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Windows frees the port at once")


def start(port: int, home) -> subprocess.Popen:
    env = {**os.environ, "HOME": str(home), "NO_PROXY": "127.0.0.1"}
    return subprocess.Popen([sys.executable, "-m", "panechorus", "--no-window", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


def answers(port: int) -> bool:
    for _ in range(100):
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/api/state", timeout=2):
                return True
        except urllib.error.HTTPError:
            return True  # no secret was sent, so it says no: it runs
        except OSError:
            time.sleep(0.1)
    return False


def test_restarts_right_after_quitting_but_never_twice(tmp_path):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    first = start(port, tmp_path)
    second = third = None
    try:
        assert answers(port)
        second = start(port, tmp_path)
        assert second.wait(20) != 0 and "in use" in second.stderr.read()
        # An open connection when it quits is what keeps the port busy afterwards.
        with socket.create_connection(("127.0.0.1", port)):
            first.terminate()
            first.wait(20)
        third = start(port, tmp_path)
        assert answers(port) and third.poll() is None
    finally:
        for process in (first, second, third):
            if process and process.poll() is None:
                process.kill()
                process.wait()
