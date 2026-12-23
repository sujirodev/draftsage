# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Cadeia de matchup (CA-M06, CA-M07), ordenacao (6.4) e priors de rota (6.1)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import pytest_asyncio

from draftsage.builds.matchup_cache import MatchupCache
from draftsage.builds.matchup_chain import MatchupChain, finalize, wr_adj
from draftsage.builds.matchup_models import (
    Arsenal,
    CoreSlot,
    ItemStat,
    MatchupData,
    RuneOption,
    Stat,
)
from draftsage.builds.models import BuildModel, BuildStats, Items, Position, Runes
from draftsage.builds.provider import NoBuildData, ProviderError, ProviderUnavailable
from draftsage.builds.static_data import StaticDataLoader
from draftsage.config.settings import Settings
from draftsage.core.clock import FakeClock
from draftsage.matchup.lane_priors import LanePriors
from draftsage.storage.db import Database

pytestmark = pytest.mark.asyncio

MATCHUP = Path(__file__).resolve().parents[1] / "fixtures" / "matchup"
PATCH = "16.24"
PAGE_A = [8008, 9101, 9104, 8299, 8451, 8473, 5005, 5008, 5001]
PAGE_B = [8008, 9101, 9104, 8299, 8444, 8451, 5005, 5008, 5001]
PAGE_C = [8010, 9101, 9104, 8299, 8429, 8451, 5005, 5008, 5001]


def option(oid: str, perks: list[int], wr: float, games: int, source: str) -> RuneOption:
    return RuneOption(
        id=oid,
        label=oid,
        primary_style_id=8000,
        sub_style_id=8400,
        perk_ids=perks,
        win_rate=wr,
        games=games,
        basis="page" if source == "opgg_mcp" else "keystone",
        source=source,
    )


def data(source: str, runes: list[RuneOption] | None = None) -> MatchupData:
    return MatchupData(
        champion_id=157,
        vs_champion_id=82,
        position="top",
        source=source,
        patch=PATCH,
        tier="emerald_plus",
        summary=Stat(win_rate=0.5, games=1000),
        runes_options=runes or [option(f"{source}:0", PAGE_A, 0.5, 900, source)],
        arsenal=Arsenal(source=source, core_order=[CoreSlot(item_id=3153, slot=1)]),
    )


class FakeMatchup:
    def __init__(self, name: str, outcome: Any = None) -> None:
        self.name = name
        self.breaker_name = f"{name}_matchup"
        self.fixed_tier: str | None = "all" if name == "opgg_mcp" else None
        self.outcome = outcome
        self.calls = 0

    async def get_matchup(
        self, champion_id: int, position: Position, vs: int, tier: str, patch: str
    ) -> MatchupData:
        self.calls += 1
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome or data(self.name)


def general_build() -> BuildModel:
    return BuildModel(
        champion_id=157,
        position="top",
        patch=PATCH,
        tier="emerald_plus",
        runes=Runes(primary_style_id=8000, sub_style_id=8400, perk_ids=PAGE_A),
        spells=[4, 14],
        items=Items(start=[1055], core=[3153, 3006, 6673], situational=[3031]),
        skill_order=["Q"],
        stats=BuildStats(games=5000, win_rate=0.51),
        source="opgg_mcp",
    )


@pytest_asyncio.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    d = Database(tmp_path / "state.db")
    await d.open()
    yield d
    await d.close()


def make_chain(
    providers: list[FakeMatchup],
    clock: FakeClock,
    db: Database | None = None,
    general: Any = None,
    settings: Settings | None = None,
) -> MatchupChain:
    s = settings or Settings()
    return MatchupChain(
        providers,
        MatchupCache(db, clock, s.matchup.cache_ttl_h),
        clock,
        lambda: s,
        general=general,
    )


