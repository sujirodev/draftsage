# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Testes ao vivo, SOMENTE leitura, contra o client real (`uv run pytest -m live -s`).

Nao fazem nenhuma escrita na LCU: so GET e assinatura WAMP.
Duracao da escuta WAMP: DRAFTSAGE_LIVE_WAMP_S (padrao 20 s).
"""

from __future__ import annotations

import asyncio
import os
import ssl
from collections import Counter
from pathlib import Path

import httpx2
import pytest

from draftsage.config.settings import Paths, Settings
from draftsage.core.supervisor import Context
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.discovery import ClientInfo, Discovery
from draftsage.lcu.http import LcuHttp, LcuUnavailable
from draftsage.lcu.session import LcuSession
from draftsage.lcu.wamp import LcuDisconnected, WampClient

pytestmark = pytest.mark.live

PHASES = {
    "None", "Lobby", "Matchmaking", "CheckedIntoTournament", "ReadyCheck", "ChampSelect",
    "GameStart", "FailedToLaunch", "InProgress", "Reconnect", "WaitingForStats",
    "PreEndOfGame", "EndOfGame", "TerminatedInError",
}  # fmt: skip


@pytest.fixture
def info() -> ClientInfo:
    found = Discovery().probe()
    if found is None:
        pytest.skip("client do League fechado")
    return found


@pytest.mark.asyncio
async def test_tls_com_riotgames_pem_e_gets(info: ClientInfo) -> None:
    assert info.protocol == "https"
    session = LcuSession.from_info(info)
    http = LcuHttp(session.http_client())
    try:
        phase = await http.get("/lol-gameflow/v1/gameflow-phase")
        assert phase.status == 200 and phase.body in PHASES
        for uri in (
            "/lol-summoner/v1/current-summoner",
            "/riotclient/region-locale",
            "/lol-patch/v1/game-version",
            "/lol-perks/v1/currentpage",
        ):
            assert (await http.get(uri)).status == 200, uri
        print(f"\nfase={phase.body} source={info.source}")
    finally:
        await http.aclose()

    # Sem o pem (contexto padrao do sistema) a LCU nao e confiavel: prova que o pem e a raiz.
    plain = ssl.create_default_context()
    plain.check_hostname = False
    client = httpx2.AsyncClient(
        base_url=session.base_url, verify=plain, auth=("riot", session.password), trust_env=False
    )
    with pytest.raises(LcuUnavailable):
        await LcuHttp(client).get("/lol-gameflow/v1/gameflow-phase", retries=0)
    await client.aclose()


@pytest.mark.asyncio
async def test_wamp_todos_eventos_keepalive_e_maior_evento(info: ClientInfo) -> None:
    seconds = float(os.environ.get("DRAFTSAGE_LIVE_WAMP_S", "20"))
    wamp = WampClient(LcuSession.from_info(info), ["OnJsonApiEvent"], keepalive_s=2)
    sizes: Counter[str] = Counter()

    async def listen() -> None:
        async for ev in wamp.events():
            sizes[ev.uri] = max(sizes[ev.uri], ev.size)

    await wamp.open()
    try:
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(seconds):
                await listen()
    except LcuDisconnected as e:  # pragma: no cover - so ao vivo
        pytest.fail(f"WAMP caiu com keepalive de 2 s: {e}")
    finally:
        await wamp.close()
    top = sizes.most_common(3)
    print(f"\neventos={wamp.received} maior={wamp.max_event_bytes} top={top}")


@pytest.mark.asyncio
async def test_conector_real_chega_em_connected(info: ClientInfo, tmp_path: Path) -> None:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path / "d"))
    conn = LcuConnector(Discovery())
    task = asyncio.create_task(conn.run(ctx))
    try:
        async with asyncio.timeout(15):
            while ctx.state.snapshot.connection.state != "connected":  # noqa: ASYNC110
                await asyncio.sleep(0.1)
        snap = ctx.state.snapshot
        assert snap.connection.region and snap.connection.patch
        assert snap.gameflow.phase in PHASES
        assert conn.http is not None and conn.http.requests >= 7
        print(f"\nconnection={snap.connection.model_dump(mode='json')} phase={snap.gameflow.phase}")
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
