"""Local web server: serves the UI and the API, to this PC only, with a secret token."""

from __future__ import annotations

import asyncio
import base64
import hmac
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

from aiohttp import WSCloseCode, WSMsgType, web

from . import __version__, companion, cursors, providers, secrets_store, service_voice
from .desktop import DesktopError
from .engine import Engine, EngineError, new_id
from .news import KINDS, News
from .providers import ProviderError
from .voice import PARTS, VoiceError
from .safety import RANKS, RISK_POLICY_KEYS
from .schedule import Schedule
from .store import DEFAULT_PERMISSIONS, PROVIDERS
from .tray import NullTray
from .updates import UpdateError, Updates

ENGINE = web.AppKey("engine", Engine)
TOKEN = web.AppKey("token", str)
BRIDGE_TOKEN = web.AppKey("bridge_token", str)
PORTS = web.AppKey("ports", set)
SOCKETS = web.AppKey("sockets", set)
UPDATES = web.AppKey("updates", Updates)
NEWS = web.AppKey("news", News)
SCHEDULE = web.AppKey("schedule", Schedule)
WINDOW: web.AppKey[Callable[[], None]] = web.AppKey("window")  # opens the window
QUIT: web.AppKey[Callable[[], None]] = web.AppKey("quit")
SEND_LIMIT = 5.0  # seconds for the window to take an update

routes = web.RouteTableDef()


@web.middleware
async def guard(request: web.Request, handler):
    """Only this PC, only our own page, only with the token."""
    hosts = {f"{name}:{port}" for name in ("127.0.0.1", "localhost") for port in request.app[PORTS]}
    if request.host not in hosts:  # stops DNS rebinding
        raise web.HTTPForbidden(text="Forbidden host.")
    origin = request.headers.get("Origin")
    if origin and origin.removeprefix("http://") not in hosts:
        raise web.HTTPForbidden(text="Forbidden origin.")
    if request.path.startswith("/api/"):
        given = request.headers.get("Authorization", "").removeprefix("Bearer ") or request.query.get("token", "")
        # Other AI apps get a token of their own, which opens only the few bridge addresses.
        needed = request.app[BRIDGE_TOKEN if request.path.startswith("/api/bridge/") else TOKEN]
        if not needed or not hmac.compare_digest(given.encode(), needed.encode()):
            return web.json_response({"error": "Open PaneChorus from its own window."}, status=401)
    try:
        response = await handler(request)
    except (EngineError, DesktopError, ProviderError, VoiceError, UpdateError) as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except json.JSONDecodeError:
        return web.json_response({"error": "Invalid request."}, status=400)
    if not isinstance(response, web.WebSocketResponse):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-store")
    return response


async def body(request: web.Request) -> dict[str, Any]:
    data = await request.json()
    if not isinstance(data, dict):
        raise EngineError("Invalid request.")
    return data


def about(app: web.Application) -> dict[str, Any]:
    """The version, a newer one if there is any, the command another AI app runs to reach PaneChorus, and the tasks for later."""
    start = [] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve().parents[1] / "app.py")]
    return {"version": __version__, "update": app[UPDATES].state(), "mcpCommand": [sys.executable, *start, "--mcp"], "schedule": app[SCHEDULE].state()}


def ok() -> web.Response:
    return web.json_response({"ok": True})


@routes.get("/api/state")
async def get_state(request):
    return web.json_response({**request.app[ENGINE].state(), **about(request.app)})


async def hang_up(socket: web.WebSocketResponse) -> None:
    try:
        await asyncio.wait_for(socket.close(code=WSCloseCode.TRY_AGAIN_LATER), 3)
    except Exception:
        pass
    if socket["transport"]:
        socket["transport"].abort()  # does nothing if it is closed already


