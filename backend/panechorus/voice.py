"""Speech on this computer. An extra that the user downloads, and can remove again: nothing of it comes with PaneChorus.

``Voice`` downloads, checks and removes the parts and talks to ``serve``, a program of its own that turns speech into text and
tells voices apart. So a fault in there cannot take PaneChorus with it, and its memory is free again when nobody has spoken for a while.
"""

from __future__ import annotations

import asyncio
import ctypes
import hashlib
import json
import math
import platform
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Any, Callable

RATE = 16_000
LONGEST = 60  # seconds
QUIET_AFTER = 300  # seconds without speech, then the program ends
SAME_VOICE = 0.5  # with 40 people: 99% of the own voice was above it, and 0.3% of the voices of others
SHORTEST_TO_KNOW = 1.0  # seconds; less says too little about a voice

_PYPI = "https://files.pythonhosted.org/packages/"
_MODELS = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
# Every file is pinned: other content is not used. Engine: sherpa-onnx 2.0.4 (Apache 2.0). ``Recognizer`` below fits exactly this version.
ENGINES = {
    ("win32", "x86_64"): ("17/1c/c257f40d17c228c627961f7d65fbb2aa4397c7393cb6779b99eeb32f9947/sherpa_onnx_core-2.0.4-py3-none-win_amd64.whl",
                          "c4ae7a06bedc35b52f1278c2dbddd5d33758ae0573a11357bcf87577c8502574", 18_346_926),
    ("win32", "arm64"): ("3c/de/545af9003993f8e0ba6b282c35dfe3c239e9527a8641ee48c0a28ac8da17/sherpa_onnx_core-2.0.4-py3-none-win_arm64.whl",
                         "426811f4dccde002b962a422e4baa77e17f4089f3eac018621fc0d8701244d43", 17_480_540),
    ("linux", "x86_64"): ("eb/49/72fc824414b42d3f0729f9b6ed7f43c1c506b085b0f927f6217ebcbe6c02/sherpa_onnx_core-2.0.4-py3-none-manylinux2014_x86_64.whl",
                          "085a997fd0d12f1b0dcc98c72dfeed8127be31d88399fb28122c524cb4585698", 11_797_675),
    ("linux", "arm64"): ("5a/70/2f2e7e829a55e445dd63ab1833e4fdb7853f22eb35d165dff7175356ffec/sherpa_onnx_core-2.0.4-py3-none-manylinux2014_aarch64.whl",
                         "a3660eb06de68740740877fc9362ef871f2ea37f9bc4b9daf1b6309f5ede54a0", 14_456_127),
    ("darwin", "arm64"): ("23/9b/28d6b76762ced68a3f90328b14117edece2e833f276526b4ef24a1d1197e/sherpa_onnx_core-2.0.4-py3-none-macosx_11_0_arm64.whl",
                          "e5ee190b0ec1ffb00b8bacb1b4b3aed1ad6ae4d4d16b9a4f245244cfe9c18e4a", 10_553_817),
    ("darwin", "x86_64"): ("45/a3/2f56430a1ee89285ff7777d340a1ea243cec3344e72d2c57b8987477fdb2/sherpa_onnx_core-2.0.4-py3-none-macosx_10_15_x86_64.whl",
                           "aa987e6d3bc75b09608cb15b77d6310f5ca68e20c0ed0fd47cf973b1b3f852ca", 11_987_278),
}
# Moonshine v2 tiny (MIT), Parakeet TDT 0.6B v3 (CC BY 4.0, by NVIDIA), CAM++ from 3D-Speaker (Apache 2.0).
PARTS = {
    "english": ("asr-models/sherpa-onnx-moonshine-tiny-en-quantized-2026-02-27.tar.bz2", "9ec31b342d8fa3240c3b81b8f82e1cf7e3ac467c93ca5a999b741d5887164f8d", 29_858_559),
    "languages": ("asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2", "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1", 488_251_891),
    "owner": ("speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx", "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b", 28_281_165),
}
WANTED = (".ort", ".onnx", "tokens.txt", "LICENSE", "README.md")


class VoiceError(RuntimeError):
    """Worded for the user."""


def engine_for(system: str = sys.platform, machine: str = "") -> tuple[str, str, int] | None:
    machine = (machine or platform.machine()).lower()
    return ENGINES.get((system, {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)))


