"""Local API for stream decks, bots and scripts.

All routes live under ``/api/v1`` and need ``Authorization: Bearer <token>`` (or ``?token=`` for WebSocket
clients that cannot set headers). The server only listens on 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import threading
from typing import Any

from aiohttp import WSMsgType, web

from .. import __version__
from ..core import Core
from ..vision.gestures import GESTURES

log = logging.getLogger(__name__)
PREFIX = "/api/v1"
CORE = web.AppKey("core", Core)


def _core(request: web.Request) -> Core:
    return request.app[CORE]


@web.middleware
async def auth(request: web.Request, handler):
    if request.path == f"{PREFIX}/health":
        return await handler(request)
    token = request.app[CORE].settings.api.token
    given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip() or request.query.get(
        "token"
    )
    if not given or not hmac.compare_digest(given, token):
        return web.json_response({"error": "unauthorized"}, status=401)
    return await handler(request)


async def _body(request: web.Request) -> dict[str, Any]:
    try:
        data = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(
            text='{"error": "body must be JSON"}', content_type="application/json"
        ) from None
    if not isinstance(data, dict):
        raise web.HTTPBadRequest(text='{"error": "body must be an object"}', content_type="application/json")
    return data


def _missing(what: str, value: Any) -> web.Response:
    return web.json_response({"error": f"unknown {what}", what: value}, status=404)


# ---------------------------------------------------------------------------------------------- handlers


async def health(_request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "version": __version__})


async def status(request: web.Request) -> web.Response:
    return web.json_response(_core(request).status())


async def effects(request: web.Request) -> web.Response:
    core = _core(request)
    lang = core.settings.language
    return web.json_response(
        [
            {"id": spec.id, "title": spec.title(lang), "icon": spec.icon, "params": spec.defaults()}
            for spec in core.packs.effects
        ]
    )


async def sounds(request: web.Request) -> web.Response:
    core = _core(request)
    lang = core.settings.language
    return web.json_response(
        [{"id": s.id, "title": s.title(lang), "icon": s.icon} for s in core.packs.sounds.values()]
    )


async def gestures(request: web.Request) -> web.Response:
    core = _core(request)
    lang = core.settings.language
    bindings = core.bindings()
    return web.json_response(
        [
            {
                "id": g.id,
                "title": g.title(lang),
                "binding": b.to_json() if (b := bindings.get(g.id)) else None,
            }
            for g in GESTURES
        ]
    )


async def profiles(request: web.Request) -> web.Response:
    core = _core(request)
    lang = core.settings.language
    return web.json_response(
        {
            "active": core.settings.active_profile,
            "profiles": [
                {"id": pid, "title": p.title(lang), "icon": p.icon}
                for pid, p in core.settings.profiles.items()
            ],
        }
    )


async def trigger(request: web.Request) -> web.Response:
    data = await _body(request)
    effect, params = data.get("effect"), data.get("params")
    if not isinstance(effect, str) or (params is not None and not isinstance(params, dict)):
        return web.json_response({"error": "expected {effect: str, params?: object}"}, status=400)
    try:
        _core(request).trigger(effect, params)
    except KeyError:
        return _missing("effect", effect)
    return web.json_response({"ok": True})


async def sound(request: web.Request) -> web.Response:
    data = await _body(request)
    sound_id = data.get("sound")
    try:
        _core(request).play(str(sound_id))
    except KeyError:
        return _missing("sound", sound_id)
    return web.json_response({"ok": True})


async def fire(request: web.Request) -> web.Response:
    data = await _body(request)
    gesture = data.get("gesture")
    if gesture not in {g.id for g in GESTURES}:
        return _missing("gesture", gesture)
    _core(request).fire(gesture)
    return web.json_response({"ok": True})


async def set_profile(request: web.Request) -> web.Response:
    data = await _body(request)
    profile = data.get("profile")
    try:
        _core(request).switch_profile(str(profile))
    except KeyError:
        return _missing("profile", profile)
    return web.json_response({"ok": True})


TOGGLES = {"reactions": bool, "sounds": bool, "center_stage": bool, "effects_behind": bool, "background": str}


async def toggles(request: web.Request) -> web.Response:
    data = await _body(request)
    changes = {k: v for k, v in data.items() if k in TOGGLES}
    bad = [k for k, v in changes.items() if not isinstance(v, TOGGLES[k])]
    if bad or not changes or set(data) - set(TOGGLES):
        return web.json_response({"error": "unknown or invalid fields", "allowed": list(TOGGLES)}, status=400)
    if changes.get("background", "camera") not in ("camera", "blur", "image"):
        return web.json_response({"error": "background must be camera, blur or image"}, status=400)
    _core(request).update_profile(**changes)
    return web.json_response({"ok": True})


async def events(request: web.Request) -> web.WebSocketResponse:
    """Pushes {"event": ..., "data": {...}}: gesture, effect, sound, profile, profile_changed."""
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)

    def listener(event: str, data: dict[str, Any]) -> None:
        def put() -> None:
            if not queue.full():
                queue.put_nowait({"event": event, "data": data})

        loop.call_soon_threadsafe(put)

    unsubscribe = _core(request).subscribe(listener)

    async def pump() -> None:
        while True:
            await ws.send_json(await queue.get())

    sender = asyncio.create_task(pump())
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        sender.cancel()
        unsubscribe()
    return ws


def create_app(core: Core) -> web.Application:
    app = web.Application(middlewares=[auth], client_max_size=64 * 1024)
    app[CORE] = core
    app.add_routes(
        [
            web.get(f"{PREFIX}/health", health),
            web.get(f"{PREFIX}/status", status),
            web.get(f"{PREFIX}/effects", effects),
            web.get(f"{PREFIX}/sounds", sounds),
            web.get(f"{PREFIX}/gestures", gestures),
            web.get(f"{PREFIX}/profiles", profiles),
            web.post(f"{PREFIX}/trigger", trigger),
            web.post(f"{PREFIX}/sound", sound),
            web.post(f"{PREFIX}/fire", fire),
            web.post(f"{PREFIX}/profile", set_profile),
            web.post(f"{PREFIX}/toggles", toggles),
            web.get(f"{PREFIX}/events", events),
        ]
    )
    return app


class ApiServer:
    """Runs the API on its own asyncio loop in a background thread."""

    def __init__(self, core: Core, host: str = "127.0.0.1") -> None:
        self.core = core
        self.host = host
        self.port = core.settings.api.port
        self.error: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._runner: web.AppRunner | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="api", daemon=True)
        self._thread.start()
        self._ready.wait(5)

    def _run(self) -> None:
        loop = self._loop = asyncio.new_event_loop()
        try:
            self._runner = web.AppRunner(create_app(self.core), access_log=None)
            loop.run_until_complete(self._runner.setup())
            loop.run_until_complete(web.TCPSite(self._runner, self.host, self.port).start())
            log.info("API on http://%s:%d%s", self.host, self.port, PREFIX)
        except OSError as e:
            self.error = f"port {self.port}: {e.strerror}"
            log.warning("API not started: %s", self.error)
            self._ready.set()
            return
        self._ready.set()
        loop.run_forever()
        loop.run_until_complete(self._runner.cleanup())
        loop.close()

    def stop(self) -> None:
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=3)
