"""Does voice really work on this system? Downloads the parts like the app does, and checks them with recordings of real people.

``python demo/voice_check.py`` for the small English part, with ``languages`` also for the large one.
"""

from __future__ import annotations

import asyncio
import io
import re
import sys
import tarfile
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from panechorus.voice import Voice  # noqa: E402

# Three people from LibriSpeech (CC BY 4.0).
RECORDINGS = "https://github.com/mozilla/DeepSpeech/releases/download/v0.8.2/audio-0.8.2.tar.gz"
SAID = {"2830-3980-0043": "experience proves this", "4507-16021-0012": "why should one halt on the way", "8455-210777-0068": "your power is sufficient i said"}


async def check(part: str) -> bool:
    with urllib.request.urlopen(RECORDINGS, timeout=60) as response:
        archive = tarfile.open(fileobj=io.BytesIO(response.read()))
    sounds = {}
    for entry in archive:
        if (name := Path(entry.name).stem) in SAID and entry.name.endswith(".wav") and (file := archive.extractfile(entry)):
            with wave.open(file) as sound:
                sounds[name] = sound.readframes(sound.getnframes())
    good = True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        voice = Voice(Path(home))
        for name in (part, "owner"):
            await voice.install(name)
            assert not voice.progress, voice.progress
        begin = time.monotonic()
        await voice.warm_up()
        lines, wrong, words = [f"loads in {time.monotonic() - begin:.1f} s"], 0, 0
        for name, sound in sounds.items():
            begin = time.monotonic()
            text = (await voice.hear(sound))["text"]
            heard, said = re.sub(r"[^a-z ]", "", text.lower()).split(), SAID[name].split()
            wrong += sum(a != b for a, b in zip(heard, said)) + abs(len(heard) - len(said))
            words += len(said)
            lines.append(f"{len(sound) / 32000:.1f} s of speech in {time.monotonic() - begin:.2f} s: {text}")
        good &= wrong <= words * 0.15
        me, *others = sounds.values()
        await voice.learn_owner([me * 3])  # one short sentence is all there is of each
        known = [(await voice.hear(me, True))["owner"], *[(await voice.hear(other, True))["owner"] for other in others]]
        good &= known == [True, False, False]
        lines.append(f"{wrong} of {words} words wrong; knows its owner and nobody else: {known == [True, False, False]}")
        await voice.remove()
        good &= not voice.folder.exists()
        lines.append(f"removed without a trace: {not voice.folder.exists()}")
    print(f"::{'notice' if good else 'error'} title=Voice on {sys.platform}, {part}::" + "%0A".join(lines))
    return good


if __name__ == "__main__":
    parts = ["english", *(["languages"] if "languages" in sys.argv else [])]
    sys.exit(0 if all([asyncio.run(check(part)) for part in parts]) else 1)