class Voice:
    def __init__(self, home: Path, changed: Callable[[], None] = lambda: None) -> None:
        self.folder, self._changed = home / "voice", changed
        self.progress: dict[str, Any] | None = None
        self._program: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()
        self._installing = asyncio.Lock()
        self._end: asyncio.TimerHandle | None = None

    # -- the parts ---------------------------------------------------------
    def has(self, part: str) -> bool:
        return (self.folder / part / "ready").exists()

    def state(self) -> dict:
        engine = engine_for()
        sizes = {part: round((size + (0 if self.has("engine") or not engine else engine[2])) / 1e6) for part, (_, _, size) in PARTS.items()}
        return {"possible": engine is not None, "parts": [p for p in PARTS if self.has(p) and self.has("engine")], "sizes": sizes,
                "progress": self.progress, "knowsOwner": (self.folder / "owner.json").exists()}

    async def install(self, part: str) -> None:
        from aiohttp import ClientError  # not in the voice program, which should stay small

        engine = engine_for()
        if part not in PARTS or not engine:
            raise VoiceError("This computer cannot do that.")
        if self._installing.locked():
            raise VoiceError("Something is still downloading.")
        async with self._installing:
            path, digest, size = PARTS[part]
            files = [(part, _MODELS + path, digest, size)]
            if not self.has("engine"):
                files.insert(0, ("engine", _PYPI + engine[0], *engine[1:]))
            total, done = sum(f[3] for f in files), 0
            self.progress = {"part": part, "percent": 0, "error": ""}
            self._changed()
            try:
                for name, url, digest, size in files:
                    await self._get(name, url, digest, lambda got, done=done: self._show(done + got, total))
                    done += size
                self.progress = None
            except (VoiceError, OSError, ClientError, TimeoutError, tarfile.TarError, zipfile.BadZipFile) as exc:
                self.progress["error"] = str(exc) if isinstance(exc, VoiceError) else f"The download did not work ({type(exc).__name__}). Try again."
            except asyncio.CancelledError:
                self.progress = None
                raise
            finally:
                shutil.rmtree(self.folder / "new", ignore_errors=True)
                self._changed()
            await self.stop()  # the next start finds the new part

    def _show(self, got: int, total: int) -> None:
        percent = min(99, 100 * got // total)
        if self.progress and self.progress["percent"] != percent:
            self.progress["percent"] = percent
            self._changed()

    async def _get(self, name: str, url: str, digest: str, got: Callable[[int], None]) -> None:
        new = self.folder / "new"
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(parents=True)
        packed, check, size = new / url.rsplit("/", 1)[1], hashlib.sha256(), 0
        import aiohttp

        timeout = aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=60)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session, session.get(url) as response:
            if response.status != 200:
                raise VoiceError(f"The download did not work (HTTP {response.status}). Try again later.")
            with packed.open("wb") as out:
                async for chunk in response.content.iter_chunked(1 << 18):
                    out.write(chunk)
                    check.update(chunk)
                    size += len(chunk)
                    got(size)
        if check.hexdigest() != digest:
            raise VoiceError("The download is not what it should be, so it was deleted. Nothing of it was used.")
        await asyncio.to_thread(self._unpack, packed, self.folder / name)

    @staticmethod
    def _unpack(packed: Path, to: Path) -> None:
        """Only the files that are needed, all into one folder, whatever paths the archive has."""
        shutil.rmtree(to, ignore_errors=True)
        to.mkdir()
        if packed.suffix == ".whl":
            with zipfile.ZipFile(packed) as archive:
                for entry in archive.namelist():
                    if entry.startswith("sherpa_onnx/lib/") and entry.endswith((".dll", ".so", ".dylib")):
                        (to / Path(entry).name).write_bytes(archive.read(entry))
        elif packed.suffix == ".bz2":
            with tarfile.open(packed) as archive:
                for entry in archive:
                    if entry.isfile() and entry.name.endswith(WANTED) and (source := archive.extractfile(entry)):
                        with (to / Path(entry.name).name).open("wb") as out:
                            shutil.copyfileobj(source, out)
        else:
            shutil.move(packed, to / "model.onnx")
        (to / "ready").touch()

    async def remove(self, part: str = "") -> None:
        """One part, or everything, with what it learned about the user's voice."""
        if self._installing.locked():
            raise VoiceError("Something is still downloading.")
        await self.stop()
        if part in PARTS:
            shutil.rmtree(self.folder / part, ignore_errors=True)
            if part == "owner":
                self.forget_owner()
        elif not part:
            shutil.rmtree(self.folder, ignore_errors=True)
        if not part and self.folder.exists():
            raise VoiceError("Some of it is still in use. Close PaneChorus and try again.")
        self._changed()

    # -- using it ----------------------------------------------------------
    async def hear(self, sound: bytes, only_owner: bool = False) -> dict:
        """The text of 16-bit mono sound, and whether the owner said it. ``sound`` is used once and kept nowhere."""
        part = "languages" if self.has("languages") else "english"
        if not self.has(part) or not self.has("engine"):
            raise VoiceError("Voice is not downloaded yet.")
        if only_owner and not await self.is_owner(sound):
            return {"text": "", "owner": False}
        answer = await self._ask("text", part, sound)
        return {"text": answer["text"].strip(), "owner": True if only_owner else None}

    async def is_owner(self, sound: bytes) -> bool:
        """Good for ignoring other people. Not for permissions: a recording of the owner sounds like the owner."""
        known = self._owner()
        if len(sound) < SHORTEST_TO_KNOW * RATE * 2:
            raise VoiceError("That was too short to know your voice. Say a little more.")
        return _alike((await self._ask("voice", "owner", sound))["voice"], known) >= SAME_VOICE

    async def learn_owner(self, sounds: list[bytes]) -> None:
        if not self.has("owner"):
            raise VoiceError("Voice recognition is not downloaded yet.")
        if sum(map(len, sounds)) < 5 * RATE * 2:
            raise VoiceError("That was too short. Read the sentences aloud, please.")
        voices = [(await self._ask("voice", "owner", sound))["voice"] for sound in sounds]
        if any(_alike(voices[0], voice) < 0.4 for voice in voices[1:]):
            raise VoiceError("The recordings do not sound like one voice. Try again in a quiet place.")
        mean = [sum(column) for column in zip(*voices)]
        (self.folder / "owner.json").write_text(json.dumps(mean), encoding="utf-8")
        self._changed()

    def _owner(self) -> list[float]:
        try:
            return json.loads((self.folder / "owner.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise VoiceError("PaneChorus does not know your voice yet. See Voice under Settings.") from exc

    def forget_owner(self) -> None:
        (self.folder / "owner.json").unlink(missing_ok=True)
        self._changed()

    async def warm_up(self) -> None:
        """Load the model while the user starts to speak, so that the answer comes at once."""
        part = "languages" if self.has("languages") else "english"
        if self.has(part) and self.has("engine"):
            await self._ask("text", part, bytes(RATE))

    async def _ask(self, what: str, part: str, sound: bytes) -> dict:
        if len(sound) > LONGEST * RATE * 2:
            raise VoiceError(f"That was longer than {LONGEST} seconds.")
        async with self._lock:
            if self._end:
                self._end.cancel()
            for attempt in (1, 2):
                if self._program is None or self._program.returncode is not None:
                    command = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "panechorus"]
                    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}  # type: ignore[attr-defined]
                    self._program = await asyncio.create_subprocess_exec(
                        *command, "--voice", str(self.folder), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        cwd=None if getattr(sys, "frozen", False) else Path(__file__).parents[1], limit=1 << 20, **hidden)
                try:
                    assert self._program.stdin and self._program.stdout
                    self._program.stdin.write(json.dumps({"what": what, "part": part, "bytes": len(sound)}).encode() + b"\n" + sound)
                    await self._program.stdin.drain()
                    line = await asyncio.wait_for(self._program.stdout.readline(), 60)
                    answer = json.loads(line)
                    break
                except (OSError, ValueError, TimeoutError) as exc:
                    self._kill()
                    if attempt == 2:
                        raise VoiceError("The voice program stopped. Remove voice under Settings and download it again.") from exc
            self._end = asyncio.get_running_loop().call_later(QUIET_AFTER, self._kill)
        if answer.get("error"):
            raise VoiceError(f"The voice program could not do that: {answer['error']}")
        return answer

    def _kill(self) -> None:
        if self._program and self._program.returncode is None:
            try:
                self._program.kill()
            except ProcessLookupError:
                pass

    async def stop(self) -> None:
        if self._end:
            self._end.cancel()
        self._kill()
        if self._program:
            await self._program.wait()
            self._program = None


