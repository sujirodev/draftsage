# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""AJ-25: modo de jogo, matriz por modo, fontes de ARAM e da Arena (fixtures de 2026-12-22)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2
import pytest

from draftsage.builds.arena import (
    ArenaData,
    ArenaDuo,
    ArenaTierRow,
    LolalyticsArena,
    parse_arena_full,
    parse_tierlist_html,
)
from draftsage.builds.lolalytics import LolalyticsProvider
from draftsage.builds.opgg_mcp import OpggMcpProvider
from draftsage.builds.provider import ProviderError, ProviderUnavailable
from draftsage.builds.static_data import StaticDataLoader
from draftsage.config.settings import Paths, Settings
from draftsage.core.clock import FakeClock
from draftsage.core.modes import effective, gameflow_info, mode_of, supported
from draftsage.core.supervisor import Context
from draftsage.features.auto_import import Builds
from draftsage.features.registry import Registry
from draftsage.lcu.projections import project_champ_select
from draftsage.rules.arena import avoid_for_synergy, rank_bans, rank_picks
from draftsage.rules.champion_pool import ChampionPool
from tests.integration.harness import make_build

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
MODES = FIXTURES / "modes"
REAL = Path(__file__).resolve().parents[1] / "scenarios" / "real"
NOW = datetime(2026, 12, 22, 19, 0, tzinfo=UTC)


def _events(slug: str, uri: str) -> list[dict[str, Any]]:
    out = []
    with (REAL / slug / "lcu.jsonl").open(encoding="utf-8") as f:
        for line in f:
            it = json.loads(line)
            if it["uri"] == uri and it.get("data"):
                out.append(it["data"])
    return out


# Modo ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("queue", "game_mode", "map_id", "want"),
    [
        (1750, "CHERRY", 30, "arena"),
        (2400, "KIWI", 12, "aram"),
        (450, None, None, "aram"),
        (420, None, None, "rift"),
        (420, "CLASSIC", 11, "rift"),
        (None, None, 30, "arena"),
        (900, "URF", 11, "outro"),
        (3140, None, None, None),  # custom/Practice Tool sem gameMode: vale o Rift
        (-1, "", 0, None),
        (None, None, None, None),
    ],
)
def test_mode_of(queue: Any, game_mode: Any, map_id: Any, want: str | None) -> None:
    assert mode_of(queue, game_mode, map_id) == want


def test_sem_modo_vale_rift_e_matriz_por_modo() -> None:
    assert effective(None) == "rift"
    assert supported("matchup", "rift") and not supported("matchup", "aram")
    assert not supported("runes", "arena") and not supported("spells", "arena")
    assert supported("item_sets", "arena") and supported("runes", "aram")
    assert supported("auto_accept", "outro") and not supported("auto_import", "outro")
    assert supported("auto_accept_invites", "outro")  # fora da matriz: nao depende do modo


def test_gameflow_info_dos_cenarios_reais() -> None:
    arena = [gameflow_info(s) for s in _events("04-arena-nautilus", "/lol-gameflow/v1/session")]
    assert arena[0]["mode"] is None  # lobby: id -1, gameMode vazio
    assert {"mode": "arena", "queue_id": 1750, "game_mode": "CHERRY", "map_id": 30} in arena
    aram = gameflow_info(_events("05-aram-desordem-morgana", "/lol-gameflow/v1/session")[0])
    assert aram == {"mode": "aram", "queue_id": 2400, "game_mode": "KIWI", "map_id": 12}


def test_projecao_da_arena_trio_e_id_negativo() -> None:
    sessions = [
        s for s in _events("04-arena-nautilus", "/lol-champ-select/v1/session") if s["myTeam"]
    ]
    seen_negative = False
    for s in sessions:
        cs = project_champ_select(s, received_at=NOW)
        assert cs is not None and cs["mode"] == "arena" and cs["queue_id"] == 1750
        assert len(cs["partners"]) == 2  # trio: so as cells VISIBLE
        assert cs["my_position"] is None
        assert cs["my_champion_id"] >= 0 and all(c >= 0 for c in cs["ally_champion_ids"])
        assert all(p["pick_intent_id"] >= 0 for p in cs["partners"])
        seen_negative |= any(m["championId"] == -3 for m in s["myTeam"])
    assert seen_negative
    last = project_champ_select(sessions[-1], received_at=NOW)
    assert last is not None
    assert {p["cell_id"] for p in last["partners"]} == {4, 5}


