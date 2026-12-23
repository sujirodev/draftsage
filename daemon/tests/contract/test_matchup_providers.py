# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Adaptadores de matchup contra as fixtures reais de 2026-12-22 (spec 05 CA-M01, CA-M02,
CA-M04, CA-M05)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx2
import pytest
from pydantic import ValidationError

from draftsage.builds.lolalytics_matchup import (
    LolalyticsMatchupProvider,
    build_params,
    parse_matchup,
)
from draftsage.builds.matchup_chain import finalize
from draftsage.builds.mobalytics_matchup import MobalyticsMatchupProvider, parse_build
from draftsage.builds.opgg_matchup import TOOL, OpggMatchupProvider, parse_guide
from draftsage.builds.provider import NoBuildData, ProviderError
from draftsage.builds.static_data import StaticData, StaticDataLoader
from draftsage.config.settings import Settings
from tests.contract.conftest import FIXTURES

MATCHUP = FIXTURES / "matchup"
PATCH = "16.24"
S = Settings()
YASUO, MORDE = 157, 82
PICK_PAGE = [8008, 9101, 9104, 8299, 8451, 8473, 5005, 5008, 5001]
WIN_PAGE = [8008, 9111, 9103, 8017, 8401, 8473, 5005, 5008, 5013]


def load(rel: str) -> Any:
    return json.loads((MATCHUP / rel).read_text(encoding="utf-8"))


def static_loader(client: httpx2.AsyncClient) -> StaticDataLoader:
    # Le direto da copia em disco (campeoes completos e categoria "Boots" dos itens).
    return StaticDataLoader(client, MATCHUP / "static")


@pytest.fixture(scope="module")
def static() -> StaticData:
    files = ("champion-summary", "perkstyles", "summoner-spells", "items")
    return StaticData.from_raw(PATCH, {n: load(f"static/{PATCH}/{n}.json") for n in files})


def offline() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(lambda r: httpx2.Response(404)))


def lola(static: StaticData, name: str, position: Any = "top", vs: int = MORDE) -> Any:
    return parse_matchup(
        load(f"lolalytics/{name}"),
        static,
        champion_id=YASUO,
        vs_champion_id=vs,
        position=position,
        tier="emerald_plus",
        patch=PATCH,
    )


# --- Lolalytics --------------------------------------------------------------------------------


def test_lolalytics_startset_com_pedaco_vazio(static: StaticData) -> None:
    # Caso real (Caitlyn vs Kai'Sa, 2026-12-22): startSet com "_" sobrando derrubava o parse.
    payload = load("lolalytics/yasuo_top_vs_mordekaiser_top.json")
    extra = [["1055_2003_", 51.0, 60.0, 900], ["", 50.0, 1.0, 5]]
    payload["startSet"] = extra + payload["startSet"]
    raw = parse_matchup(
        payload,
        static,
        champion_id=YASUO,
        vs_champion_id=MORDE,
        position="top",
        tier="emerald_plus",
        patch=PATCH,
    )
    start = raw.arsenal.start
    assert start is not None
    todos = [start.item_ids] + [a.item_ids for a in start.alternatives]
    assert [1055, 2003] in todos
    assert all(todos)


def test_ca_m01_lolalytics_yasuo_top_vs_mordekaiser(static: StaticData) -> None:
    raw = lola(static, "yasuo_top_vs_mordekaiser_top.json")
    d = finalize(raw, S.matchup, S.builds.min_games)
    assert d.source == "lolalytics" and d.scope == "matchup"
    assert (d.summary.win_rate, d.summary.games) == (0.4945, 1464)
    assert d.low_sample is False
    a = d.arsenal
    assert a is not None and a.start is not None and a.boots is not None
    assert a.start.item_ids == [1086, 2003, 2003] and a.start.games == 1214
    assert a.start.win_rate == 0.4951
    assert a.start.alternatives[0].item_ids == [1055, 2003]
    assert (a.boots.item_id, a.boots.slot, a.boots.games, a.boots.win_rate) == (
        3006,
        2,
        1345,
        0.4959,
    )
    assert [b.item_id for b in a.boots.alternatives][:1] == [3111]
    assert [c.item_id for c in a.core_order] == [3153, 6673, 3031, 6333, 3026]
    first = a.core_order[0]
    assert (first.win_rate, first.games, first.pick_rate) == (0.4769, 757, 0.5171)
    assert first.alternatives[0].item_id == 6673  # maior WR ajustada no slot 1
    assert [c.low_sample for c in a.core_order] == [False, False, False, False, True]
    assert all(len(c.alternatives) <= S.matchup.max_alternatives for c in a.core_order)
    assert [x.item_id for x in a.situational] == [3036]  # 3072 tem 7 jogos: some
    opts = {o.id: o for o in d.runes_options}
    assert opts["lolalytics:pick"].perk_ids == PICK_PAGE
    assert opts["lolalytics:win"].perk_ids == WIN_PAGE
    for o in opts.values():
        assert (o.basis, o.games, o.win_rate) == ("keystone", 1354, 0.4963)
        assert (o.primary_style_id, o.sub_style_id) == (8000, 8400)
    assert opts["lolalytics:pick"].perks[0].model_dump() == {
        "perk_id": 8008,
        "win_rate": 0.496,
        "games": 1354,
    }


