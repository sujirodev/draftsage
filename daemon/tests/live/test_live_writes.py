# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Escritas reais pelo daemon numa sala custom de Practice Tool (T-17).

`uv run pytest -m live -s tests/live/test_live_writes.py`

Cria a sala e o champ select direto na LCU (rotas de lobby sao bloqueadas no daemon de
proposito), sobe o daemon em processo e chama a API dele: hover, feiticos, item sets e runas.
Nunca trava campeao. No fim roda `game_cleanup.ensure_no_game` (tira o hover, cancela a
sala, fecha o jogo com WM_CLOSE se ele abriu, trata Reconnect e confere a fase `None`) e so
depois restaura item sets e a pagina de runas originais.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import pytest_asyncio

from draftsage.api.app import create_app
from draftsage.api.bootstrap import bind_socket, run_daemon
from draftsage.api.deps import Core, build_core
from draftsage.builds.cache import BuildCache
from draftsage.builds.chain import BuildChain
from draftsage.builds.lolalytics import LolalyticsProvider
from draftsage.builds.mobalytics import MobalyticsProvider
from draftsage.builds.opgg_mcp import OpggMcpProvider, mcp_tool_caller
from draftsage.builds.provider import user_agent
from draftsage.builds.static_data import StaticDataLoader
from draftsage.config.settings import Paths, Settings
from draftsage.core.supervisor import Context
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.discovery import Discovery
from draftsage.lcu.http import LcuHttp
from draftsage.lcu.session import LcuSession
from tests.live import game_cleanup

pytestmark = [pytest.mark.live, pytest.mark.asyncio]

TOKEN = "token-live-0123456789abcdef"
LOBBY = {
    "customGameLobby": {
        "configuration": {
            "gameMode": "PRACTICETOOL",
            "gameMutator": "",
            "gameServerRegion": "",
            "mapId": 11,
            "mutators": {"id": 1},
            "spectatorPolicy": "AllAllowed",
            "teamSize": 5,
        },
        "lobbyName": "draftsage-live",
        "lobbyPassword": None,
    },
    "isCustom": True,
    "queueId": 3140,
}
PAGE_FIELDS = ("id", "name", "primaryStyleId", "subStyleId", "selectedPerkIds", "current")


async def until(pred: Any, within: float = 20.0, step: float = 0.2) -> None:
    async with asyncio.timeout(within):
        while not await pred():  # noqa: ASYNC110 - polling da LCU real
            await asyncio.sleep(step)


@pytest_asyncio.fixture
async def lcu() -> AsyncIterator[LcuHttp]:
    info = Discovery().probe()
    if info is None:
        pytest.skip("client do League fechado")
    http = LcuHttp(LcuSession.from_info(info).http_client(timeout=10))
    phase = (await http.get("/lol-gameflow/v1/gameflow-phase")).body
    if phase != "None":
        await http.aclose()
        pytest.skip(f"client fora da fase None ({phase})")
    yield http
    await http.aclose()


@pytest_asyncio.fixture
async def room() -> AsyncIterator[game_cleanup.Lcu]:
    """LCU sincrona da limpeza; o teardown garante que nao sobrou sala nem partida."""
    info = Discovery().probe()
    if info is None:
        pytest.skip("client do League fechado")
    sync = game_cleanup.Lcu(info.port, info.password.get_secret_value())
    try:
        yield sync
    finally:
        await asyncio.to_thread(game_cleanup.ensure_no_game, sync)


@pytest_asyncio.fixture
async def daemon(tmp_path: Path) -> AsyncIterator[tuple[Core, httpx2.AsyncClient]]:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path / "data"))
    b = ctx.settings.builds
    async with httpx2.AsyncClient(
        headers={"User-Agent": user_agent(b.user_agent)}, timeout=20
    ) as client:
        static = StaticDataLoader(client, tmp_path / "static")
        chain = BuildChain(
            [
                OpggMcpProvider(static, mcp_tool_caller(timeout_s=20)),
                LolalyticsProvider(client, static),
                MobalyticsProvider(client, static),
            ],
            BuildCache(None, ctx.clock, 12),
            ctx.clock,
            min_games=b.min_games,
            timeout_s=20,
        )
        connector = LcuConnector(Discovery(clock=ctx.clock), ctx.settings.lcu)
        core = build_core(ctx, token=TOKEN, connector=connector, chain=chain, static=static)
        sock = bind_socket(0, 1)
        task = asyncio.create_task(run_daemon(core, create_app(core), sock))
        api = httpx2.AsyncClient(
            base_url=f"http://127.0.0.1:{sock.getsockname()[1]}",
            headers={"Authorization": f"Bearer {TOKEN}"},
            timeout=60,
            trust_env=False,
        )
        try:
            async with asyncio.timeout(20):
                while ctx.state.snapshot.connection.state != "connected":  # noqa: ASYNC110
                    await asyncio.sleep(0.1)
            yield core, api
        finally:
            core.request_stop()
            await asyncio.wait_for(task, 15)
            await api.aclose()
            sock.close()