def test_projecao_do_aram_desordem() -> None:
    s = next(
        s
        for s in _events("05-aram-desordem-morgana", "/lol-champ-select/v1/session")
        if s["myTeam"]
    )
    gf = {"mode": "aram", "queue_id": 2400, "game_mode": "KIWI", "map_id": 12}
    cs = project_champ_select(s, received_at=NOW, gameflow=gf)
    assert cs is not None and (cs["mode"], cs["my_position"], cs["partners"]) == ("aram", None, [])


def test_gameflow_de_outra_fila_nao_vale() -> None:
    s = {"localPlayerCellId": 0, "queueId": 420, "myTeam": [], "theirTeam": [], "actions": []}
    gf = {"mode": "arena", "queue_id": 1750, "game_mode": "CHERRY", "map_id": 30}
    cs = project_champ_select(s, received_at=NOW, gameflow=gf)
    assert cs is not None and cs["mode"] == "rift"


def test_registry_toggle_por_modo(tmp_path: Path) -> None:
    settings = Settings()
    modes = settings.modes.model_copy(
        update={"aram": settings.modes.aram.model_copy(update={"runes": False})}
    )
    ctx = Context(settings=settings.model_copy(update={"modes": modes}), paths=Paths(tmp_path))
    reg = Registry(ctx)
    assert reg.active_in("runes", "rift") and reg.active_in("runes", None)
    assert not reg.active_in("runes", "aram")  # toggle do modo
    assert not reg.active_in("runes", "arena")  # fora da matriz
    assert reg.active_in("item_sets", "arena")
    desc = reg.describe("runes")["modes"]
    assert desc["aram"] == {"supported": True, "enabled": False}
    assert desc["arena"] == {"supported": False, "enabled": False}


# Fontes --------------------------------------------------------------------------------------


def _offline_static(handler: Callable[[httpx2.Request], httpx2.Response]) -> Any:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return client, StaticDataLoader(client, FIXTURES / "matchup" / "static")


@pytest.mark.asyncio
async def test_lolalytics_aram_sem_rota() -> None:
    seen: list[httpx2.Request] = []
    body = (MODES / "lolalytics" / "aram_build_full_morgana_16.24.json").read_bytes()

    def handler(r: httpx2.Request) -> httpx2.Response:
        seen.append(r)
        return httpx2.Response(200, content=body) if "mega" in r.url.path else httpx2.Response(404)

    client, static = _offline_static(handler)
    async with client:
        p = LolalyticsProvider(client, static, mode="aram")
        b = await p.get_build(25, None, "emerald_plus", "16.24")
    params = seen[-1].url.params
    assert (params["queue"], params["lane"], params["c"]) == ("aram", "all", "morgana")
    assert (b.mode, b.position, b.spells) == ("aram", None, [4, 32])
    assert b.stats.games == 6314


@pytest.mark.asyncio
async def test_opgg_aram_posicao_none() -> None:
    text = (MODES / "opgg_mcp" / "aram_champion_analysis_morgana.txt").read_text(encoding="utf-8")
    calls: list[dict[str, Any]] = []

    async def call(name: str, args: dict[str, Any]) -> str:
        calls.append(args)
        return text

    client, static = _offline_static(lambda r: httpx2.Response(404))
    async with client:
        b = await OpggMcpProvider(static, call, mode="aram").get_build(
            25, None, "emerald_plus", "16.24"
        )
    assert calls[0]["game_mode"] == "aram"
    assert (b.mode, b.position, b.spells, b.skill_order) == ("aram", None, [4, 32], [])
    assert b.stats.games == 100945


def test_tier_list_da_arena_pelo_estado_qwik() -> None:
    html = (MODES / "lolalytics" / "tierlist_arena_qwik_16.24.html").read_text(encoding="utf-8")
    rows = parse_tierlist_html(html)
    assert [r.champion_id for r in rows[:3]] == [876, 888, 902]  # Lillia, Renata, Milio
    assert rows[0].win_rate == pytest.approx(0.5984) and rows[0].games == 12019
    with pytest.raises(ProviderError):
        parse_tierlist_html("<html></html>")