@routes.get("/api/events")
async def events(request):
    socket = web.WebSocketResponse(heartbeat=20)
    await socket.prepare(request)
    socket["transport"] = request.transport
    news = request.app[NEWS]
    request.app[SOCKETS].add(socket)
    try:
        await socket.send_json({**request.app[ENGINE].state(), **about(request.app)})
        async for message in socket:
            if message.type == WSMsgType.ERROR:
                break
            if message.type == WSMsgType.TEXT:  # the window says whether the user looks at it
                (news.seen if message.data == "looking" else news.looking.discard)(socket)
    finally:
        request.app[SOCKETS].discard(socket)
        news.looking.discard(socket)
        if not request.app[SOCKETS]:
            news.window_left()
    return socket


@routes.get("/api/screen.jpg")
async def screen(request):
    engine = request.app[ENGINE]
    return web.Response(body=await engine.in_background(engine.desktop.screenshot), content_type="image/jpeg")


@routes.post("/api/tasks")
async def start(request):
    data = await body(request)
    engine, text = request.app[ENGINE], str(data.get("task", ""))
    if data.get("agentId") == "all":
        return web.json_response({"started": len(engine.start_all(text, data.get("mode")))})
    return web.json_response(engine.start_task(str(data.get("agentId", "")), text, data.get("mode")).public())


@routes.post("/api/tasks/clear")
async def clear_tasks(request):
    request.app[ENGINE].clear_finished()
    return ok()


@routes.post("/api/tasks/{id}/{verb:stop|resume}")
async def control(request):
    engine = request.app[ENGINE]
    (engine.stop_task if request.match_info["verb"] == "stop" else engine.resume_task)(request.match_info["id"])
    return ok()


@routes.post("/api/tasks/{id}/undo")
async def undo(request):
    return web.json_response({"result": await request.app[ENGINE].undo_task(request.match_info["id"])})


@routes.get("/api/tasks/{id}/picture.png")
async def picture(request):
    task = request.app[ENGINE].tasks.get(request.match_info["id"])
    if not task or not task.picture or not task.picture.is_file():
        raise EngineError("That picture is not there any more.")
    return web.FileResponse(task.picture)


@routes.post("/api/stop-all")
async def stop_all(request):
    request.app[ENGINE].stop_all()
    return ok()


@routes.post("/api/approvals/{id}")
async def decide(request):
    data = await body(request)
    request.app[ENGINE].decide(request.match_info["id"], data.get("approve") is True, data.get("remember") is True)
    return ok()


@routes.post("/api/team")
async def team(request):
    data = await body(request)
    tasks = await request.app[ENGINE].launch_team(str(data.get("goal", "")))
    return web.json_response({"started": len(tasks)})


@routes.post("/api/suggestions")
async def suggest(request):
    await request.app[ENGINE].suggest()
    return ok()


@routes.post("/api/suggestions/{id}")
async def answer_suggestion(request):
    data = await body(request)
    request.app[ENGINE].answer_suggestion(request.match_info["id"], data.get("accept") is True)
    return ok()


@routes.post("/api/chat")
async def chat(request):
    data = await body(request)
    await request.app[ENGINE].chat(str(data.get("text", "")), str(data.get("replyTo", ""))[:80], str(data.get("chatId") or "all"))
    return ok()


@routes.delete("/api/chat")
async def clear_chat(request):
    request.app[ENGINE].clear_chat(request.query.get("id", "all"))
    return ok()


@routes.put("/api/chats")
async def save_chat(request):
    data = await body(request)
    members = data.get("members")
    if not isinstance(members, list):
        raise EngineError("Choose who is in the chat.")
    return web.json_response(request.app[ENGINE].save_chat(str(data.get("id") or ""), str(data.get("name") or ""), [str(m) for m in members]))


@routes.delete("/api/chats/{id}")
async def delete_chat(request):
    request.app[ENGINE].clear_chat(request.match_info["id"], remove=True)
    return ok()


@routes.post("/api/agents/{id}/pause")
async def pause_agent(request):
    data = await body(request)
    request.app[ENGINE].pause_agent(request.match_info["id"], data.get("paused") is True)
    return ok()


