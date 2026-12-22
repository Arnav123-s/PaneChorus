import asyncio
import base64
import hashlib
import io
import json
import tarfile
import wave
import zipfile

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from panechorus import service_voice, voice
from panechorus.providers import ProviderError
from panechorus.voice import Voice, VoiceError


def archive(files, kind):
    packed = io.BytesIO()
    if kind == "whl":
        with zipfile.ZipFile(packed, "w") as out:
            for name, content in files.items():
                out.writestr(name, content)
    else:
        with tarfile.open(fileobj=packed, mode="w:bz2") as out:
            for name, content in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(content)
                out.addfile(info, io.BytesIO(content))
    return packed.getvalue()


@pytest.fixture
async def downloads(monkeypatch):
    files = {
        "engine.whl": archive({"sherpa_onnx/lib/a.so": b"lib", "sherpa_onnx/lib/a.lib": b"no", "other.so": b"no"}, "whl"),
        "english.tar.bz2": archive({"model/tokens.txt": b"t", "../../../escaped.onnx": b"m", "model/test_wavs/0.wav": b"no"}, "bz2"),
        "owner.onnx": b"voices",
    }
    app = web.Application()
    app.router.add_get("/{name}", lambda request: web.Response(body=files[request.match_info["name"]]))
    async with TestServer(app) as server:
        base = str(server.make_url("/"))
        monkeypatch.setattr(voice, "_PYPI", base)
        monkeypatch.setattr(voice, "_MODELS", base)

        def pin(name):
            return name, hashlib.sha256(files[name]).hexdigest(), len(files[name])

        engine = pin("engine.whl")
        monkeypatch.setattr(voice, "engine_for", lambda: engine)
        monkeypatch.setattr(voice, "PARTS", {"english": pin("english.tar.bz2"), "languages": pin("english.tar.bz2"), "owner": pin("owner.onnx")})
        yield files


async def test_voice_is_an_extra_that_comes_and_goes(tmp_path, downloads):
    seen = []
    mine = Voice(tmp_path, lambda: seen.append(json.dumps(mine.progress)))
    assert mine.state()["parts"] == [] and not mine.folder.exists()
    with pytest.raises(VoiceError, match="not downloaded"):
        await mine.hear(b"\0" * 1000)
    await mine.install("english")
    await mine.install("owner")
    assert mine.state()["parts"] == ["english", "owner"] and mine.progress is None and len(seen) > 2
    # Only what is needed, and nothing outside its folder, whatever the archive says.
    found = sorted(str(p.relative_to(tmp_path)).replace("\\", "/") for p in tmp_path.rglob("*") if p.is_file())
    assert found == ["voice/engine/a.so", "voice/engine/ready", "voice/english/escaped.onnx", "voice/english/ready", "voice/english/tokens.txt",
                     "voice/owner/model.onnx", "voice/owner/ready"]
    (mine.folder / "owner.json").write_text("[1]")
    await mine.remove("owner")
    assert mine.state()["parts"] == ["english"] and not mine.state()["knowsOwner"]
    await mine.remove()
    assert not mine.folder.exists()


async def test_a_changed_download_is_not_used(tmp_path, downloads):
    mine = Voice(tmp_path)
    downloads["engine.whl"] += b"!"
    await mine.install("english")
    assert "not what it should be" in mine.progress["error"] and mine.state()["parts"] == []
    assert not any(p.is_file() for p in mine.folder.rglob("*"))


async def test_it_only_listens_to_its_owner(tmp_path, monkeypatch):
    mine, asked = Voice(tmp_path), []
    monkeypatch.setattr(mine, "has", lambda part: True)
    mine.folder.mkdir()

    async def ask(what, part, sound):
        asked.append(what)
        return {"voice": [1.0, 0.1] if sound[0] == 1 else [0.1, 1.0]} if what == "voice" else {"text": " hello "}

    monkeypatch.setattr(mine, "_ask", ask)
    me, other = b"\1" * 80_000, b"\2" * 80_000
    with pytest.raises(VoiceError, match="does not know your voice"):
        await mine.hear(me, True)
    with pytest.raises(VoiceError, match="too short"):
        await mine.learn_owner([me])
    with pytest.raises(VoiceError, match="one voice"):
        await mine.learn_owner([me, other])
    await mine.learn_owner([me, me])
    asked.clear()
    assert await mine.hear(me, True) == {"text": "hello", "owner": True}
    assert await mine.hear(other, True) == {"text": "", "owner": False}
    assert asked == ["voice", "text", "voice"]  # what others say is not even turned into text
    with pytest.raises(VoiceError, match="Say a little more"):
        await mine.hear(me[:1000], True)


