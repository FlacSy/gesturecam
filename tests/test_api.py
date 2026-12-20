from __future__ import annotations

import pytest
from aiohttp.test_utils import TestClient, TestServer

from gesturecam import config
from gesturecam.api.server import create_app


class FakePipeline:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.running = False
        self.error = None
        from gesturecam.pipeline import Stats

        self.stats = Stats()

    def trigger(self, *a):
        self.calls.append(("trigger", *a))

    def sound(self, *a):
        self.calls.append(("sound", *a))

    def fire(self, *a):
        self.calls.append(("fire", *a))

    def settings_changed(self):
        self.calls.append(("settings",))


@pytest.fixture
def core(packs, tmp_path, monkeypatch):
    from gesturecam.core import Core

    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    c = Core(config.Settings(), settings_path=tmp_path / "settings.json")
    c.pipeline = FakePipeline()  # type: ignore[assignment]
    return c


@pytest.fixture
async def client(core):
    async with TestClient(TestServer(create_app(core))) as c:
        yield c


def auth(core):
    return {"Authorization": f"Bearer {core.settings.api.token}"}


async def test_requires_token(client, core):
    assert (await client.get("/api/v1/health")).status == 200
    assert (await client.get("/api/v1/status")).status == 401
    assert (await client.get("/api/v1/status", headers={"Authorization": "Bearer nope"})).status == 401
    assert (await client.get("/api/v1/status", headers=auth(core))).status == 200


async def test_lists(client, core):
    effects = await (await client.get("/api/v1/effects", headers=auth(core))).json()
    assert {"core.hearts", "core.emoji", "fun.edit"} <= {e["id"] for e in effects}
    gestures = await (await client.get("/api/v1/gestures", headers=auth(core))).json()
    z = next(g for g in gestures if g["id"] == "z_hands")
    assert z["binding"]["effect"] == "fun.edit"


async def test_trigger_and_errors(client, core):
    r = await client.post(
        "/api/v1/trigger", json={"effect": "core.emoji", "params": {"emoji": "🔥"}}, headers=auth(core)
    )
    assert r.status == 200
    assert core.pipeline.calls[-1] == ("trigger", "core.emoji", {"emoji": "🔥"})
    assert (await client.post("/api/v1/trigger", json={"effect": "nope"}, headers=auth(core))).status == 404
    assert (await client.post("/api/v1/trigger", data="{", headers=auth(core))).status == 400


async def test_profile_and_toggles(client, core):
    assert (await client.post("/api/v1/profile", json={"profile": "work"}, headers=auth(core))).status == 200
    assert core.settings.active_profile == "work"
    r = await client.post("/api/v1/toggles", json={"center_stage": False}, headers=auth(core))
    assert r.status == 200 and core.settings.profile.center_stage is False
    assert (await client.post("/api/v1/toggles", json={"name": "x"}, headers=auth(core))).status == 400
    assert (
        await client.post("/api/v1/toggles", json={"background": "lava"}, headers=auth(core))
    ).status == 400


async def test_events_websocket(client, core):
    ws = await client.ws_connect(f"/api/v1/events?token={core.settings.api.token}")
    await client.post("/api/v1/sound", json={"sound": "sounds.ding"}, headers=auth(core))
    msg = await ws.receive_json(timeout=2)
    assert msg == {"event": "sound", "data": {"sound": "sounds.ding"}}
    await ws.close()