@routes.post("/api/agents/{id}/pointer")
async def show_pointer(request):
    data = await body(request)
    request.app[ENGINE].show_pointer(request.match_info["id"], data.get("shown") is True)
    return ok()


@routes.post("/api/chat/{id}/launch")
async def launch(request):
    request.app[ENGINE].launch_proposal(request.match_info["id"])
    return ok()


@routes.delete("/api/history")
async def clear_history(request):
    engine = request.app[ENGINE]
    engine.store.data["sessions"] = []
    engine.store.save()
    engine.on_change()
    return ok()


@routes.post("/api/schedule")
async def add_scheduled(request):
    return web.json_response({"id": request.app[SCHEDULE].save(await body(request))["id"]})


@routes.put("/api/schedule/{id}")
async def change_scheduled(request):
    request.app[SCHEDULE].save(await body(request), request.match_info["id"])
    return ok()


@routes.delete("/api/schedule/{id}")
async def delete_scheduled(request):
    request.app[SCHEDULE].delete(request.match_info["id"])
    return ok()


@routes.post("/api/schedule/{id}/{verb:on|off|run}")
async def control_scheduled(request):
    schedule, item, verb = request.app[SCHEDULE], request.match_info["id"], request.match_info["verb"]
    if verb == "run":
        schedule.run_now(item)
    else:
        schedule.switch(item, verb == "on")
    return ok()


@routes.post("/api/bridge/window")
async def bridge_window(request):
    """PaneChorus was started a second time. That one shows this window and ends."""
    request.app[WINDOW]()
    return web.json_response({"version": __version__})


@routes.post("/api/update/{verb:look|install}")
async def update_app(request):
    updates = request.app[UPDATES]
    if not updates.packaged:
        raise EngineError("This PaneChorus runs from its source. Get the new version with git.")
    await (updates.look() if request.match_info["verb"] == "look" else updates.install())
    return ok()


@routes.post("/api/quit")
async def leave(request):
    request.app[QUIT]()
    return ok()


def _bridge(request: web.Request) -> Engine:
    engine = request.app[ENGINE]
    if not engine.store.data["settings"]["allowOtherApps"]:
        raise EngineError("Other AI apps are switched off. The user can allow them in PaneChorus, under System.")
    return engine


@routes.get("/api/bridge/agents")
async def bridge_agents(request):
    engine = _bridge(request)
    busy = {t.agent["id"] for t in engine.running()}
    return web.json_response([
        {"id": a["id"], "name": a["name"], "model": a["model"], "goodAt": a["notes"],
         "ready": a["lastStatus"] == "ready" and not a.get("paused"), "busy": a["id"] in busy}
        for a in engine.store.agents
    ])


@routes.post("/api/bridge/tasks")
async def bridge_start(request):
    engine = _bridge(request)
    data = await body(request)
    if data.get("mode") not in ("co_work", "guide"):
        raise EngineError("Choose co_work or guide. Only the user can start Control mode.")
    task = engine.start_task(str(data.get("agentId") or "auto"), str(data.get("task") or ""), data["mode"], "other_app")
    return web.json_response({"id": task.id, "agent": task.agent["name"], "status": task.status})


@routes.get("/api/bridge/tasks/{id}")
async def bridge_check(request):
    task = _bridge(request).tasks.get(request.match_info["id"])
    if not task:
        raise EngineError("That task is no longer listed.")
    for _ in range(100):
        if task.status not in ("thinking", "acting", "waiting"):
            break
        await asyncio.sleep(0.2)
    waiting = {"awaiting_approval": "The user has to answer in PaneChorus first.", "paused": "The user paused this agent. They can resume it in PaneChorus."}
    return web.json_response({
        "status": task.status, "note": waiting.get(task.status, ""), "summary": task.summary,
        "steps": [{"step": s["title"], "status": s["status"], "result": s["result"][:1000]} for s in task.steps],
    })


