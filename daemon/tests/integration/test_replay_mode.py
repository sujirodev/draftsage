# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Modo replay de dev (AJ-05): `draftsage run --replay` com o FakeLcu no lugar da LCU real."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
import pytest

from draftsage.__main__ import build_parser
from draftsage.api.app import create_app
from draftsage.api.bootstrap import bind_socket, run_daemon
from draftsage.api.deps import Core, build_core
from draftsage.builds.cache import BuildCache
from draftsage.builds.chain import BuildChain
from draftsage.dev.replay import ReplayPlayer, ReplayWatch, open_replay
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.discovery import Discovery
from tests.fake_lcu.scenario import SCENARIOS
from tests.integration.conftest import make_ctx
from tests.integration.harness import TOKEN, StaticProvider, until

pytestmark = [pytest.mark.asyncio, pytest.mark.timeout(60)]

PHASE = "/lol-gameflow/v1/gameflow-phase"
REAL = SCENARIOS / "real"


@dataclass
class Replaying:
    core: Core
    player: ReplayPlayer
    api: httpx2.AsyncClient

    def phase(self) -> str:
        return self.core.ctx.state.snapshot.gameflow.phase


def run_args(*extra: str) -> Any:
    return build_parser().parse_args(["run", *extra])


@contextlib.asynccontextmanager
async def replay_daemon(tmp_path: Path, args: Any) -> AsyncIterator[Replaying]:
    """Mesma montagem do `_serve` em modo replay, com builds estaticas (sem rede)."""
    ctx = make_ctx(tmp_path)
    async with contextlib.AsyncExitStack() as stack:
        watch, player = await open_replay(stack, args, ctx.paths)
        connector = LcuConnector(watch, ready_timeout_s=1, ready_poll_s=0.05)
        chain = BuildChain(
            [StaticProvider()],
            BuildCache(None, ctx.clock, 12),
            ctx.clock,
            min_games=0,
            timeout_s=5,
        )
        core = build_core(ctx, token=TOKEN, connector=connector, chain=chain, replay=player)
        await core.registry.load()
        sock = bind_socket(0, 1)
        task = asyncio.create_task(run_daemon(core, create_app(core), sock))
        api = httpx2.AsyncClient(
            base_url=f"http://127.0.0.1:{sock.getsockname()[1]}",
            headers={"Authorization": f"Bearer {TOKEN}"},
            trust_env=False,
        )
        try:
            await until(lambda: core.server is not None and core.server.started)
            yield Replaying(core, player, api)
        finally:
            core.request_stop()
            await asyncio.wait_for(task, 10)
            await api.aclose()
            sock.close()