async def test_ca_m06_breaker_aberto_cai_para_opgg() -> None:
    clock = FakeClock()
    lola = FakeMatchup("lolalytics", ProviderError("fora", trip=True))
    opgg, moba = FakeMatchup("opgg_mcp"), FakeMatchup("mobalytics")
    chain = make_chain([lola, opgg, moba], clock)
    d = await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert d.source == "opgg_mcp" and d.tier == "all"
    assert chain.health()["lolalytics_matchup"] == "open"
    await chain.get(157, "top", 64, "emerald_plus", PATCH)
    assert lola.calls == 1  # aberto: nem tenta
    assert moba.calls == 0


async def test_ca_m06_todas_falham_cai_para_build_geral() -> None:
    clock = FakeClock()
    calls: list[tuple[int, str, str]] = []

    async def general(c: int, p: Position, t: str) -> BuildModel:
        calls.append((c, p, t))
        return general_build()

    providers = [
        FakeMatchup("lolalytics", NoBuildData("sem")),
        FakeMatchup("opgg_mcp", ProviderError("x")),
        FakeMatchup("mobalytics", TimeoutError()),
    ]
    chain = make_chain(providers, clock, general=general)
    d = await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert d.scope == "general" and calls == [(157, "top", "emerald_plus")]
    assert d.runes_options[0].basis == "page" and d.runes_options[0].perk_ids == PAGE_A
    assert d.arsenal is not None
    assert [c.item_id for c in d.arsenal.core_order] == [3153, 3006, 6673]  # sem static: bota
    assert all(c.win_rate is None for c in d.arsenal.core_order)
    assert chain.health()["lolalytics_matchup"] == "closed"  # NoBuildData nao abre


async def test_ca_m06_tudo_falha_levanta_provider_unavailable() -> None:
    async def general(c: int, p: Position, t: str) -> BuildModel:
        raise ProviderUnavailable("nada")

    chain = make_chain(
        [FakeMatchup("lolalytics", ProviderError("x"))], FakeClock(), general=general
    )
    with pytest.raises(ProviderUnavailable):
        await chain.get(157, "top", 82, "emerald_plus", PATCH)


async def test_ca_m07_cache_ttl_e_sqlite(db: Database) -> None:
    clock = FakeClock()
    lola = FakeMatchup("lolalytics")
    s = Settings()
    s = s.model_copy(
        update={"matchup": s.matchup.model_copy(update={"complement_runes_opgg": False})}
    )
    chain = make_chain([lola], clock, db, settings=s)
    await chain.get(157, "top", 82, "emerald_plus", PATCH)
    await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert lola.calls == 1
    fresh = make_chain([lola], clock, db, settings=s)  # memoria vazia, le do SQLite
    await fresh.get(157, "top", 82, "emerald_plus", PATCH)
    assert lola.calls == 1
    await clock.advance(12 * 3600 + 1)
    await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert lola.calls == 2
    await chain.get(157, "top", 82, "diamond_plus", PATCH)  # tier faz parte da chave
    assert lola.calls == 3


async def test_cache_negativo_em_memoria() -> None:
    clock = FakeClock()
    lola = FakeMatchup("lolalytics", NoBuildData("sem"))
    chain = make_chain([lola], clock)
    for _ in range(3):
        with pytest.raises(ProviderUnavailable):
            await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert lola.calls == 1
    await clock.advance(30 * 60 + 1)
    with pytest.raises(ProviderUnavailable):
        await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert lola.calls == 2


async def test_complemento_de_runas_da_opgg() -> None:
    opgg_data = data(
        "opgg_mcp",
        [
            option("opgg_mcp:0", PAGE_B, 0.6, 300, "opgg_mcp"),
            option("opgg_mcp:1", PAGE_A, 0.7, 400, "opgg_mcp"),  # repetida: fica a da primaria
            option("opgg_mcp:2", PAGE_C, 0.9, 10, "opgg_mcp"),  # amostra pequena: fora
        ],
    )
    chain = make_chain([FakeMatchup("lolalytics"), FakeMatchup("opgg_mcp", opgg_data)], FakeClock())
    d = await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert d.source == "lolalytics"
    assert [o.id for o in d.runes_options] == ["opgg_mcp:0", "lolalytics:0"]