@routes.post("/api/bridge/tasks/{id}/stop")
async def bridge_stop(request):
    _bridge(request).stop_task(request.match_info["id"])
    return ok()


CHOICES = {
    "askStyle": companion.STYLES,
    "notify": KINDS,
    "overrideSensitivity": {"low", "medium", "high"},
    "defaultMode": {"co_work", "guide", "control"},
    "snapshotMode": {"ui_tree", "active_window", "full_frame"},
    "contextWindow": {"compact", "balanced"},
}
LIMITS = {"maxAgentsAtOnce": (1, 8), "maxGroupAutoTurns": (1, 4), "maxStepsPerTask": (1, 60), "maxTokensPerTask": (5_000, 5_000_000)}


@routes.put("/api/settings")
async def settings(request):
    engine = request.app[ENGINE]
    data = await body(request)
    changes = []
    for group in ("policy", "settings", "routing"):
        for key, value in (data.get(group) or {}).items():
            current = engine.store.data[group].get(key)
            if current is None:
                raise EngineError(f"Unknown setting: {key}")
            if key == "rankPowers":
                valid = isinstance(value, dict) and value.keys() == current.keys() and all(
                    isinstance(kinds, list) and all(kind in RISK_POLICY_KEYS for kind in kinds) for kinds in value.values())
            elif key in CHOICES:
                valid = value in CHOICES[key]
            elif key in LIMITS:
                valid = type(value) is int and LIMITS[key][0] <= value <= LIMITS[key][1]
            elif key in ("voiceHears", "voiceSpeaks"):
                agent = engine.store.agent(value) if isinstance(value, str) else None
                what = "hears" if key == "voiceHears" else "speaks"
                valid = value in (("app", "browser") if what == "hears" else ("computer",)) or bool(agent and service_voice.offers(agent)[what])
            elif group == "routing":
                valid = value == "" or engine.store.agent(value) is not None
            else:
                valid = type(value) is type(current)
            if not valid:
                raise EngineError(f"That value is not allowed for {key}.")
            changes.append((group, key, value))
    for group, key, value in changes:
        engine.store.data[group][key] = value
    engine.store.save()
    engine.settings_changed()
    engine.on_change()
    return ok()


def clean_agent(data: dict[str, Any]) -> dict[str, Any]:
    text = {k: str(data.get(k) or "").strip() for k in
            ("name", "shortTag", "accountLabel", "cursorColor", "provider", "model", "endpoint", "envVarName", "notes")}
    if not text["name"] or len(text["name"]) > 48:
        raise EngineError("Give the agent a name of up to 48 characters.")
    if text["provider"] not in PROVIDERS:
        raise EngineError("Choose one of the listed providers.")
    if not text["model"] or text["model"].startswith("-") or len(text["model"]) > 120 or re.search(r'[\s"^&|<>%]', text["model"]):
        raise EngineError("Enter a valid model name.")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", text["cursorColor"]):
        raise EngineError("Choose a cursor color.")
    if text["provider"] == "openai_compatible" and not re.match(r"https?://[^\s/]+", text["endpoint"]):
        raise EngineError("Enter an http(s) endpoint.")
    if text["envVarName"] and not re.fullmatch(r"[A-Z][A-Z0-9_]*", text["envVarName"]):
        raise EngineError("Environment variable names use capitals, digits and underscores.")
    text["shortTag"] = (text["shortTag"] or text["name"].split()[0])[:14]
    if not re.search(r"[A-Za-z0-9]", text["shortTag"]):
        raise EngineError("The cursor name tag needs at least one letter or digit.")
    given = data.get("permissions") or {}
    permissions = {k: bool(given.get(k, default)) for k, default in DEFAULT_PERMISSIONS.items()}
    return {**text, "notes": text["notes"][:500], "supportsVision": bool(data.get("supportsVision")), "permissions": permissions,
            "rank": data["rank"] if data.get("rank") in RANKS else "helper",
            "pet": data["pet"] if data.get("pet") in companion.PETS else "cat",
            "desktop": data["desktop"] if data.get("desktop") in ("mine", "own", "team") else "mine",
            "cursor": data["cursor"] if data.get("cursor") in cursors.STYLES else "pet"}


