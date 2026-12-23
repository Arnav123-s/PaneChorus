"""Install an older PaneChorus the way a user does, let it update itself to a newer one, and check what is there afterwards.

    python installer/check_update.py --old OLD-INSTALLER --new NEW-INSTALLER --version 1.2.0

The old one was built with ``build.py --version 0.9.0 --test-server http://127.0.0.1:8791``: it looks for new versions here instead of on
GitHub. The new one is exactly what will be published. Run it only on a computer without a PaneChorus of its own, such as in a workflow.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT, TOKEN = 4791, "update-check"
SERVER = "http://127.0.0.1:8791"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
if sys.platform == "win32":
    HOME = Path(os.environ["LOCALAPPDATA"]) / "Programs/PaneChorus"
    PROGRAM = HOME / "PaneChorus.exe"
elif sys.platform == "darwin":
    HOME = Path("/Applications/PaneChorus.app")
    PROGRAM = HOME / "Contents/MacOS/PaneChorus"
else:
    HOME = Path("/opt/panechorus")
    PROGRAM = HOME / "PaneChorus"
APT = ("sudo", "timeout", "170", "apt-get")  # its own limit: this script may not stop what runs as root, and would wait forever


def run(*command: str | Path, **more) -> subprocess.CompletedProcess:
    return subprocess.run([str(part) for part in command], check=True, timeout=180, **more)


def install(file: Path) -> None:
    if sys.platform == "win32":
        run(file, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
    elif sys.platform == "darwin":
        disk = tempfile.mkdtemp()
        for last in (False, False, True):  # macOS is sometimes busy with another disk image
            if subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", disk, str(file)], check=last, timeout=180).returncode == 0:
                break
            time.sleep(5)
        assert os.readlink(f"{disk}/Applications") == "/Applications"
        run("ditto", f"{disk}/PaneChorus.app", HOME)
        run("hdiutil", "detach", "-force", disk)
    else:
        run(*APT, "install", "-y", "-qq", file.resolve())


def uninstall() -> None:
    if sys.platform == "win32":
        run(HOME / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES")
        wait(lambda: not PROGRAM.exists(), "the program is gone")  # it goes on for a moment in a copy of itself
    elif sys.platform == "darwin":
        shutil.rmtree(HOME)
    else:
        run(*APT, "remove", "-y", "-qq", "panechorus")
    assert not PROGRAM.exists()


def wait(ready, what: str, seconds: float = 90):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if value := ready():
                print("ok:", what, flush=True)
                return value
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.3)
    raise SystemExit(f"FAILED: {what}")


def call(method: str, path: str, token: str = TOKEN, body: dict | None = None):
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/api{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with OPENER.open(request, timeout=180) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, **json.load(exc)}


def running(data: Path) -> str:
    """The version that runs now. After the update it has a new secret, which it writes down for its own second start."""
    link = json.loads((data / "connection.json").read_text())
    return call("POST", "/bridge/window", link["token"], {})["version"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", type=Path, required=True)
    parser.add_argument("--new", type=Path, required=True)
    parser.add_argument("--version", required=True, help="of the new one")
    options = parser.parse_args()
    if PROGRAM.exists():
        sys.exit("There already is a PaneChorus on this computer.")

    content = options.new.read_bytes()
    release = {"tag_name": "v0.9.1", "body": "Pets can swim now.", "assets": [{
        "name": options.new.name, "size": len(content), "digest": "sha256:" + "0" * 64, "browser_download_url": f"{SERVER}/download/v/{options.new.name}"}]}

    class Releases(BaseHTTPRequestHandler):
        def do_GET(self):
            answer = json.dumps(release).encode() if self.path == "/latest" else content
            self.send_response(200)
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *_):
            pass

    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", 8791), Releases).serve_forever, daemon=True).start()

    data = Path(tempfile.mkdtemp())
    env = {**os.environ, "PANECHORUS_TOKEN": TOKEN, "PANECHORUS_HOME": str(data)}
    if sys.platform == "linux":  # nobody can type the password into the window of the system here
        (data / "bin").mkdir()
        (data / "bin/pkexec").write_text('#!/bin/sh\nexec sudo "$@"\n')
        (data / "bin/pkexec").chmod(0o755)
        env["PATH"] = f"{data / 'bin'}:{env['PATH']}"

    install(options.old)
    log = data / "app.log"
    first = subprocess.Popen([str(PROGRAM), "--no-window", "--port", str(PORT)], env=env, stdout=log.open("w"), stderr=subprocess.STDOUT)
    threading.Thread(target=first.wait, daemon=True).start()  # as a desktop does, or it would never count as ended
    try:
        assert wait(lambda: running(data), "the installed app starts") == "0.9.0"
        run(PROGRAM, "--port", str(PORT), env=env)  # shows the window of the first and ends, instead of complaining
        print("ok: a second start only shows the window", flush=True)
        settings = {"settings": {"maxAgentsAtOnce": 3}}
        call("PUT", "/settings", body=settings)
        # Another AI app keeps a copy of the program busy.
        helper = subprocess.Popen([str(PROGRAM), "--mcp"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        helper.stdin.write(b'{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}\n')
        helper.stdin.flush()
        assert json.loads(helper.stdout.readline())["result"]["tools"]  # also on Windows, where the program has no console
        print("ok: another AI app can talk to it", flush=True)

        call("POST", "/update/look", body={})
        update = call("GET", "/state")["update"]
        assert update["itself"] and update["version"] == "0.9.1" and "swim" in update["news"], update
        refused = call("POST", "/update/install", body={})
        assert refused.get("status") == 400 and "not what it should be" in refused["error"] and running(data) == "0.9.0", refused
        print("ok: a download with a wrong fingerprint is not used", flush=True)

        new = options.version
        release["tag_name"] = f"v{new}"
        release["assets"][0]["digest"] = "sha256:" + hashlib.sha256(content).hexdigest()
        call("POST", "/update/look", body={})
        began = time.monotonic()
        assert call("POST", "/update/install", body={}) == {"ok": True}
        wait(lambda: running(data) == new, f"it is version {new} now and runs again")
        print(f"The update took {time.monotonic() - began:.0f} seconds.", flush=True)
        assert json.loads((data / "state.json").read_text(encoding="utf-8"))["settings"]["maxAgentsAtOnce"] == 3
        print("ok: the settings are still there", flush=True)
        left = [p.name for p in HOME.parent.iterdir() if p.name.startswith((".PaneChorus", "PaneChorus.app.old"))]
        assert not left, left
        helper.kill()
    except BaseException:
        for file in (log, data / "update.log"):
            if file.exists():
                print(f"--- {file.name}\n{file.read_text(errors='replace')[-4000:]}", flush=True)
        raise
    stop = {"win32": ["taskkill", "/F", "/IM", "PaneChorus.exe"]}.get(sys.platform, ["pkill", "-f", str(PROGRAM)])
    subprocess.run(stop, check=False)
    time.sleep(2)
    uninstall()
    print("ok: it can be removed again", flush=True)


if __name__ == "__main__":
    main()