async def test_complemento_falho_nao_derruba() -> None:
    chain = make_chain(
        [FakeMatchup("lolalytics"), FakeMatchup("opgg_mcp", ProviderError("x"))], FakeClock()
    )
    d = await chain.get(157, "top", 82, "emerald_plus", PATCH)
    assert [o.id for o in d.runes_options] == ["lolalytics:0"]


async def test_finalize_ordena_por_wr_ajustada_e_corta() -> None:
    s = Settings().matchup
    runes = [
        option("a", PAGE_A, 0.80, 10, "opgg_mcp"),  # WR alta, amostra pequena: vai pro fim
        option("b", PAGE_B, 0.55, 400, "opgg_mcp"),
        option("c", PAGE_C, 0.60, 60, "opgg_mcp"),
        option("d", PAGE_A, 0.52, 2000, "opgg_mcp"),
        option("e", PAGE_B, 0.40, 500, "opgg_mcp"),
    ]
    alts = [ItemStat(item_id=i, win_rate=w, games=g) for i, w, g in [(1, 0.9, 5), (2, 0.55, 300)]]
    alts += [
        ItemStat(item_id=3, win_rate=0.6, games=100),
        ItemStat(item_id=4, win_rate=0.5, games=900),
    ]
    d = data("opgg_mcp", runes).model_copy(
        update={
            "arsenal": Arsenal(
                source="opgg_mcp",
                core_order=[CoreSlot(item_id=9, slot=1, games=20, alternatives=alts)],
                situational=[ItemStat(item_id=7, games=3), ItemStat(item_id=8)],
            ),
            "summary": Stat(win_rate=0.5, games=150),
        }
    )
    f = finalize(d, s, min_games=200)
    assert [o.id for o in f.runes_options] == ["b", "c", "d", "e"]  # max_rune_options = 4
    assert f.low_sample is True
    assert f.arsenal is not None
    slot = f.arsenal.core_order[0]
    assert slot.low_sample is True
    assert [a.item_id for a in slot.alternatives] == [3, 2, 4]  # 0.55 > 0.5375 > 0.5
    assert [x.item_id for x in f.arsenal.situational] == [8]  # sem games: fica
    assert wr_adj(0.6, 100, 0.5, 100) == pytest.approx(0.55)
    assert wr_adj(None, None, 0.48, 100) == 0.48


# --- priors de rota --------------------------------------------------------------------------


def fixture_text(rel: str) -> str:
    return (MATCHUP / rel).read_text(encoding="utf-8")


class PriorWeb:
    def __init__(self) -> None:
        self.hosts: list[str] = []

    def __call__(self, r: httpx2.Request) -> httpx2.Response:
        self.hosts.append(r.url.host)
        if r.url.host == "a1.lolalytics.com":
            slug = r.url.params["c"]
            f = MATCHUP / f"lolalytics/16.24/{slug}_nav.json"
            return httpx2.Response(200, content=f.read_bytes() if f.exists() else b'{"status":404}')
        if r.url.host == "cdn.merakianalytics.com":
            return httpx2.Response(200, text=fixture_text("meraki/championrates_reduced.json"))
        return httpx2.Response(404)


