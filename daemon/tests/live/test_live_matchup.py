# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Matchup ao vivo numa sala custom de Practice Tool (spec 05, verificacao manual).

`uv run pytest -m live -s tests/live/test_live_matchup.py`

Practice Tool nao tem inimigos nem `assignedPosition`: confere a projecao real da sessao, a
rota inferida pelo meu hover, a rota manual pelo pin, o confronto pelas fontes reais
(1 requisicao por dominio) e o item set do confronto. Nunca trava campeao; no fim limpa a sala
(`game_cleanup.ensure_no_game`) e restaura os item sets originais.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import pytest_asyncio
from aiolimiter import AsyncLimiter

from draftsage.api.app import create_app
from draftsage.api.bootstrap import bind_socket, run_daemon
from draftsage.api.deps import Core, build_core
from draftsage.builds.lolalytics_matchup import LolalyticsMatchupProvider
from draftsage.builds.matchup_cache import MatchupCache
from draftsage.builds.matchup_chain import MatchupChain
from draftsage.builds.mobalytics_matchup import MobalyticsMatchupProvider
from draftsage.builds.opgg_matchup import OpggMatchupProvider
from draftsage.builds.opgg_mcp import limited, mcp_tool_caller
from draftsage.builds.provider import user_agent
from draftsage.builds.static_data import StaticDataLoader
from draftsage.config.settings import Paths, Settings
from draftsage.core.supervisor import Context
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.discovery import Discovery
from draftsage.lcu.http import LcuHttp
from draftsage.lcu.session import LcuSession
from draftsage.matchup.lane_priors import LanePriors
from tests.live import game_cleanup
from tests.live.test_live_writes import LOBBY, TOKEN

pytestmark = [pytest.mark.live, pytest.mark.asyncio]

YASUO, MORDE = 157, 82


async def wait(pred: Any, within: float = 30.0) -> None:
    async with asyncio.timeout(within):
        while not pred():  # noqa: ASYNC110 - polling da LCU real
            await asyncio.sleep(0.2)


@pytest_asyncio.fixture
async def setup(tmp_path: Path) -> AsyncIterator[tuple[Core, httpx2.AsyncClient, LcuHttp, Any]]:
    info = Discovery().probe()
    if info is None:
        pytest.skip("client do League fechado")
    lcu = LcuHttp(LcuSession.from_info(info).http_client(timeout=10))
    if (await lcu.get("/lol-gameflow/v1/gameflow-phase")).body != "None":
        await lcu.aclose()
        pytest.skip("client fora da fase None")
    room = game_cleanup.Lcu(info.port, info.password.get_secret_value())
    ctx = Context(settings=Settings(), paths=Paths(tmp_path / "data"))
    async with httpx2.AsyncClient(
        headers={"User-Agent": user_agent(ctx.settings.builds.user_agent)}, timeout=20
    ) as client:
        static = StaticDataLoader(client, tmp_path / "static")
        call = limited(mcp_tool_caller(timeout_s=20), AsyncLimiter(1, 1))
        chain = MatchupChain(
            [
                LolalyticsMatchupProvider(client, static),
                OpggMatchupProvider(static, call),
                MobalyticsMatchupProvider(client, static),
            ],
            MatchupCache(None, ctx.clock, 12),
            ctx.clock,
            lambda: ctx.settings,
        )
        priors = LanePriors(static, ctx.clock, lambda: ctx.settings, call_tool=call)
        connector = LcuConnector(Discovery(clock=ctx.clock), ctx.settings.lcu)
        core = build_core(
            ctx,
            token=TOKEN,
            connector=connector,
            static=static,
            matchup_chain=chain,
            priors=priors,
        )
        sock = bind_socket(0, 1)
        task = asyncio.create_task(run_daemon(core, create_app(core), sock))
        api = httpx2.AsyncClient(
            base_url=f"http://127.0.0.1:{sock.getsockname()[1]}",
            headers={"Authorization": f"Bearer {TOKEN}"},
            timeout=60,
            trust_env=False,
        )
        try:
            await wait(lambda: ctx.state.snapshot.connection.state == "connected", 20)
            yield core, api, lcu, room
        finally:
            await asyncio.to_thread(game_cleanup.ensure_no_game, room)
            core.request_stop()
            await asyncio.wait_for(task, 15)
            await api.aclose()
            await lcu.aclose()
            sock.close()