def small_scenario(tmp_path: Path, offset_ms: int = 0) -> Path:
    """Cenario sintetico: Lobby (0 s), Matchmaking (10 s), Lobby (20 s), EndOfGame (30 s)."""
    d = tmp_path / "99-sintetico"
    d.mkdir()
    rest = {"/lol-summoner/v1/current-summoner": {"summonerId": 123}}
    (d / "snapshot.json").write_text(json.dumps({"rest": rest}), encoding="utf-8")
    phases = [
        (t + offset_ms, p)
        for t, p in [(0, "Lobby"), (10000, "Matchmaking"), (20000, "Lobby"), (30000, "EndOfGame")]
    ]
    lines = [
        json.dumps({"t": t, "kind": "wamp", "uri": PHASE, "eventType": "Update", "data": p})
        for t, p in phases
    ]
    (d / "lcu.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return d


async def test_run_replay_expoe_modo_e_nao_escreve_na_lcu(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_discovery(*a: Any, **k: Any) -> None:
        raise AssertionError("modo replay nao pode procurar a LCU real")

    monkeypatch.setattr(Discovery, "__init__", no_discovery)
    slug = "01-solo-troca-rota-thresh"
    writes_file = tmp_path / "escritas.jsonl"
    args = run_args(
        "--replay",
        str(REAL / slug),
        "--velocidade",
        "25",
        "--pausa-max-ms",
        "2500",
        "--pausar-em",
        "2:50",
        "--escritas",
        str(writes_file),
    )
    async with replay_daemon(tmp_path, args) as r:
        health = (await r.api.get("/v1/health")).json()
        assert health["mode"] == "replay"
        assert health["replay"]["scenario"] == slug
        assert health["replay"]["speed"] == 25

        # AJ-24: a 25x a champ select dura ~1 s real depois do lock e o import podia ser
        # interrompido pelo fim dela em CI lento. Pausa logo depois do lock (166,7 s), espera o
        # import inteiro chegar ao FakeLcu e so entao continua ate o fim.
        fake = r.player.fake
        await until(lambda: r.player.status == "paused", within=30)

        def imported() -> bool:
            uris = {(w["method"], w["uri"]) for w in fake.writes}
            return ("PATCH", "/lol-champ-select/v1/session/my-selection") in uris and any(
                w["uri"].startswith("/lol-item-sets/") for w in fake.writes
            )

        await until(imported, within=30)
        assert (await r.api.post("/v1/dev/replay/resume")).json()["status"] == "playing"
        await until(lambda: r.player.status == "finished", within=40)
        connector = r.core.connector
        assert connector is not None and isinstance(connector.watch, ReplayWatch)
        assert connector.http is not None
        assert str(connector.http._client.base_url).endswith(f":{fake.port}")

        state = (await r.api.get("/v1/state")).json()
        assert state["replay"]["status"] == "finished"
        assert state["replay"]["t_ms"] == state["replay"]["duration_ms"] > 0
        assert r.phase() == "EndOfGame"

        # Import ao lock foi para o FakeLcu e ficou registrado no arquivo.
        uris = {(w["method"], w["uri"]) for w in fake.writes}
        assert ("PATCH", "/lol-champ-select/v1/session/my-selection") in uris
        logged = [json.loads(x) for x in writes_file.read_text(encoding="utf-8").splitlines()]
        assert [(w["method"], w["uri"]) for w in logged] == [
            (w["method"], w["uri"]) for w in fake.writes
        ]
        assert all(w["scenario"] == slug for w in logged)
        assert state["replay"]["writes"] == len(fake.writes)


async def test_controle_pausa_continua_pula_e_reinicia(tmp_path: Path) -> None:
    args = run_args("--replay", str(small_scenario(tmp_path)), "--velocidade", "1")
    async with replay_daemon(tmp_path, args) as r:
        await until(lambda: r.player.status == "playing" and r.phase() == "Lobby")
        no_token = httpx2.AsyncClient(base_url=r.api.base_url, trust_env=False)
        async with no_token:
            assert (await no_token.post("/v1/dev/replay/pause")).status_code == 401

        paused = (await r.api.post("/v1/dev/replay/pause")).json()
        assert paused["status"] == "paused"
        await asyncio.sleep(0.3)
        assert (await r.api.get("/v1/dev/replay")).json()["t_ms"] == paused["t_ms"]

        # Pular para frente aplica os eventos ate t e continua pausado.
        jumped = (await r.api.post("/v1/dev/replay/seek", json={"t_ms": 25000})).json()
        assert (jumped["status"], jumped["t_ms"], jumped["events"]) == ("paused", 25000, 3)
        await until(lambda: r.phase() == "Lobby" and r.core.ctx.state.rev > 0)
        assert r.core.ctx.state.snapshot.replay is not None
        assert r.core.ctx.state.snapshot.replay["t_ms"] == 25000

        resumed = (await r.api.post("/v1/dev/replay/resume")).json()
        assert resumed["status"] == "playing"
        await until(lambda: r.player.t_ms > 25000, within=3)

        # Pular para tras reinicia: REST inicial, WAMP derrubado e reconectado.
        connections = r.core.connector.connections if r.core.connector else 0
        back = (await r.api.post("/v1/dev/replay/seek", json={"t_ms": 12000})).json()
        assert back["events"] == 2 and back["status"] == "playing"
        assert r.core.connector is not None
        conn = r.core.connector
        await until(lambda: r.phase() == "Matchmaking" and conn.connections > connections)

        restarted = (await r.api.post("/v1/dev/replay/restart")).json()
        assert restarted["status"] == "playing" and restarted["t_ms"] < 2000
        await until(lambda: r.phase() == "Lobby")


async def test_pausar_em_congela_no_instante(tmp_path: Path) -> None:
    args = run_args(
        "--replay", str(small_scenario(tmp_path)), "--velocidade", "20", "--pausar-em", "0:15"
    )
    async with replay_daemon(tmp_path, args) as r:
        await until(lambda: r.player.status == "paused", within=5)
        info = (await r.api.get("/v1/dev/replay")).json()
        assert (info["t_ms"], info["events"]) == (15000, 2)
        await until(lambda: r.phase() == "Matchmaking")


async def test_tempo_do_selo_e_o_do_cenario_mesmo_sem_evento_em_zero(tmp_path: Path) -> None:
    """Validacao do lote 1: o 01 comeca em t=38,9 s; `--pausar-em` e o selo usam o `t` do
    cenario (o do README), nao o tempo desde o primeiro evento."""
    args = run_args(
        "--replay", str(small_scenario(tmp_path, 5000)), "--velocidade", "20", "--pausar-em", "0:12"
    )
    async with replay_daemon(tmp_path, args) as r:
        await until(lambda: r.player.status == "paused", within=5)
        info = (await r.api.get("/v1/dev/replay")).json()
        assert (info["t_ms"], info["events"], info["duration_ms"]) == (12000, 1, 35000)
        jumped = (await r.api.post("/v1/dev/replay/seek", json={"t_ms": 15000})).json()
        assert (jumped["t_ms"], jumped["events"]) == (15000, 2)


async def test_rotas_de_replay_fora_do_modo_replay(tmp_path: Path) -> None:
    ctx = make_ctx(tmp_path)
    core = build_core(ctx, token=TOKEN)
    app = create_app(core)
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport,
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {TOKEN}"},
    ) as api:
        health = (await api.get("/v1/health")).json()
        assert (health["mode"], health["replay"]) == ("normal", None)
        r = await api.post("/v1/dev/replay/pause")
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "replay_inactive"
        assert (await api.get("/v1/state")).json()["replay"] is None


async def test_cli_replay_le_opcoes() -> None:
    args = run_args(
        "--replay", "x", "--velocidade", "4", "--pausa-max-ms", "900", "--porta-fake", "5555"
    )
    assert (args.replay, args.velocidade, args.pausa_max_ms, args.porta_fake) == (
        "x",
        4.0,
        900,
        5555,
    )
    assert run_args("--pausar-em", "1:30").pausar_em == 90000
    assert run_args("--pausar-em", "12").pausar_em == 12000
    assert run_args().replay is None
