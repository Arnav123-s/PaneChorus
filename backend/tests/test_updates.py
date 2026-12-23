"""New versions. That a real installer replaces a real app is checked by installer/check_update.py on every system."""

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from panechorus import mcp_bridge, updates
from panechorus.updates import UpdateError, Updates, installed, numbers

CONTENT = b"the new version" * 1000


def test_only_plain_versions_count():
    assert numbers("v1.10.0") > numbers("1.9.3") > numbers("v1.9.0")
    assert not numbers("v2.0.0-beta1") and not numbers("nightly") and not numbers("")


@pytest.fixture
async def releases(monkeypatch):
    told = {"tag_name": "v9.0.0", "body": "Pets can swim.", "assets": []}
    app = web.Application()
    app.add_routes([web.get("/latest", lambda _r: web.json_response(told) if told else web.Response(status=404)), web.get("/download/{name}", lambda _r: web.Response(body=CONTENT))])
    async with TestServer(app) as server:
        address = str(server.make_url("/")).rstrip("/")
        monkeypatch.setattr(updates, "RELEASES", f"{address}/latest")
        monkeypatch.setattr(updates, "DOWNLOADS", f"{address}/download/")
        told["assets"].append({"name": "panechorus.deb", "size": len(CONTENT), "digest": "sha256:" + hashlib.sha256(CONTENT).hexdigest(),
                               "browser_download_url": f"{address}/download/panechorus.deb"})
        yield told


@pytest.fixture
def updater(tmp_path, monkeypatch):
    busy, used, ended = [], [], []
    made = Updates(tmp_path, lambda: True, lambda: bool(busy))
    made.how, made.quit = "linux", lambda: ended.append(True)

    async def use(packed):
        used.append(packed.read_bytes())

    monkeypatch.setattr(made, "_linux", use)
    made.busy, made.used, made.ended = busy, used, ended
    return made


async def test_finds_a_newer_version_and_starts_again_with_it(releases, updater):
    await updater.look()
    assert updater.state()["version"] == "9.0.0" and updater.state()["itself"] and updater.state()["news"] == "Pets can swim."
    assert not updater.used and not updater.ended  # nothing happens by itself
    await updater.install()
    assert updater.used == [CONTENT] and updater.ended and updater.percent == 100


@pytest.mark.parametrize("change", [{"tag_name": "v1.0.0"}, {"tag_name": "v0.1.0"}, {"tag_name": "test"}])
async def test_nothing_newer(releases, updater, change):
    releases.update(change)
    await updater.look()
    assert updater.state()["version"] == "" and updater.looked


async def test_no_release_yet(releases, updater):
    releases.clear()
    await updater.look()
    assert updater.state()["version"] == "" and updater.looked


@pytest.mark.parametrize("change", [{"digest": None}, {"digest": "md5:1"}, {"browser_download_url": "https://evil.test/panechorus.deb"}, {"name": "other.deb"}])
async def test_a_file_it_cannot_trust_is_only_a_link(releases, updater, change):
    releases["assets"][0].update(change)
    await updater.look()
    assert updater.state()["version"] == "9.0.0" and not updater.state()["itself"]
    with pytest.raises(UpdateError, match="download the new version"):
        await updater.install()


async def test_a_wrong_fingerprint_is_never_used(releases, updater):
    releases["assets"][0]["digest"] = "sha256:" + "0" * 64
    await updater.look()
    with pytest.raises(UpdateError, match="not what it should be"):
        await updater.install()
    assert not updater.used and not updater.ended and updater.percent is None and not updater.folder.exists()
    assert "not what it should be" in updater.state()["error"]


async def test_never_while_agents_work(releases, updater):
    await updater.look()
    updater.busy.append(True)
    with pytest.raises(UpdateError, match="still working"):
        await updater.install()
    assert not updater.used and not updater.ended


async def test_a_failed_installation_leaves_it_running(releases, updater, monkeypatch):
    async def fail(_packed):
        raise PermissionError("no")

    monkeypatch.setattr(updater, "_linux", fail)
    await updater.look()
    with pytest.raises(UpdateError, match="stays as it is"):
        await updater.install()
    assert not updater.ended and updater.percent is None