@pytest.mark.parametrize(
    ("name", "position", "games"),
    [
        ("yasuo_middle_vs_mordekaiser_middle.json", "middle", 264),
        ("jinx_bottom_vs_caitlyn_bottom.json", "bottom", 17905),
        ("thresh_support_vs_nautilus_support.json", "utility", 18515),
    ],
)
def test_lolalytics_outras_rotas(static: StaticData, name: str, position: str, games: int) -> None:
    d = lola(static, name, position)
    assert d.summary.games == games
    assert d.arsenal is not None and len(d.arsenal.core_order) >= 3
    assert d.runes_options and all(len(o.perk_ids) == 9 for o in d.runes_options)


def test_ca_m02_lane_all_recusado(static: StaticData) -> None:
    with pytest.raises(ValueError, match="rota invalida"):
        build_params("yasuo", "all", "mordekaiser", "emerald_plus", PATCH)
    with pytest.raises(NoBuildData):  # injetado: header.lane = middle != top
        lola(static, "yasuo_all_vs_mordekaiser_all.json")


@pytest.mark.asyncio
async def test_ca_m02_status404_e_invalid_end_point() -> None:
    bodies = {
        "status404": (MATCHUP / "lolalytics/sem_dados_status404.json").read_bytes(),
        "invalid": (MATCHUP / "lolalytics/invalid_end_point.txt").read_bytes(),
        "a1_vs": json.dumps(load("lolalytics/build_full_vs_param_404.json")["body"]).encode(),
    }
    seen: list[httpx2.Request] = []
    current = {"body": b""}

    def handler(r: httpx2.Request) -> httpx2.Response:
        seen.append(r)
        return httpx2.Response(200, content=current["body"])

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as c:
        p = LolalyticsMatchupProvider(c, static_loader(c))
        for name in ("status404", "a1_vs"):
            current["body"] = bodies[name]
            with pytest.raises(NoBuildData):
                await p.get_matchup(YASUO, "utility", MORDE, "emerald_plus", PATCH)
        current["body"] = bodies["invalid"]
        with pytest.raises(ProviderError) as e:
            await p.get_matchup(YASUO, "top", MORDE, "emerald_plus", PATCH)
        assert e.value.trip is True and not isinstance(e.value, NoBuildData)
    url = seen[0].url
    assert url.host == "a3.lolalytics.com"
    assert url.params["lane"] == url.params["vslane"] == "support"
    assert (url.params["c"], url.params["vs"]) == ("yasuo", "mordekaiser")
    assert "region" not in url.params


def test_aj11_lolalytics_sem_summary_e_sem_dados(static: StaticData) -> None:
    # Resposta real de Thresh top vs Yasuo (n=8): header presente e sem summary.
    payload = load("lolalytics/thresh_top_vs_yasuo_top_sem_summary.json")
    assert "summary" not in payload and payload["header"]["n"] == 8
    with pytest.raises(NoBuildData):
        parse_matchup(
            payload,
            static,
            champion_id=412,
            vs_champion_id=YASUO,
            position="top",
            tier="emerald_plus",
            patch=PATCH,
        )


def test_lolalytics_formato_mudou_falha_validacao(static: StaticData) -> None:
    # Outro campo obrigatorio faltando continua sendo formato quebrado (abre o breaker).
    payload = load("lolalytics/yasuo_top_vs_mordekaiser_top.json")
    del payload["header"]["wr"]
    with pytest.raises(ValidationError):
        parse_matchup(
            payload,
            static,
            champion_id=YASUO,
            vs_champion_id=MORDE,
            position="top",
            tier="emerald_plus",
            patch=PATCH,
        )


# --- OP.GG MCP -------------------------------------------------------------------------------


def guide() -> Any:
    return load("opgg_mcp/lane_matchup_guide_yasuo_vs_mordekaiser_top.json")