@routes.put("/api/agents")
async def save_agent(request):
    engine = request.app[ENGINE]
    data = await body(request)
    clean = clean_agent(data)
    agent = engine.store.agent(str(data.get("id", "")))
    letters = lambda text: re.sub(r"[^a-z0-9]+", "", text.lower())
    tag = letters(clean["shortTag"])
    # A suggestion that the user never connected does not show, so it may not keep a name from anybody. The setup makes a new one if needed.
    same = [a for a in engine.store.agents if a is not agent and not a.get("added", True) and (letters(a["shortTag"]) == tag or a["name"].lower() == clean["name"].lower())]
    for other in engine.store.agents:
        if other is not agent and other not in same and letters(other["shortTag"]) == tag:
            raise EngineError(f"Another agent already uses the name tag '{clean['shortTag']}'.")
    names = {n.lower() for other in engine.store.agents if other is not agent and other not in same for n in (other["name"], *other.get("nicknames", []))}
    if clean["name"].lower() in names and agent:
        raise EngineError(f"Another agent is already called '{clean['name']}'.")
    wish = clean["name"][:44]
    clean["name"] = next(n for n in (clean["name"], *(f"{wish} {i}" for i in range(2, 1000))) if n.lower() not in names)
    if agent and any(t.agent["id"] == agent["id"] for t in engine.running()):
        raise EngineError("Stop this agent before changing it.")
    connection = ("provider", "model", "endpoint", "envVarName")
    if agent is None:
        agent = {"id": new_id("agent"), "isDefault": False}
        engine.store.agents.append(agent)
        changed = True
    else:
        changed = any(agent.get(k) != clean[k] for k in connection)
        if (agent["provider"], agent["endpoint"]) != (clean["provider"], clean["endpoint"]):
            secrets_store.set_key(agent["id"], "")  # never send a saved key to a different service
    if agent.get("name") != clean["name"]:
        agent["namedBy"] = "you"
    agent.update(clean)
    engine.store.add_agent(agent)
    for other in same:
        engine.store.agents.remove(other)
    if changed:
        agent.pop("lastModel", None)
        agent.pop("paidBy", None)
        agent.update(lastStatus="unknown", lastMessage="Not tested yet.", lastCheckedAt=None)
    engine.store.save()
    engine.on_change()
    return web.json_response({"id": agent["id"]})


@routes.delete("/api/agents/{id}")
async def delete_agent(request):
    engine = request.app[ENGINE]
    agent = engine.store.agent(request.match_info["id"])
    if not agent:
        raise EngineError("That agent no longer exists.")
    if len(engine.store.agents) == 1:
        raise EngineError("Keep at least one agent.")
    if any(t.agent["id"] == agent["id"] for t in engine.running()):
        raise EngineError("Stop this agent before deleting it.")
    engine.store.agents.remove(agent)
    if agent.get("isDefault"):
        next((a for a in engine.store.agents if a.get("added", True)), engine.store.agents[0])["isDefault"] = True
    for chat in list(engine.store.data["chats"]):
        if agent["id"] in chat["members"]:
            chat["members"].remove(agent["id"])
            if not chat["members"]:  # an empty list would mean everyone
                engine.store.data["chats"].remove(chat)
    request.app[SCHEDULE].agent_gone(agent["id"])
    for key, instead in (("voiceHears", "app"), ("voiceSpeaks", "computer")):
        if engine.store.data["settings"][key] == request.match_info["id"]:
            engine.store.data["settings"][key] = instead
    for key, value in engine.store.data["routing"].items():
        if value == agent["id"]:
            engine.store.data["routing"][key] = ""
    try:
        secrets_store.set_key(agent["id"], "")
    except Exception:
        pass  # no credential store, so there was no saved key either
    engine.store.save()
    engine.on_change()
    return ok()