def _alike(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b)) / ((math.hypot(*a) * math.hypot(*b)) or 1)


# -- the program of its own -------------------------------------------------
# These follow c-api.h of sherpa-onnx 2.0.4: s is text, i a whole number, f a number with a point. Only what is set below matters, the rest stays empty.
_LAYOUT = {
    "feat": "ii", "transducer": "sss", "paraformer": "s", "nemo": "s", "whisper": "ssssiii", "tdnn": "s", "general": "siisssss", "sense": "ssi",
    "moonshine": "sssss", "fire_red": "ss", "dolphin": "s", "zipformer": "s", "canary": "ssssi", "wenet": "s", "omnilingual": "s", "medasr": "s",
    "funasr": "ssssssiffisis", "fire_red_ctc": "s", "qwen": "ssssiiffis", "cohere": "sssii", "w2v_bert": "s", "kaldi": "s",
}
_AFTER = {"lm": "sf", "search": "sisfssf", "homophones": "sss", "fst": "si"}
_KINDS = {"s": ctypes.c_char_p, "i": ctypes.c_int32, "f": ctypes.c_float}


def _struct(name: str, kinds: str) -> type[ctypes.Structure]:
    return type(name, (ctypes.Structure,), {"_fields_": [(f"_{n}", _KINDS[kind]) for n, kind in enumerate(kinds)]})