def test_ca_m04_opgg_paginas_completas() -> None:
    d = parse_guide(guide(), champion_id=YASUO, vs_champion_id=MORDE, position="top", patch=PATCH)
    first = d.runes_options[0]
    assert first.id == "opgg_mcp:0"
    assert first.perk_ids == [8008, 9101, 9104, 8299, 8444, 8451, 5005, 5008, 5001]
    assert first.games == 241 and first.win_rate == pytest.approx(104 / 241, abs=1e-4)
    assert first.basis == "page" and first.source == "opgg_mcp"
    assert len(d.runes_options) == 15
    # Nada de data.summary (277583 partidas do Yasuo em geral): resumo = soma das paginas.
    assert d.summary.games == 638 + 22 + 20 + 10 + 4
    assert d.tier == "all"
    a = d.arsenal
    assert a is not None and a.boots is not None and a.start is not None
    assert a.start.item_ids == [1086, 2003, 2003]
    assert (a.boots.item_id, a.boots.games, a.boots.slot) == (3006, 566, None)
    assert [c.item_id for c in a.core_order] == [3153, 6673, 3031, 6333, 3026]
    assert [x.item_id for x in a.situational] == [3036]


def test_v_m4_single_items_depth_bate_com_core_items() -> None:
    d = parse_guide(guide(), champion_id=YASUO, vs_champion_id=MORDE, position="top", patch=PATCH)
    assert d.arsenal is not None
    core_trio = guide()["data"]["core_items"][0]["ids"]
    assert [c.item_id for c in d.arsenal.core_order[:3]] == core_trio


@pytest.mark.asyncio
async def test_opgg_provider_args_e_posicao() -> None:
    calls: list[dict[str, Any]] = []
    text = json.dumps(guide())

    async def caller(name: str, args: dict[str, Any]) -> str:
        calls.append({"name": name, **args})
        return text

    async with offline() as c:
        p = OpggMatchupProvider(static_loader(c), caller)
        d = await p.get_matchup(YASUO, "top", MORDE, "emerald_plus", PATCH)
        assert d.source == "opgg_mcp"
        assert calls[0]["name"] == TOOL
        assert (calls[0]["my_champion"], calls[0]["opponent_champion"]) == ("YASUO", "MORDEKAISER")
        assert calls[0]["position"] == "top"
        with pytest.raises(NoBuildData):  # pediu mid, veio top
            await p.get_matchup(YASUO, "middle", MORDE, "emerald_plus", PATCH)


# --- Mobalytics ------------------------------------------------------------------------------


def test_ca_m05_mobalytics(static: StaticData) -> None:
    d = parse_build(
        load("mobalytics/build_matchup_yasuo_vs_mordekaiser_top.json"),
        static,
        champion_id=YASUO,
        vs_champion_id=MORDE,
        position="top",
        tier="emerald_plus",
        patch=PATCH,
    )
    assert len(d.runes_options) == 1
    o = d.runes_options[0]
    assert o.win_rate == pytest.approx(195 / 401, abs=1e-4) and o.games == 401
    assert o.basis == "page"
    a = d.arsenal
    assert a is not None and a.boots is not None
    assert (a.boots.item_id, a.boots.slot, a.boots.win_rate) == (3006, 2, None)
    assert [c.item_id for c in a.core_order][:2] == [3153, 6673]
    assert all(c.win_rate is None and c.games is None for c in a.core_order)
    assert [x.item_id for x in a.situational][:2] == [3036, 3033]


def test_mobalytics_build_geral_nao_serve(static: StaticData) -> None:
    payload = load("mobalytics/build_matchup_yasuo_vs_mordekaiser_top.json")
    payload["data"]["lol"]["champion"]["build"]["type"] = "MOST_POPULAR"
    with pytest.raises(NoBuildData):
        parse_build(
            payload,
            static,
            champion_id=YASUO,
            vs_champion_id=MORDE,
            position="top",
            tier="emerald_plus",
            patch=PATCH,
        )


@pytest.mark.asyncio
async def test_mobalytics_provider_envia_vs_slug() -> None:
    bodies: list[Any] = []
    content = (MATCHUP / "mobalytics/build_matchup_yasuo_vs_mordekaiser_top.json").read_bytes()

    def handler(r: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(r.content))
        return httpx2.Response(200, content=content)

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as c:
        p = MobalyticsMatchupProvider(c, static_loader(c))
        d = await p.get_matchup(YASUO, "top", MORDE, "emerald_plus", PATCH)
    assert d.source == "mobalytics"
    v = bodies[0]["variables"]
    assert (v["slug"], v["vs"], v["role"], v["rank"]) == (
        "yasuo",
        "mordekaiser",
        "TOP",
        "EmeraldPlus",
    )
    assert "vsChampionSlug: $vs" in bodies[0]["query"]


def test_static_boots_da_categoria(static: StaticData) -> None:
    assert {3006, 3111, 3047, 3009, 1001} <= static.boots
    assert 3153 not in static.boots


def test_fixture_static_tem_fonte() -> None:
    assert Path(MATCHUP / "static/_source.json").exists()