@pytest.mark.skipif(sys.platform == "win32", reason="a Mac, played with a shell")
@pytest.mark.parametrize("busy", [2, 9])
async def test_a_mac_that_is_busy_with_another_disk_image_gets_a_moment(tmp_path, monkeypatch, busy):
    """On a real one: "hdiutil: attach failed - Resource temporarily unavailable"."""
    tries, disk = tmp_path / "tries", tmp_path / "disk"
    program = tmp_path / "hdiutil"
    program.write_text(f'#!/bin/sh\necho x >> "{tries}"\n[ $(wc -l < "{tries}") -gt {busy} ] && mkdir "{disk}"\n')
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setattr(updates.os.path, "ismount", lambda place: place == disk and disk.exists())
    monkeypatch.setattr(updates, "BUSY", 0.01)
    if busy == 2:
        await updates._open_image(tmp_path / "PaneChorus.dmg", disk)
        assert disk.exists()
    else:
        with pytest.raises(updates.UpdateError):
            await updates._open_image(tmp_path / "PaneChorus.dmg", disk)
    assert len(tries.read_text().split()) == 3


def test_knows_how_it_was_installed(tmp_path, monkeypatch):
    assert installed() == ""  # from its source
    program = tmp_path / "PaneChorus.exe"
    assert installed(program, "win32") == ""
    (tmp_path / "unins000.exe").touch()
    assert installed(program, "win32") == "windows"
    app = tmp_path / "PaneChorus.app/Contents/MacOS/PaneChorus"
    app.parent.mkdir(parents=True)
    assert installed(app, "darwin") == "mac"
    moved = tmp_path / "AppTranslocation/x/PaneChorus.app/Contents/MacOS/PaneChorus"
    moved.parent.mkdir(parents=True)
    assert installed(moved, "darwin") == ""
    monkeypatch.setattr(updates.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert installed(Path("/opt/panechorus/PaneChorus"), "linux") == "linux" and installed(tmp_path / "PaneChorus", "linux") == ""


@pytest.mark.skipif(sys.platform == "win32", reason="there the setup program does this")
@pytest.mark.parametrize("fits", [True, False])
def test_the_app_is_swapped_after_its_end_or_stays(tmp_path, fits):
    """The script for a Mac, with stand-ins for its two programs."""
    app, new, tools = tmp_path / "Pane Chorus.app", tmp_path / ".new", tmp_path / "tools"
    for folder in (app, tools, *([new] if fits else [])):
        folder.mkdir()
    (app / "old").touch()
    if fits:
        (new / "new").touch()
    for name in ("open", "tccutil"):
        (tools / name).write_text(f'#!/bin/sh\necho {name} "$@" >> "{tmp_path}/log"\n')
        (tools / name).chmod(0o755)
    before = subprocess.Popen(["sleep", "0.6"])
    script = subprocess.Popen(["/bin/sh", "-c", updates.MAC_AGAIN, "sh", str(before.pid), str(app), str(new), "yes", "--port", "5"],
                              env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
    time.sleep(0.3)
    assert (app / "old").exists()  # it still runs
    before.wait()
    assert script.wait(20) == 0
    assert [p.name for p in app.iterdir()] == ["new" if fits else "old"]
    log = (tmp_path / "log").read_text()
    assert log.endswith(f"open -n {app} --args --port 5\n") and ("tccutil reset Accessibility io.github" in log) == fits
    assert not Path(f"{app}.old").exists()


def test_a_second_start_shows_the_window_of_the_first(tmp_path, monkeypatch):
    monkeypatch.setenv("PANECHORUS_HOME", str(tmp_path))
    assert not mcp_bridge.show_window(5)  # nothing runs
    (tmp_path / "connection.json").write_text(json.dumps({"port": 5, "token": "t"}))
    asked = []
    monkeypatch.setattr(mcp_bridge, "_call", lambda *given: asked.append(given) or {"version": "1"})
    assert mcp_bridge.show_window(5) and asked == [("POST", "/window", {})]
    assert not mcp_bridge.show_window(6)  # another one, at another port


@pytest.mark.parametrize("times", [1, 2])
def test_quit_from_the_app(tmp_path, times):
    """``times``: a double click must not break off the tidying up."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = {**os.environ, "PANECHORUS_HOME": str(tmp_path), "PANECHORUS_TOKEN": "t"}
    app = subprocess.Popen([sys.executable, "-m", "panechorus", "--no-window", "--port", str(port)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        import urllib.request

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        ask = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", method="POST", headers={"Authorization": "Bearer t"})
        for _ in range(150):
            try:
                for _ in range(times):
                    opener.open(ask, timeout=5)
                break
            except OSError:
                time.sleep(0.1)
        assert app.wait(20) == 0
        assert not (tmp_path / "connection.json").exists()  # it had time to tidy up
    finally:
        if app.poll() is None:
            app.kill()
            app.wait()