_Model = type("_Model", (ctypes.Structure,), {"_fields_": [(n, _struct(n, k)) for n, k in _LAYOUT.items() if n != "feat"]})
_Config = type("_Config", (ctypes.Structure,), {"_fields_": [
    ("feat", _struct("feat", _LAYOUT["feat"])), ("model", _Model), *[(n, _struct(n, k)) for n, k in _AFTER.items()]]})
_VoiceConfig = _struct("_VoiceConfig", "siis")


class _Heard(ctypes.Structure):
    _fields_ = [("text", ctypes.c_char_p)]


def _library(folder: Path) -> ctypes.CDLL:
    if sys.platform == "win32":
        import os

        os.add_dll_directory(str(folder))
        ctypes.CDLL(str(folder / "onnxruntime.dll"))  # this one, and not the older one that Windows brings along
        library = ctypes.CDLL(str(folder / "sherpa-onnx-c-api.dll"))
    else:
        ending = "dylib" if sys.platform == "darwin" else "so"
        ctypes.CDLL(str(folder / f"libonnxruntime.{ending}"), mode=ctypes.RTLD_GLOBAL)
        library = ctypes.CDLL(str(folder / f"libsherpa-onnx-c-api.{ending}"))
    pointer, floats = ctypes.c_void_p, ctypes.POINTER(ctypes.c_float)
    for name, gives, takes in (
        ("CreateOfflineRecognizer", pointer, [ctypes.POINTER(_Config)]), ("CreateOfflineStream", pointer, [pointer]),
        ("AcceptWaveformOffline", None, [pointer, ctypes.c_int32, floats, ctypes.c_int32]), ("DecodeOfflineStream", None, [pointer, pointer]),
        ("GetOfflineStreamResult", ctypes.POINTER(_Heard), [pointer]), ("DestroyOfflineRecognizerResult", None, [ctypes.POINTER(_Heard)]),
        ("DestroyOfflineStream", None, [pointer]), ("CreateSpeakerEmbeddingExtractor", pointer, [ctypes.POINTER(_VoiceConfig)]),
        ("SpeakerEmbeddingExtractorDim", ctypes.c_int32, [pointer]), ("SpeakerEmbeddingExtractorCreateStream", pointer, [pointer]),
        ("OnlineStreamAcceptWaveform", None, [pointer, ctypes.c_int32, floats, ctypes.c_int32]), ("OnlineStreamInputFinished", None, [pointer]),
        ("SpeakerEmbeddingExtractorIsReady", ctypes.c_int32, [pointer, pointer]),
        ("SpeakerEmbeddingExtractorComputeEmbedding", floats, [pointer, pointer]), ("SpeakerEmbeddingExtractorDestroyEmbedding", None, [floats]),
        ("DestroyOnlineStream", None, [pointer]), ("GetVersionStr", ctypes.c_char_p, []),
    ):
        function = getattr(library, "SherpaOnnx" + name)
        function.restype, function.argtypes = gives, takes
        setattr(library, name, function)
    if (version := library.GetVersionStr()) != b"2.0.4":
        raise VoiceError(f"unexpected version {version!r}")
    return library