@routes.post("/api/agents/{id}/default")
async def default_agent(request):
    engine = request.app[ENGINE]
    if not engine.store.agent(request.match_info["id"]):
        raise EngineError("That agent no longer exists.")
    for agent in engine.store.agents:
        agent["isDefault"] = agent["id"] == request.match_info["id"]
    engine.store.save()
    engine.on_change()
    return ok()


@routes.post("/api/agents/{id}/test")
async def test_agent(request):
    await request.app[ENGINE].check_agent(request.match_info["id"])
    return web.json_response({"status": request.app[ENGINE].store.agent(request.match_info["id"])["lastStatus"]})


@routes.get("/api/agents/{id}/models")
async def agent_models(request):
    agent = request.app[ENGINE].store.agent(request.match_info["id"])
    if not agent:
        raise EngineError("That agent no longer exists.")
    return web.json_response(await providers.models(agent))


@routes.post("/api/agents/{id}/signin")
async def sign_in(request):
    agent = request.app[ENGINE].store.agent(request.match_info["id"])
    if not agent:
        raise EngineError("That agent no longer exists.")
    await providers.sign_in(agent)
    return ok()


@routes.post("/api/agents/{id}/introduce")
async def introduce_agent(request):
    await request.app[ENGINE].introduce(request.match_info["id"])
    return ok()


@routes.post("/api/agents/introduce")
async def introduce_agents(request):
    return web.json_response({"named": await request.app[ENGINE].introduce_all()})


@routes.post("/api/agents/{id}/download")
async def download_model(request):
    engine, model = request.app[ENGINE], str((await body(request)).get("model") or "")
    agent = engine.store.agent(request.match_info["id"])
    if not agent or not re.fullmatch(r"[\w.-]+(/[\w.-]+)*(:[\w.-]+)?", model):
        raise EngineError("Which model, and for which agent?")
    engine.get_local_model(agent, model)
    return ok()


def with_voice(request) -> Engine:
    engine = request.app[ENGINE]
    if not engine.store.data["settings"]["voice"]:
        raise EngineError("Voice is switched off under Settings.")
    return engine


@routes.post("/api/voice/install")
async def install_voice(request):
    engine, part = with_voice(request), str((await body(request)).get("part") or "")
    if part not in PARTS:
        raise EngineError("Unknown part.")
    engine._spawn(engine.voice.install(part))
    return ok()


@routes.post("/api/voice/remove")
async def remove_voice(request):
    engine, part = request.app[ENGINE], str((await body(request)).get("part") or "")
    await engine.voice.remove(part)  # also while voice is off
    if part in ("", "owner"):
        engine.store.data["settings"]["voiceOnlyMe"] = False
        engine.store.save()
        engine.on_change()
    return ok()


@routes.post("/api/voice/ready")
async def ready_voice(request):
    await with_voice(request).voice.warm_up()
    return ok()


@routes.post("/api/voice/hear")
async def hear(request):
    engine, sound = with_voice(request), await request.read()
    settings = engine.store.data["settings"]
    only_me = settings["voiceOnlyMe"]
    if settings["voiceHears"] == "app":
        return web.json_response(await engine.voice.hear(sound, only_me))
    agent = engine.store.agent(settings["voiceHears"])
    if not agent:
        raise EngineError("Choose who listens, under Settings.")
    if only_me and not await engine.voice.is_owner(sound):  # nobody else's words leave this computer
        return web.json_response({"text": "", "owner": False})
    return web.json_response({"text": await service_voice.hear(agent, sound), "owner": True if only_me else None})


@routes.post("/api/voice/owner")
async def learn_owner(request):
    sounds = (await body(request)).get("sounds")
    if not isinstance(sounds, list) or not 1 <= len(sounds) <= 5:
        raise EngineError("Invalid request.")
    try:
        recordings = [base64.b64decode(sound, validate=True) for sound in sounds]
    except (TypeError, ValueError) as exc:
        raise EngineError("Invalid request.") from exc
    await with_voice(request).voice.learn_owner(recordings)
    return ok()