async def test_live_escritas_pelo_daemon_em_practice_tool(
    lcu: LcuHttp, room: game_cleanup.Lcu, daemon: tuple[Core, httpx2.AsyncClient]
) -> None:
    core, api = daemon
    sid = core.gateway.summoner_id
    assert isinstance(sid, int)
    sets_path = f"/lol-item-sets/v1/item-sets/{sid}/sets"
    orig_sets = (await lcu.get(sets_path)).body
    orig_page = (await lcu.get("/lol-perks/v1/currentpage")).body
    assert isinstance(orig_sets, dict) and isinstance(orig_page, dict)
    if "id" not in orig_page:
        pytest.skip("sem pagina de runas atual para restaurar no fim")
    page_id = orig_page["id"]
    restore_page = {k: orig_page[k] for k in PAGE_FIELDS}
    report: dict[str, Any] = {}
    try:
        r = await lcu.request("POST", "/lol-lobby/v2/lobby", LOBBY)
        assert r.ok, r
        await asyncio.sleep(2)
        r = await lcu.request("POST", "/lol-lobby/v1/lobby/custom/start-champ-select")
        assert r.ok, r

        async def in_cs() -> bool:
            cs = core.ctx.state.snapshot.champ_select
            return bool(cs and cs.get("my_action") and cs["my_action"].get("is_in_progress"))

        await until(in_cs)
        cs = core.ctx.state.snapshot.champ_select
        assert cs is not None
        pickable = (await lcu.get("/lol-champ-select/v1/pickable-champion-ids")).body
        champion = 103 if 103 in pickable else sorted(pickable)[0]
        action_id = cs["my_action"]["id"]

        # Hover (CA-07 ao vivo): readback sem completed.
        r = await api.post(
            "/v1/actions/hover",
            json={"champion_id": champion, "action_id": action_id, "champ_select_id": cs["id"]},
        )
        assert r.status_code == 200, r.text
        await asyncio.sleep(1)
        session = (await lcu.get("/lol-champ-select/v1/session")).body
        act = next(a for g in session["actions"] for a in g if a["id"] == action_id)
        report["hover"] = (act["championId"], act["completed"])
        assert act["championId"] == champion and act["completed"] is False

        # Build real + feiticos + item sets.
        r = await api.post(
            "/v1/builds/apply", json={"champion_id": champion, "parts": ["spells", "items"]}
        )
        assert r.status_code == 200, r.text
        report["apply"] = r.json()
        assert {x["status"] for x in r.json()["results"]} == {"applied"}
        build = (await api.get("/v1/builds", params={"champion_id": champion})).json()
        mine = (await lcu.get("/lol-champ-select/v1/session/my-selection")).body
        report["spells"] = (mine["spell1Id"], mine["spell2Id"])
        assert {mine["spell1Id"], mine["spell2Id"]} == set(build["spells"])
        after = (await lcu.get(sets_path)).body
        report["item_sets"] = [s["title"] for s in after["itemSets"]]

        def user_uids(sets: dict[str, Any]) -> list[str]:
            return [s["uid"] for s in sets["itemSets"] if not s["title"].startswith("[draftsage]")]

        # Sets do usuario intactos e na ordem; um [draftsage] de rodada anterior e substituido.
        assert user_uids(after) == user_uids(orig_sets)
        assert any(s["title"].startswith("[draftsage]") for s in after["itemSets"])

        # Runas: conta cheia e sem pagina propria -> recusa sem apagar nada (CA-11 ao vivo).
        pages_before = [p["id"] for p in (await lcu.get("/lol-perks/v1/pages")).body]
        inv = (await lcu.get("/lol-perks/v1/inventory")).body
        r = await api.post("/v1/builds/apply", json={"champion_id": champion, "parts": ["runes"]})
        report["runes_sem_pagina"] = r.json()
        if not inv["canAddCustomPage"]:
            assert r.json()["results"][0]["reason"] == "no_rune_page_slot"
        # Pagina propria (renomeia a atual por um instante) -> PUT nela + currentpage.
        tmp = {**restore_page, "name": "[draftsage] teste"}
        assert (await lcu.request("PUT", f"/lol-perks/v1/pages/{page_id}", tmp)).ok
        r = await api.post("/v1/builds/apply", json={"champion_id": champion, "parts": ["runes"]})
        assert r.json()["results"][0]["status"] == "applied", r.text
        page = (await lcu.get(f"/lol-perks/v1/pages/{page_id}")).body
        report["runes_put"] = (page["name"], page["selectedPerkIds"])
        assert page["name"].startswith("[draftsage]")
        assert page["selectedPerkIds"] == build["runes"]["perk_ids"]
        assert [p["id"] for p in (await lcu.get("/lol-perks/v1/pages")).body] == pages_before
        # Nada foi travado.
        assert core.ctx.state.snapshot.champ_select["locked"] is False  # type: ignore[index]
    finally:
        # Sala primeiro: hover pendente com o timer acabando trava o campeao e abre o jogo.
        await asyncio.to_thread(game_cleanup.ensure_no_game, room)
        await lcu.request("PUT", sets_path, orig_sets)
        await lcu.request("PUT", f"/lol-perks/v1/pages/{page_id}", restore_page)
        await lcu.request("PUT", "/lol-perks/v1/currentpage", page_id)
        print("\nrelatorio live:", report)
    restored = (await lcu.get(sets_path)).body
    assert [s["uid"] for s in restored["itemSets"]] == [s["uid"] for s in orig_sets["itemSets"]]
    page = (await lcu.get(f"/lol-perks/v1/pages/{page_id}")).body
    assert {k: page[k] for k in PAGE_FIELDS if k != "current"} == {
        k: restore_page[k] for k in PAGE_FIELDS if k != "current"
    }