def test_arena_full_duplas_augments_e_itens() -> None:
    raw = json.loads((MODES / "lolalytics" / "arena_full_nautilus_16.24.json").read_text())
    a = parse_arena_full(raw, 111, "16.24", "emerald_plus")
    assert (a.games, a.win_rate) == (10910, pytest.approx(0.5093))
    assert a.duos[0].win_rate >= a.duos[-1].win_rate
    assert 901 in {d.champion_id for d in a.duos}
    assert all(x.augment_id > 0 for x in a.augments)
    assert a.items.start == [223111] and a.items.core == [223111, 223084, 223068]
    assert a.items.prismatic == [447109, 447122, 443061]


@pytest.mark.asyncio
async def test_arena_data_cache_e_falha_vira_indisponivel() -> None:
    html = (MODES / "lolalytics" / "tierlist_arena_qwik_16.24.html").read_text(encoding="utf-8")
    hits: list[str] = []

    def handler(r: httpx2.Request) -> httpx2.Response:
        hits.append(str(r.url))
        if r.url.host == "lolalytics.com":
            return httpx2.Response(200, text=html)
        return httpx2.Response(500)

    client, static = _offline_static(handler)
    async with client:
        data = ArenaData(LolalyticsArena(client, static), FakeClock())
        assert (await data.tier_list("16.24"))[0].champion_id == 876
        await data.tier_list("16.24")
        assert sum("tierlist" in h for h in hits) == 1
        with pytest.raises(ProviderUnavailable):
            await data.champion(111, "16.24", "emerald_plus")
        with pytest.raises(ProviderUnavailable):
            await data.champion(-3, "16.24", "emerald_plus")
        mega = [h for h in hits if "arena-full" in h]
        assert len(mega) == 1 and "c=nautilus" in mega[0] and "queue" not in mega[0]


# Regras da Arena -----------------------------------------------------------------------------


ROWS = [
    ArenaTierRow(champion_id=c, win_rate=wr, games=g)
    for c, wr, g in [(876, 0.598, 12019), (888, 0.595, 8660), (902, 0.584, 9807), (14, 0.58, 50)]
]


def test_bans_pela_maior_taxa_sem_indisponiveis_nem_boas_duplas() -> None:
    allowed = frozenset({876, 888, 902, 14})
    got = rank_bans(ROWS, allowed, frozenset({888}), avoid={876})
    assert [r.champion_id for r in got] == [902]  # 14 fica de fora: amostra pequena
    assert "top 3 na Arena" in (got[0].reason or "")
    # Se o filtro de sinergia esvaziar a lista, ele e ignorado.
    assert [r.champion_id for r in rank_bans(ROWS[:1], allowed, frozenset(), {876})] == [876]


def test_picks_pela_dupla_do_parceiro() -> None:
    duos = [
        ArenaDuo(champion_id=81, win_rate=0.58, games=164),
        ArenaDuo(champion_id=901, win_rate=0.56, games=133),
        ArenaDuo(champion_id=106, win_rate=0.60, games=10),  # amostra pequena
    ]
    got = rank_picks(ROWS, frozenset({81, 901, 106}), frozenset({901}), ChampionPool(), duos)
    assert [r.champion_id for r in got] == [81]
    assert "duo" in (got[0].reason or "")
    assert avoid_for_synergy([duos]) == {81, 901}


# Build de ARAM -------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_build_de_aram_item_set_no_mapa_12_sem_teleporte(tmp_path: Path) -> None:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    build = make_build(25, None).model_copy(update={"spells": [4, 12]})
    parts = dict(
        await Builds(ctx, None, None).proposals(build, ["runes", "spells", "items"], "feature")
    )
    assert set(parts) == {"runes", "items"}  # Teleporte nao existe no ARAM
    items = parts["items"].params
    assert (items["map_id"], items["position"]) == (12, "aram")
    with pytest.raises(ProviderUnavailable):
        await Builds(ctx, None, None).get(-3)