async def test_priors_opgg_uma_chamada_por_patch_e_fallbacks(db: Database) -> None:
    clock = FakeClock()
    calls: list[str] = []
    lane_meta = fixture_text("opgg_mcp/16.24/lane_meta_all.txt")

    async def caller(name: str, args: dict[str, Any]) -> str:
        calls.append(name)
        return lane_meta

    web = PriorWeb()
    s = Settings()
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(web)) as client:
        static = StaticDataLoader(client, MATCHUP / "static")
        priors = LanePriors(static, clock, lambda: s, db=db, call_tool=caller, client=client)
        got = await priors.get(PATCH, [157, 82, 64])
        assert got[82]["top"] == 0.91
        await priors.get(PATCH, [103])
        assert calls == ["lol_list_lane_meta_champions"]
        assert web.hosts == []

        # Campeao fora da lista da OP.GG: Lolalytics nav.lanes, depois Meraki.
        no_opgg = LanePriors(static, clock, lambda: s, db=None, call_tool=None, client=client)
        got = await no_opgg.get(PATCH, [157, 92])
        assert got[157]["middle"] == pytest.approx(0.601)
        assert got[157]["utility"] == pytest.approx(0.004)
        assert sum(got[92].values()) == pytest.approx(1.0)  # Riven so no Meraki
        assert web.hosts.count("a1.lolalytics.com") == 2
        assert web.hosts.count("cdn.merakianalytics.com") == 1

        # Outro processo: le do SQLite, sem chamar a OP.GG de novo.
        again = LanePriors(static, clock, lambda: s, db=db, call_tool=caller, client=None)
        assert (await again.get(PATCH, [82]))[82]["top"] == 0.91
        assert calls == ["lol_list_lane_meta_champions"]


async def test_priors_sem_fontes_nao_faz_requisicao() -> None:
    calls: list[str] = []

    async def caller(name: str, args: dict[str, Any]) -> str:
        calls.append(name)
        return ""

    web = PriorWeb()
    s = Settings()
    for name in ("lolalytics", "opgg_mcp", "mobalytics"):
        setattr(s.matchup.sources, name, False)
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(web)) as client:
        static = StaticDataLoader(client, MATCHUP / "static")
        priors = LanePriors(static, FakeClock(), lambda: s, call_tool=caller, client=client)
        assert await priors.get(PATCH, [157, 92]) == {}
    assert calls == []
    assert web.hosts == []


async def test_priors_falha_da_opgg_nao_repete_na_mesma_janela() -> None:
    clock = FakeClock()
    calls = 0

    async def caller(name: str, args: dict[str, Any]) -> str:
        nonlocal calls
        calls += 1
        raise ProviderError("fora")

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda r: httpx2.Response(404))
    ) as c:
        static = StaticDataLoader(c, MATCHUP / "static")
        priors = LanePriors(static, clock, Settings, call_tool=caller)
        assert await priors.get(PATCH, [82]) == {}
        assert await priors.get(PATCH, [82]) == {}
        assert calls == 1


async def test_lane_stats_da_opgg_e_cache_sem_rede(db: Database) -> None:
    """AJ-02: estatisticas por rota da mesma lane meta; sem rede, a ultima gravada (outro patch)."""
    lane_meta = fixture_text("opgg_mcp/16.24/lane_meta_all.txt")

    async def caller(name: str, args: dict[str, Any]) -> str:
        return lane_meta

    async def offline(name: str, args: dict[str, Any]) -> str:
        raise ProviderError("fora")

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda r: httpx2.Response(404))
    ) as c:
        static = StaticDataLoader(c, MATCHUP / "static")
        priors = LanePriors(static, FakeClock(), Settings, db=db, call_tool=caller)
        top = await priors.lane_stats(PATCH, "top")
        malphite = next(s for s in top if s["champion_id"] == 54)
        assert (malphite["games"], malphite["win_rate"], malphite["role_rate"]) == (
            147689,
            0.51,
            0.8,
        )
        assert (await priors.table(PATCH))[82]["top"] == 0.91

        cold = LanePriors(static, FakeClock(), Settings, db=db, call_tool=offline)
        assert await cold.lane_stats("16.25", "top") == top
        no_db = LanePriors(static, FakeClock(), Settings, call_tool=offline)
        assert await no_db.lane_stats("16.25", "top") == []
