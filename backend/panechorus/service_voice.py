"""The voice of a service that the user has an API key for, if they choose it over the one on their computer.

Plans such as ChatGPT Plus or Claude Max do not let other programs use their voice, so only API keys are offered.
"""

from __future__ import annotations

import base64
import io
import json
import wave
from typing import Any
from urllib.parse import urlsplit

import aiohttp

from .providers import GEMINI_ENDPOINT, ProviderError, _endpoint, _error_text, _headers, get_key
from .voice import RATE

# Host of an OpenAI-style service: its models for hearing and for speaking, and voices.
SERVICES: dict[str, tuple[str, str, list[str]]] = {
    "api.openai.com": ("gpt-4o-mini-transcribe", "gpt-4o-mini-tts", ["alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"]),
    "api.groq.com": ("whisper-large-v3-turbo", "", []),
}
GEMINI_SPEAKS = "gemini-3.1-flash-tts-preview"
GEMINI_VOICES = ["Kore", "Puck", "Charon", "Fenrir", "Aoede", "Leda", "Orus", "Zephyr"]
LONGEST_TEXT = 300


def offers(agent: dict) -> dict[str, bool]:
    """What this agent's service can do."""
    if agent["provider"] == "gemini":
        return {"hears": True, "speaks": True}
    service = SERVICES.get(urlsplit(agent.get("endpoint") or "").hostname or "") if agent["provider"] == "openai_compatible" else None
    return {"hears": bool(service), "speaks": bool(service and service[1])}


def _wav(sound: bytes, rate: int) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(sound)
    return file.getvalue()


async def _send(agent: dict, url: str, headers: dict, **what: Any) -> bytes:
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session, session.post(url, headers=headers, **what) as response:
            if response.status == 200:
                return await response.read()
            try:
                problem = _error_text(await response.json(content_type=None))
            except ValueError:
                problem = ""
            raise ProviderError(f"The voice of {agent['name']}'s service did not work (HTTP {response.status}). {problem}".strip())
    except (aiohttp.ClientError, TimeoutError) as exc:
        raise ProviderError(f"The voice of {agent['name']}'s service could not be reached.") from exc


async def _gemini(agent: dict, model: str, request: dict) -> dict:
    key = get_key(agent)
    if not key:
        raise ProviderError(f"{agent['name']} has no API key.")
    url = f"{GEMINI_ENDPOINT.rstrip('/').removesuffix('/openai')}/models/{model}:generateContent"
    answer = json.loads(await _send(agent, url, {"x-goog-api-key": key}, json=request))
    try:
        return answer["candidates"][0]["content"]["parts"][0]
    except (KeyError, IndexError, TypeError):
        return {}


async def hear(agent: dict, sound: bytes) -> str:
    if not offers(agent)["hears"]:
        raise ProviderError(f"{agent['name']}'s service does not offer this.")
    if agent["provider"] == "gemini":
        part = await _gemini(agent, agent["model"], {"contents": [{"parts": [
            {"text": "Write down exactly what is said, and nothing else. If nobody speaks, answer with an empty text."},
            {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(_wav(sound, RATE)).decode()}}]}]})
        return str(part.get("text") or "").strip()
    form = aiohttp.FormData()
    form.add_field("model", SERVICES[urlsplit(agent["endpoint"]).hostname or ""][0])
    form.add_field("response_format", "json")
    form.add_field("file", _wav(sound, RATE), filename="speech.wav", content_type="audio/wav")
    return str(json.loads(await _send(agent, f"{_endpoint(agent)}/audio/transcriptions", _headers(agent), data=form)).get("text") or "").strip()


async def speak(agent: dict, text: str, sound_of: int) -> bytes:
    """A WAV file. ``sound_of``: a number of the agent that speaks, so that it always has the same voice."""
    if not offers(agent)["speaks"]:
        raise ProviderError(f"{agent['name']}'s service does not offer this.")
    text = text[:LONGEST_TEXT]
    if agent["provider"] == "gemini":
        voice = GEMINI_VOICES[sound_of % len(GEMINI_VOICES)]
        part = await _gemini(agent, GEMINI_SPEAKS, {"contents": [{"parts": [{"text": text}]}], "generationConfig": {
            "responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}})
        data = part.get("inlineData") or part.get("inline_data") or {}
        if not data.get("data"):
            raise ProviderError(f"The voice of {agent['name']}'s service returned nothing.")
        return _wav(base64.b64decode(data["data"]), 24_000)
    _, model, voices = SERVICES[urlsplit(agent["endpoint"]).hostname or ""]
    return await _send(agent, f"{_endpoint(agent)}/audio/speech", _headers(agent),
                       json={"model": model, "input": text, "voice": voices[sound_of % len(voices)], "response_format": "wav"})
