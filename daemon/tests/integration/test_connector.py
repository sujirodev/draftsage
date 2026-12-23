# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest

from draftsage.core.events import LcuApiEvent
from draftsage.core.supervisor import Context
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.discovery import ProcInfo
from draftsage.lcu.wamp import topic_for
from tests.fake_lcu import scenario
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.conftest import fake_discovery, make_ctx

CS_TOPIC = topic_for("/lol-champ-select/v1/session")


def seed(fake: FakeLcu) -> None:
    fake.set("/lol-gameflow/v1/gameflow-phase", "None")
    fake.set("/lol-summoner/v1/current-summoner", {"summonerId": 123, "puuid": "p"})
    fake.set("/riotclient/region-locale", {"region": "BR", "locale": "pt_BR"})
    fake.set("/lol-patch/v1/game-version", "16.24.8469498+branch.releases-16-24")


async def until(pred: Callable[[], bool], within: float = 5.0) -> None:
    async with asyncio.timeout(within):
        while not pred():  # noqa: ASYNC110 - polling de teste
            await asyncio.sleep(0.01)


async def start(ctx: Context, league: Path) -> tuple[LcuConnector, asyncio.Task[None]]:
    procs = [ProcInfo(4242, "LeagueClientUx.exe", str(league / "LeagueClientUx.exe"))]
    conn = LcuConnector(fake_discovery(league, procs), ready_timeout_s=1, ready_poll_s=0.05)
    return conn, asyncio.create_task(conn.run(ctx))


@pytest.mark.asyncio
async def test_conecta_ressincroniza_e_projeta_cenario_real(
    fake_lcu: FakeLcu, tmp_path: Path
) -> None:
    seed(fake_lcu)
    league = tmp_path / "lol"
    fake_lcu.write_lockfile(league)
    ctx = make_ctx(tmp_path)
    sub = ctx.bus.subscribe(["lcu.event"])
    conn, task = await start(ctx, league)
    try:
        await until(lambda: ctx.state.snapshot.connection.state == "connected")
        snap = ctx.state.snapshot
        assert (snap.connection.region, snap.connection.patch) == ("BR", "16.24")
        assert snap.gameflow.phase == "None"
        assert conn.summoner_id == 123
        await fake_lcu.wait_subscribed(CS_TOPIC)

        items = scenario.load("practice_tool_champ_select.jsonl")
        wamp_items = [it for it in items if it["kind"] == "wamp"]
        cut = next(
            i
            for i, it in enumerate(wamp_items)
            if it["uri"] == "/lol-champ-select/v1/session" and it["eventType"] == "Update"
        )
        await scenario.play(fake_lcu, wamp_items[: cut + 1])
        await until(
            lambda: (
                (cs := ctx.state.snapshot.champ_select) is not None
                and cs["my_action"] is not None
                and cs["my_action"]["champion_id"] == 2
            )
        )
        snap = ctx.state.snapshot
        assert snap.gameflow.phase == "ChampSelect"
        assert snap.champ_select is not None
        assert snap.champ_select["queue_kind"] == "custom"
        assert snap.champ_select["pickable_ids_count"] == 173

        await scenario.play(fake_lcu, wamp_items[cut + 1 :])
        await until(lambda: ctx.state.snapshot.gameflow.phase == "None")
        await until(lambda: ctx.state.snapshot.champ_select is None)
        assert sub.qsize() > 0
        ev = await sub.get()
        assert isinstance(ev, LcuApiEvent)
        # Conector so le: nenhuma escrita chegou ao FakeLcu.
        assert fake_lcu.writes == []
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_reconecta_com_nova_porta_e_senha(tmp_path: Path) -> None:
    """CA-12: queda do WAMP e troca de porta/senha -> connected de novo, rev monotono."""
    league = tmp_path / "lol"
    ctx = make_ctx(tmp_path)
    revs: list[int] = []
    async with serve(FakeLcu("senha-primeira-01")) as first:
        seed(first)
        first.write_lockfile(league)
        conn, task = await start(ctx, league)
        await until(lambda: ctx.state.snapshot.connection.state == "connected")
        revs.append(ctx.state.rev)
        await first.wait_subscribed(topic_for("/lol-gameflow/v1/gameflow-phase"))
    # Servidor antigo caiu; o client "reabriu" com outra porta e senha.
    try:
        await until(lambda: ctx.state.snapshot.connection.state != "connected")
        revs.append(ctx.state.rev)
        async with serve(FakeLcu("senha-segunda-02")) as second:
            seed(second)
            second.set("/lol-gameflow/v1/gameflow-phase", "Lobby")
            second.write_lockfile(league)
            await until(lambda: ctx.state.snapshot.connection.state == "connected", 10)
            assert ctx.state.snapshot.gameflow.phase == "Lobby"
            assert conn.connections == 2
            assert second.gets  # falou com o servidor novo
            revs.append(ctx.state.rev)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert revs == sorted(revs) and len(set(revs)) == 3


@pytest.mark.asyncio
async def test_evento_de_2_mib_nao_fecha_o_wamp(fake_lcu: FakeLcu, tmp_path: Path) -> None:
    """CA-22: evento de champ select de 2 MiB recebido sem derrubar a conexao."""
    seed(fake_lcu)
    league = tmp_path / "lol"
    fake_lcu.write_lockfile(league)
    ctx = make_ctx(tmp_path)
    conn, task = await start(ctx, league)
    try:
        await until(lambda: ctx.state.snapshot.connection.state == "connected")
        await fake_lcu.wait_subscribed(CS_TOPIC)
        big = {
            "id": "grande",
            "localPlayerCellId": 0,
            "myTeam": [{"cellId": 0, "championId": 1}],
            "padding": "x" * (2 * 1024 * 1024),
        }
        await fake_lcu.emit("/lol-champ-select/v1/session", "Update", big)
        await until(lambda: ctx.state.snapshot.champ_select is not None)
        assert conn.wamp is not None
        assert conn.wamp.max_event_bytes > 2 * 1024 * 1024
        await fake_lcu.emit("/lol-gameflow/v1/gameflow-phase", "Update", "Lobby")
        await until(lambda: ctx.state.snapshot.gameflow.phase == "Lobby")
        assert conn.connections == 1
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
