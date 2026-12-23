# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio
import base64
import hashlib
import itertools
import ssl

import httpx2
import pytest

from draftsage.core.clock import FakeClock
from draftsage.lcu.http import LcuHttp, LcuUnavailable
from draftsage.lcu.session import RIOTGAMES_PEM, LcuSession, lcu_ssl_context

# SHA-256 do riotgames.pem copiado de Leastrio/Shaco (MIT), igual ao de AlsoSylv/Irelia (MIT),
# RiotGames/leaguedirector e static.developer.riotgames.com (este com CRLF).
PEM_SHA256 = "0206a897c4b3e6ba5b235f52c978064d0b20594d21d9947ba2d3129167a0b1c7"


def test_pem_empacotado_e_contexto_tls() -> None:
    raw = RIOTGAMES_PEM.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == PEM_SHA256
    ctx = lcu_ssl_context()
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is False
    assert not ctx.verify_flags & ssl.VERIFY_X509_STRICT
    certs = ctx.get_ca_certs()
    assert len(certs) == 1
    assert "LoL Game Engineering Certificate Authority" in str(certs[0]["subject"])


def test_session_urls_e_auth() -> None:
    s = LcuSession(51515, "pw", "https")
    assert s.base_url == "https://127.0.0.1:51515"
    assert s.ws_url == "wss://127.0.0.1:51515/"
    assert s.auth_header == "Basic " + base64.b64encode(b"riot:pw").decode()
    assert "pw" not in repr(s)
    fake = LcuSession(1, "pw", "http")
    assert fake.ws_url == "ws://127.0.0.1:1/"
    assert fake.context() is None


def _http(handler: httpx2.MockTransport, clock: FakeClock, min_interval_ms: int) -> LcuHttp:
    client = LcuSession(51515, "pw", "http").http_client(transport=handler)
    return LcuHttp(client, clock=clock, min_interval_ms=min_interval_ms)


@pytest.mark.asyncio
async def test_basic_auth_e_corpo_json() -> None:
    seen: list[httpx2.Request] = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        seen.append(req)
        if req.url.path == "/vazio":
            return httpx2.Response(204)
        return httpx2.Response(200, json={"ok": True})

    http = _http(httpx2.MockTransport(handler), FakeClock(), min_interval_ms=0)
    r = await http.get("/lol-gameflow/v1/gameflow-phase")
    assert r.ok and r.body == {"ok": True}
    assert seen[0].headers["authorization"] == "Basic " + base64.b64encode(b"riot:pw").decode()
    r = await http.request("PATCH", "/vazio", {"championId": 1})
    assert r.status == 204 and r.body is None
    assert seen[1].content == b'{"championId":1}'
    await http.aclose()


@pytest.mark.asyncio
async def test_intervalo_minimo_entre_requests() -> None:
    clock = FakeClock()
    times: list[float] = []

    def handler(req: httpx2.Request) -> httpx2.Response:
        times.append(clock.monotonic())
        return httpx2.Response(200, json=1)

    http = _http(httpx2.MockTransport(handler), clock, min_interval_ms=50)
    task = asyncio.gather(http.get("/a"), http.get("/b"), http.get("/c"))
    for _ in range(10):
        await clock.advance(0.05)
    await task
    assert [b - a for a, b in itertools.pairwise(times)] == pytest.approx([0.05, 0.05])


@pytest.mark.asyncio
async def test_retry_so_em_get() -> None:
    calls: dict[str, int] = {}

    def handler(req: httpx2.Request) -> httpx2.Response:
        key = f"{req.method} {req.url.path}"
        calls[key] = calls.get(key, 0) + 1
        if req.url.path == "/cai":
            raise httpx2.ConnectError("recusado")
        if calls[key] < 3:
            return httpx2.Response(503)
        return httpx2.Response(200, json="ok")

    clock = FakeClock()
    http = _http(httpx2.MockTransport(handler), clock, min_interval_ms=0)
    task = asyncio.ensure_future(http.get("/instavel"))
    for _ in range(10):
        await clock.advance(1)
    assert (await task).body == "ok"
    assert calls["GET /instavel"] == 3

    r = await http.request("POST", "/instavel")
    assert r.status == 503
    assert calls["POST /instavel"] == 1

    with pytest.raises(LcuUnavailable):
        await http.request("PUT", "/cai")
    assert calls["PUT /cai"] == 1

    task2 = asyncio.ensure_future(http.get("/cai"))
    for _ in range(10):
        await clock.advance(1)
    with pytest.raises(LcuUnavailable):
        await task2
    assert calls["GET /cai"] == 3
