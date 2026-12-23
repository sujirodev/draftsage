# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""API local: auth, Host, CORS, WS (CA-01 em processo, CA-04, CA-05, CA-17, CA-18)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from draftsage import API_VERSION
from draftsage.config.settings import read_user_config
from draftsage.core.events import Toast
from draftsage.core.instance import read_bridge
from tests.conftest import MemoryKeyring
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import TOKEN, Running, running_daemon, seed, until

pytestmark = pytest.mark.asyncio

ORIGIN = "https://127.0.0.1:34674"


def hello(token: str = TOKEN, api_version: str = API_VERSION) -> str:
    return json.dumps(
        {
            "type": "hello",
            "token": token,
            "client": "panel",
            "client_version": "0.1.0",
            "api_version": api_version,
        }
    )


async def test_health_sem_auth_state_waiting_client_e_bridge(tmp_path: Path) -> None:
    """CA-01 (em processo): client fechado -> waiting_client; bridge.json no formato C-07."""
    t0 = time.monotonic()
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        r = await d.api.get("/v1/health", headers={"Authorization": ""})
        assert time.monotonic() - t0 < 3
        assert r.status_code == 200
        body = r.json()
        assert body["name"] == "draftsage"
        assert body["pid"] == os.getpid()
        assert body["api_version"] == API_VERSION
        assert body["lcu"] == "waiting_client"
        state = (await d.api.get("/v1/state")).json()
        assert state["connection"]["state"] == "waiting_client"
        bridge = read_bridge(d.core.ctx.paths.bridge)
        assert bridge is not None
        assert bridge["port"] == d.core.port
        assert bridge["token"] == TOKEN
        assert bridge["pid"] == os.getpid()
        assert set(bridge) == {
            "schema",
            "name",
            "host",
            "port",
            "token",
            "pid",
            "version",
            "api_version",
            "started_at",
        }
    assert read_bridge(d.core.ctx.paths.bridge) is None