@routes.post("/api/voice/say")
async def say(request):
    engine, data = with_voice(request), await body(request)
    agent = engine.store.agent(engine.store.data["settings"]["voiceSpeaks"])
    if not agent:
        raise EngineError("Choose who speaks, under Settings.")
    sound_of = sum(str(data.get("agentId") or "").encode())
    return web.Response(body=await service_voice.speak(agent, str(data.get("text") or ""), sound_of), content_type="audio/wav")


@routes.post("/api/rooms/visit")
async def visit_room(request):
    await request.app[ENGINE].visit_room(str((await body(request)).get("key") or ""))
    return ok()


@routes.put("/api/agents/{id}/key")
async def save_key(request):
    engine = request.app[ENGINE]
    if not engine.store.agent(request.match_info["id"]):
        raise EngineError("That agent no longer exists.")
    data = await body(request)
    try:
        secrets_store.set_key(request.match_info["id"], str(data.get("key", "")).strip())
    except Exception as exc:
        raise EngineError("This computer has no place to save keys (Windows Credential Manager, the keychain of a Mac or a Linux keyring). Use an environment variable instead.") from exc
    engine.store.add_agent(engine.store.agent(request.match_info["id"]))
    await engine.check_agent(request.match_info["id"])
    return web.json_response({"status": engine.store.agent(request.match_info["id"])["lastStatus"]})


def create_app(engine: Engine, token: str, ports: set[int], ui: Path | None, bridge_token: str = "") -> web.Application:
    app = web.Application(middlewares=[guard], client_max_size=4 * 1024 * 1024)
    app[ENGINE], app[TOKEN], app[PORTS], app[SOCKETS] = engine, token, ports, set()
    app[BRIDGE_TOKEN] = bridge_token
    app[WINDOW] = app[QUIT] = lambda: None
    app[UPDATES] = Updates(engine.store.directory, lambda: engine.store.data["settings"]["lookForUpdates"], lambda: bool(engine.running()), lambda: engine.on_change())
    app.add_routes(routes)
    if ui and (ui / "index.html").exists():
        async def index(_request):
            return web.FileResponse(ui / "index.html")

        app.router.add_get("/", index)
        app.router.add_static("/assets", ui / "assets")

    news = app[NEWS] = News(engine, NullTray(), lambda: len(app[SOCKETS]))
    schedule = app[SCHEDULE] = Schedule(engine)
    schedule.missed = news.missed
    changed = asyncio.Event()
    engine.on_change = changed.set

    async def update(socket, payload):
        try:
            await asyncio.wait_for(socket.send_str(payload), SEND_LIMIT)
        except Exception:
            # Such as after the PC stood still. The window has to notice, or it shows old news for good. It connects again by itself.
            app[SOCKETS].discard(socket)
            task = asyncio.create_task(hang_up(socket))
            leaving.add(task)
            task.add_done_callback(leaving.discard)

    leaving: set[asyncio.Task] = set()

    async def broadcast():
        while True:
            await changed.wait()
            changed.clear()
            news.look()
            payload = json.dumps({**engine.state(), **about(app)})
            await asyncio.gather(*(update(socket, payload) for socket in list(app[SOCKETS])))
            await asyncio.sleep(0.08)  # merge bursts of small changes

    async def get_going():
        await engine.check_all()  # who is ready, before anybody gets a task that was due
        await schedule.watch()

    async def lifecycle(_app):
        jobs = [asyncio.create_task(work) for work in (broadcast(), get_going(), engine.find_desktop(), app[UPDATES].watch())]
        yield
        news.close()
        for socket in list(app[SOCKETS]):
            await socket.close()
        jobs += leaving
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await engine.close()
        news.tray.close()

    app.cleanup_ctx.append(lifecycle)
    return app