def _recognizer(library: ctypes.CDLL, folder: Path, threads: int) -> int:
    def file(name: str) -> bytes:
        return str(folder / name).encode()

    config = _Config()
    config.feat._0, config.feat._1 = RATE, 80
    general = config.model.general
    general._0, general._1, general._3 = file("tokens.txt"), threads, b"cpu"
    if (folder / "encoder_model.ort").exists():
        config.model.moonshine._1, config.model.moonshine._4 = file("encoder_model.ort"), file("decoder_model_merged.ort")
    else:
        config.model.transducer._0, config.model.transducer._1, config.model.transducer._2 = map(file, ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx"))
        general._4 = b"nemo_transducer"
    config.search._0, config.search._1 = b"greedy_search", 4
    return library.CreateOfflineRecognizer(ctypes.byref(config))


def _text(library: ctypes.CDLL, recognizer: int, samples: Any, count: int) -> str:
    stream = library.CreateOfflineStream(recognizer)
    library.AcceptWaveformOffline(stream, RATE, samples, count)
    library.DecodeOfflineStream(recognizer, stream)
    heard = library.GetOfflineStreamResult(stream)
    text = (heard.contents.text or b"").decode("utf-8", "replace")
    library.DestroyOfflineRecognizerResult(heard)
    library.DestroyOfflineStream(stream)
    return text


def _voice(library: ctypes.CDLL, extractor: int, samples: Any, count: int) -> list[float]:
    stream = library.SpeakerEmbeddingExtractorCreateStream(extractor)
    library.OnlineStreamAcceptWaveform(stream, RATE, samples, count)
    library.OnlineStreamInputFinished(stream)
    if not library.SpeakerEmbeddingExtractorIsReady(extractor, stream):
        raise VoiceError("too short")
    found = library.SpeakerEmbeddingExtractorComputeEmbedding(extractor, stream)
    voice = found[:library.SpeakerEmbeddingExtractorDim(extractor)]
    library.SpeakerEmbeddingExtractorDestroyEmbedding(found)
    library.DestroyOnlineStream(stream)
    size = math.hypot(*voice) or 1
    return [round(x / size, 6) for x in voice]


def serve(folder: Path) -> None:
    """Reads one line of JSON and then the sound, writes one line of JSON, until PaneChorus closes the connection."""
    import os

    threads = max(1, min(4, (os.cpu_count() or 2) - 1))
    source, out = sys.stdin.buffer, sys.stdout.buffer
    library, loaded = None, {}
    while line := source.readline():
        asked = json.loads(line)
        sound = source.read(asked["bytes"])
        try:
            library = library or _library(folder / "engine")
            part = asked["part"]
            if part not in loaded:
                if asked["what"] == "text":
                    loaded[part] = _recognizer(library, folder / part, threads)
                else:
                    loaded[part] = library.CreateSpeakerEmbeddingExtractor(ctypes.byref(_VoiceConfig(str(folder / part / "model.onnx").encode(), min(2, threads), 0, b"cpu")))
                if not loaded[part]:
                    raise VoiceError("the model did not load")
            count = len(sound) // 2
            samples = (ctypes.c_float * count)(*(x / 32768 for x in struct.unpack(f"<{count}h", sound[:2 * count])))
            answer: dict[str, Any] = {"text": _text(library, loaded[part], samples, count)} if asked["what"] == "text" else {"voice": _voice(library, loaded[part], samples, count)}
        except (OSError, VoiceError, AttributeError) as exc:
            answer = {"error": str(exc)[:300]}
        out.write(json.dumps(answer).encode() + b"\n")
        out.flush()