async def test_auth_host_e_cors(tmp_path: Path) -> None:
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        assert (
            await d.api.get("/v1/state", headers={"Authorization": "Bearer x"})
        ).status_code == 401
        r = await d.api.get("/v1/features", headers={"Authorization": ""})
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "unauthorized"
        # CA-18
        assert (await d.api.get("/v1/health", headers={"Host": "evil.example"})).status_code == 400
        pre = await d.api.options(
            "/v1/state",
            headers={
                "Origin": ORIGIN,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        assert pre.status_code == 200
        assert pre.headers["access-control-allow-origin"] == ORIGIN
        assert pre.headers["access-control-allow-private-network"] == "true"
        bad = await d.api.options(
            "/v1/state",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        assert "access-control-allow-origin" not in bad.headers
        r = await d.api.put("/v1/features/runes", json={"enabled": "talvez"})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"
        assert (await d.api.put("/v1/features/nada", json={"enabled": True})).status_code == 404


async def test_features_ack_e_kr(tmp_path: Path) -> None:
    """CA-04 e CA-05."""
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake) as d:
            r = await d.api.put("/v1/features/auto_lock", json={"enabled": True})
            assert r.status_code == 409
            assert r.json()["error"]["code"] == "risk_ack_required"
            r = await d.api.put(
                "/v1/features/auto_lock",
                json={"enabled": True, "ack_risk": True, "ack_text_version": 2},
            )
            assert r.status_code == 409
            assert d.core.db is not None
            assert await d.core.db.fetchall("SELECT * FROM risk_acks") == []
            r = await d.api.put(
                "/v1/features/auto_lock",
                json={"enabled": True, "ack_risk": True, "ack_text_version": 1},
            )
            assert r.status_code == 200
            assert r.json()["enabled"] is True
            assert r.json()["ack"]["text_version"] == 1
            rows = await d.core.db.fetchall("SELECT feature, ack_text_version FROM risk_acks")
            assert [(x["feature"], x["ack_text_version"]) for x in rows] == [("auto_lock", "1")]
            assert read_user_config(d.core.ctx.paths.config)["features"]["auto_lock"] is True
            await d.core.advisor.configure()  # disponibilidade so e conhecida depois (AJ-17)
            feats = {f["id"]: f for f in (await d.api.get("/v1/features")).json()}
            assert feats["auto_lock"]["enabled"] is True
            assert feats["auto_accept"]["default_enabled"] is False
            assert feats["advisor"]["blocked_reason"] == "no_api_key"  # sem chave e sem CLI
            # Desligar nao exige ack.
            r = await d.api.put("/v1/features/auto_lock", json={"enabled": False})
            assert r.status_code == 200
    async with serve(FakeLcu()) as fake:
        seed(fake, region="KR")
        async with running_daemon(tmp_path / "kr", fake) as d:
            assert d.core.ctx.state.snapshot.connection.region == "KR"
            r = await d.api.put(
                "/v1/features/auto_accept",
                json={"enabled": True, "ack_risk": True, "ack_text_version": 1},
            )
            assert r.status_code == 423
            assert r.json()["error"]["code"] == "feature_blocked"
            feats = {f["id"]: f for f in (await d.api.get("/v1/features")).json()}
            assert feats["auto_ban"]["blocked_reason"] == "region_kr"


async def test_config_readonly_token_secrets_diagnostics(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        r = await d.api.patch("/v1/config", json={"builds": {"sources": {"mobalytics": False}}})
        assert r.status_code == 200
        assert r.json()["builds"]["sources"]["mobalytics"] is False
        assert d.core.ctx.settings.builds.sources.mobalytics is False
        r = await d.api.patch("/v1/config", json={"builds": {"nao_existe": 1}})
        assert r.status_code == 422
        r = await d.api.patch("/v1/config", json={"features": {"auto_accept": True}})
        assert r.status_code == 409
        for value in (1, "true", "yes"):
            r = await d.api.patch("/v1/config", json={"features": {"auto_accept": value}})
            assert r.status_code == 409
        assert d.core.ctx.settings.features.auto_accept is False
        assert (await d.api.post("/v1/readonly", json={"enabled": True})).json() == {
            "read_only": True
        }
        assert d.core.ctx.settings.features.read_only is True

        assert (
            await d.api.put("/v1/secrets/anthropic", json={"api_key": "sk-ant-teste-123"})
        ).json() == {"stored": True}
        assert memory_keyring.store[("draftsage", "anthropic_api_key")] == "sk-ant-teste-123"
        state = (await d.api.get("/v1/state")).json()
        assert state["advisor"]["key"] == "configured"
        assert "sk-ant" not in json.dumps(state)
        assert (await d.api.delete("/v1/secrets/anthropic")).json() == {"stored": False}

        diag = (await d.api.get("/v1/diagnostics")).json()
        assert diag["lcu"]["state"] == "waiting_client"
        assert diag["providers"] == {"opgg_mcp": "closed"}
        assert "features" in diag["supervisor"]

        assert (await d.api.post("/v1/token/rotate")).json() == {"rotated": True}
        assert (await d.api.get("/v1/state")).status_code == 401
        new = read_bridge(d.core.ctx.paths.bridge)
        assert new is not None and new["token"] != TOKEN
        r = await d.api.get("/v1/state", headers={"Authorization": f"Bearer {new['token']}"})
        assert r.status_code == 200


async def _ws(d: Running, origin: str | None = ORIGIN):  # type: ignore[no-untyped-def]
    headers = {"Origin": origin} if origin else {}
    return connect(f"ws://127.0.0.1:{d.core.port}/v1/events", additional_headers=headers)


async def test_ws_welcome_patch_ping(tmp_path: Path) -> None:
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        d.core.ws_ping_s = 0.2
        async with await _ws(d) as ws:
            await ws.send(hello())
            welcome = json.loads(await ws.recv())
            assert welcome["type"] == "welcome"
            assert welcome["seq"] == 0
            assert welcome["rev"] == welcome["state"]["rev"]
            await until(lambda: d.core.ws_clients == 1)
            await d.core.ctx.bus.publish(Toast(level="info", message="oi"))
            await d.core.registry.set_config("features.runes", False)
            await d.core.registry.publish()
            types: list[str] = []
            seqs: list[int] = []
            async with asyncio.timeout(3):
                while "ping" not in types or "state.patch" not in types:
                    msg = json.loads(await ws.recv())
                    assert msg["v"] == 1
                    types.append(msg["type"])
                    seqs.append(msg["seq"])
                    if msg["type"] == "state.patch":
                        assert msg["data"]["slice"] == "features"
                        assert msg["rev"] > welcome["rev"]
                    if msg["type"] == "ping":
                        await ws.send(json.dumps({"type": "pong"}))
            assert "toast" in types and "config.changed" in types
            assert seqs == list(range(1, len(seqs) + 1))


async def test_ws_rejeicoes(tmp_path: Path) -> None:
    """CA-17: sem hello em 5 s (0,5 s no teste), token errado, Origin fora do regex, major."""
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        async with await _ws(d) as ws:
            with pytest.raises(ConnectionClosed) as e:
                await asyncio.wait_for(ws.recv(), 3)
            assert e.value.rcvd is not None and e.value.rcvd.code == 1008
        async with await _ws(d) as ws:
            await ws.send(hello(token="errado"))
            with pytest.raises(ConnectionClosed) as e:
                await ws.recv()
            assert e.value.rcvd is not None and e.value.rcvd.code == 1008
        async with await _ws(d) as ws:
            await ws.send(hello(api_version="2.0.0"))
            with pytest.raises(ConnectionClosed) as e:
                await ws.recv()
            assert e.value.rcvd is not None and e.value.rcvd.code == 4000
        with pytest.raises(InvalidStatus) as st:
            async with await _ws(d, origin="https://evil.example"):
                pass
        assert st.value.response.status_code == 403
        # Sem Origin (processo local, nao navegador): aceito.
        async with await _ws(d, origin=None) as ws:
            await ws.send(hello())
            assert json.loads(await ws.recv())["type"] == "welcome"