async def test_live_matchup_em_practice_tool(
    setup: tuple[Core, httpx2.AsyncClient, LcuHttp, Any],
) -> None:
    core, api, lcu, room = setup
    sid = core.gateway.summoner_id
    sets_path = f"/lol-item-sets/v1/item-sets/{sid}/sets"
    orig_sets = (await lcu.get(sets_path)).body
    assert isinstance(orig_sets, dict)
    report: dict[str, Any] = {}

    def m() -> dict[str, Any]:
        return core.ctx.state.snapshot.matchup

    try:
        assert (await lcu.request("POST", "/lol-lobby/v2/lobby", LOBBY)).ok
        await asyncio.sleep(2)
        assert (await lcu.request("POST", "/lol-lobby/v1/lobby/custom/start-champ-select")).ok
        await wait(lambda: bool((core.ctx.state.snapshot.champ_select or {}).get("my_action")))
        cs = core.ctx.state.snapshot.champ_select
        assert cs is not None
        report["enemies"] = cs["enemies"]
        pickable = (await lcu.get("/lol-champ-select/v1/pickable-champion-ids")).body
        if YASUO not in pickable:
            pytest.skip("Yasuo indisponivel nesta conta")
        r = await api.post(
            "/v1/actions/hover",
            json={"champion_id": YASUO, "action_id": cs["my_action"]["id"]},
        )
        assert r.status_code == 200, r.text
        await wait(lambda: m().get("my_champion_id") == YASUO and m().get("status") != "idle")
        report["sem_rota"] = {k: m().get(k) for k in ("status", "my_position", "position_source")}
        assert m()["position_source"] == "inferred"  # Practice Tool: sem assignedPosition
        assert m()["status"] == "waiting_enemies"

        r = await api.post("/v1/matchup/pin", json={"champion_id": None, "position": "top"})
        assert r.status_code == 200, r.text
        assert (r.json()["my_position"], r.json()["position_source"]) == ("top", "manual")

        r = await api.get(
            "/v1/matchup", params={"champion_id": YASUO, "vs": MORDE, "position": "top"}
        )
        assert r.status_code == 200, r.text
        data = r.json()
        report["fonte"] = (
            data["source"],
            data["summary"],
            [o["id"] for o in data["runes_options"]],
        )
        assert data["scope"] == "matchup" and data["arsenal"]["core_order"]

        body = {"champion_id": YASUO, "vs": MORDE, "position": "top", "parts": ["items"]}
        r = await api.post("/v1/matchup/apply", json=body)
        assert r.status_code == 200 and r.json()["results"][0]["status"] == "applied", r.text
        after = (await lcu.get(sets_path)).body
        own = next(s for s in after["itemSets"] if s["uid"] == "draftsage-157-top-vs-82")
        report["item_set"] = (own["title"], [b["type"] for b in own["blocks"]])
        user = [s["uid"] for s in orig_sets["itemSets"] if not s["title"].startswith("[draftsage]")]
        assert [s["uid"] for s in after["itemSets"] if s["uid"] in user] == user
        assert core.ctx.state.snapshot.champ_select["locked"] is False  # type: ignore[index]
    finally:
        await asyncio.to_thread(game_cleanup.ensure_no_game, room)
        await lcu.request("PUT", sets_path, orig_sets)
        print("\nrelatorio live matchup:", report)
    restored = (await lcu.get(sets_path)).body
    assert [s["uid"] for s in restored["itemSets"]] == [s["uid"] for s in orig_sets["itemSets"]]