async def test_a_voice_program_that_dies_is_an_error_and_not_a_crash(tmp_path, monkeypatch):
    mine = Voice(tmp_path)
    monkeypatch.setattr(mine, "has", lambda part: True)
    with pytest.raises(VoiceError, match="could not do that|stopped"):  # there is no library in its folder
        await mine.hear(b"\0" * 32_000)
    await mine.stop()


def test_every_system_has_an_engine():
    for system in ("win32", "linux", "darwin"):
        for machine in ("AMD64", "aarch64", "arm64", "x86_64"):
            path, digest, size = voice.engine_for(system, machine)
            assert len(digest) == 64 and size > 1e7 and "2.0.4" in path
    assert voice.engine_for("linux", "riscv64") is None


async def test_the_voice_of_a_service(monkeypatch):
    asked = []

    async def hear(request):
        form = await request.post()
        with wave.open(io.BytesIO(form["file"].file.read())) as sound:
            asked.append((request.headers["Authorization"], form["model"], sound.getframerate(), sound.getnframes()))
        return web.json_response({"text": " Open Calculator. "})

    async def speak(request):
        asked.append(await request.json())
        return web.Response(body=b"RIFF")

    async def gemini(request):
        data = await request.json()
        asked.append((request.headers["x-goog-api-key"], request.match_info["model"]))
        if "generationConfig" in data:
            return web.json_response({"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(b"\0\0" * 24).decode()}}]}}]})
        return web.json_response({"candidates": [{"content": {"parts": [{"text": "Hello"}]}}]})

    app = web.Application()
    app.router.add_post("/v1/audio/transcriptions", hear)
    app.router.add_post("/v1/audio/speech", speak)
    app.router.add_post("/v1beta/models/{model}", gemini)
    monkeypatch.setattr(service_voice, "get_key", lambda agent: "k")
    monkeypatch.setattr("panechorus.providers.get_key", lambda agent: "k")
    async with TestServer(app) as server:
        monkeypatch.setitem(service_voice.SERVICES, "127.0.0.1", ("ears", "mouth", ["a", "b"]))
        monkeypatch.setattr(service_voice, "GEMINI_ENDPOINT", str(server.make_url("/v1beta/openai")))
        agent = {"name": "Ada", "provider": "openai_compatible", "model": "m", "endpoint": str(server.make_url("/v1"))}
        assert await service_voice.hear(agent, b"\0\0" * 160) == "Open Calculator."
        assert asked.pop() == ("Bearer k", "ears", 16_000, 160)
        assert await service_voice.speak(agent, "Hi" * 500, 3) == b"RIFF"
        assert asked[-1]["voice"] == "b" and len(asked.pop()["input"]) == service_voice.LONGEST_TEXT
        google = {"name": "Gem", "provider": "gemini", "model": "flash", "endpoint": ""}
        assert await service_voice.hear(google, b"\0\0") == "Hello"
        with wave.open(io.BytesIO(await service_voice.speak(google, "Hi", 1))) as sound:
            assert (sound.getframerate(), sound.getnframes()) == (24_000, 24)
        assert [a[1].split(":")[0] for a in asked] == ["flash", service_voice.GEMINI_SPEAKS]
    for plan in ({"provider": "claude_cli"}, {"provider": "openai_compatible", "endpoint": "http://127.0.0.2:1/v1"}):
        assert service_voice.offers(plan) == {"hears": False, "speaks": False}
        with pytest.raises(ProviderError):
            await service_voice.hear({"name": "x", **plan}, b"")
    await asyncio.sleep(0)
