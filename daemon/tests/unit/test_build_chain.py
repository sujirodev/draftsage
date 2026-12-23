# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from pydantic import ValidationError

from draftsage.builds.breaker import CircuitBreaker
from draftsage.builds.cache import BuildCache, CacheKey
from draftsage.builds.chain import BuildChain
from draftsage.builds.models import BuildModel, BuildStats, Items, Position, Runes
from draftsage.builds.provider import NoBuildData, ProviderError, ProviderUnavailable
from draftsage.core.clock import FakeClock
from draftsage.storage.db import Database


def make_build(source: str, games: int = 5000, patch: str = "16.24") -> BuildModel:
    return BuildModel(
        champion_id=103,
        position="middle",
        patch=patch,
        tier="emerald_plus",
        runes=Runes(
            primary_style_id=8100,
            sub_style_id=8200,
            perk_ids=[8112, 8139, 8140, 8106, 8226, 8210, 5005, 5008, 5001],
        ),
        spells=[4, 14],
        items=Items(start=[1056], core=[3118, 3020, 4645]),
        skill_order=["Q", "W", "E"],
        stats=BuildStats(games=games, win_rate=0.52),
        source=source,
    )


class FakeProvider:
    def __init__(
        self, name: str, outcome: Any = None, supports_patch: bool = True, games: int = 5000
    ) -> None:
        self.name = name
        self.supports_patch = supports_patch
        self.outcome = outcome
        self.games = games
        self.games_by_patch: dict[str, int] = {}
        self.calls: list[str] = []

    async def get_build(
        self,
        champion_id: int,
        position: Position,
        tier: str,
        patch: str,
        vs_champion_id: int | None = None,
    ) -> BuildModel:
        self.calls.append(patch)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        if self.outcome == "invalid":
            BuildModel.model_validate({"champion_id": 103})
        if self.outcome == "hang":
            await asyncio.Event().wait()
        return make_build(self.name, self.games_by_patch.get(patch, self.games), patch)


@pytest_asyncio.fixture
async def db(tmp_path: Path) -> AsyncIterator[Database]:
    d = Database(tmp_path / "state.db")
    await d.open()
    yield d
    await d.close()


def make_chain(
    providers: list[FakeProvider], clock: FakeClock, db: Database | None = None, **kw: Any
) -> BuildChain:
    opts: dict[str, Any] = {"min_games": 200, "timeout_s": 1.0, **kw}
    return BuildChain(providers, BuildCache(db, clock, ttl_h=12), clock, **opts)


def test_breaker_cycle() -> None:
    clock = FakeClock()
    b = CircuitBreaker(clock, threshold=2, open_s=10)
    b.record_failure()
    assert b.state == "closed"
    b.record_failure()
    assert b.state == "open" and not b.allow()
    clock._t += 10
    assert b.state == "half_open" and b.allow()
    b.record_failure()
    assert b.state == "open"
    clock._t += 10
    b.record_success()
    assert b.state == "closed"
    b.record_failure(trip=True)
    assert b.state == "open"


@pytest.mark.asyncio
async def test_invalid_payload_opens_breaker_and_falls_back(db: Database) -> None:
    """CA-13: payload invalido no OP.GG abre o breaker e a build vem do Lolalytics."""
    clock = FakeClock()
    opgg = FakeProvider("opgg_mcp", "invalid", supports_patch=False)
    lola = FakeProvider("lolalytics")
    chain = make_chain([opgg, lola], clock, db)
    b = await chain.get_build(103, "middle", "emerald_plus", "16.24")
    assert b.source == "lolalytics"
    assert b.fetched_at == clock.now()
    assert chain.health() == {"opgg_mcp": "open", "lolalytics": "closed"}
    b2 = await chain.get_build(103, "middle", "emerald_plus", "16.24")
    assert b2 == b
    assert len(opgg.calls) == 1 and len(lola.calls) == 1  # breaker aberto + cache


@pytest.mark.asyncio
async def test_failures_count_until_threshold() -> None:
    clock = FakeClock()
    bad = FakeProvider("opgg_mcp", ProviderError("rede"))
    chain = make_chain([bad], clock)
    for _ in range(3):
        with pytest.raises(ProviderUnavailable):
            await chain.get_build(103, "middle", "emerald_plus", "16.24")
    assert chain.health()["opgg_mcp"] == "open"
    with pytest.raises(ProviderUnavailable):
        await chain.get_build(103, "middle", "emerald_plus", "16.24")
    assert len(bad.calls) == 3


@pytest.mark.asyncio
async def test_no_data_does_not_trip_and_crash_is_isolated() -> None:
    clock = FakeClock()
    none = FakeProvider("opgg_mcp", NoBuildData("sem dados"))
    crash = FakeProvider("lolalytics", KeyError("bug"))
    ok = FakeProvider("mobalytics")
    chain = make_chain([none, crash, ok], clock)
    for _ in range(3):
        none.calls.clear()
        assert (await chain.get_build(103, "middle", "emerald_plus", "16.24")).source == (
            "mobalytics"
        )
    assert chain.health()["opgg_mcp"] == "closed"


@pytest.mark.asyncio
async def test_timeout_counts_as_failure() -> None:
    clock = FakeClock()
    slow = FakeProvider("opgg_mcp", "hang")
    ok = FakeProvider("lolalytics")
    chain = make_chain([slow, ok], clock, timeout_s=0.05)
    assert (await chain.get_build(103, "middle", "emerald_plus", "16.24")).source == "lolalytics"
    assert chain.breakers["opgg_mcp"]._failures == 1


@pytest.mark.asyncio
async def test_disabled_source_is_skipped() -> None:
    clock = FakeClock()
    opgg = FakeProvider("opgg_mcp")
    lola = FakeProvider("lolalytics")
    chain = make_chain([opgg, lola], clock, enabled=lambda n: n != "opgg_mcp")
    assert (await chain.get_build(103, "middle", "emerald_plus", "16.24")).source == "lolalytics"
    assert opgg.calls == []


@pytest.mark.asyncio
async def test_cache_ttl_and_sqlite_survives_restart(db: Database) -> None:
    clock = FakeClock()
    p = FakeProvider("lolalytics")
    chain = make_chain([p], clock, db)
    await chain.get_build(103, "middle", "emerald_plus", "16.24")
    fresh = make_chain([p], clock, db)  # memoria vazia, SQLite com a linha
    await fresh.get_build(103, "middle", "emerald_plus", "16.24")
    assert len(p.calls) == 1
    clock._t += 13 * 3600
    await fresh.get_build(103, "middle", "emerald_plus", "16.24")
    assert len(p.calls) == 2
    other = make_chain([p], clock, db)
    await other.get_build(103, "middle", "emerald_plus", "16.24")
    assert len(p.calls) == 2  # linha renovada no SQLite


@pytest.mark.asyncio
async def test_cache_lru_and_bad_row(db: Database) -> None:
    clock = FakeClock()
    cache = BuildCache(db, clock, ttl_h=1, max_items=1)
    k1 = CacheKey("x", "16.24", 1, "middle", "emerald_plus")
    k2 = CacheKey("x", "16.24", 2, "middle", "emerald_plus")
    b = make_build("x").model_copy(update={"fetched_at": clock.now()})
    await cache.put(k1, b)
    await cache.put(k2, b)
    assert await cache.get(k1) == b  # saiu da memoria, veio do SQLite
    await db.execute("UPDATE build_cache SET payload = '{}'")
    assert await BuildCache(db, clock, ttl_h=1).get(k2) is None
    clock._t += 7200
    assert await cache.get(k1) is None
    assert await BuildCache(None, clock, ttl_h=1).get(k1) is None


@pytest.mark.asyncio
async def test_low_sample_falls_back_to_previous_patch() -> None:
    clock = FakeClock()
    p = FakeProvider("lolalytics")
    p.games_by_patch = {"16.24": 50, "16.23": 9000}
    chain = make_chain([p], clock)
    b = await chain.get_build(103, "middle", "emerald_plus", "16.24", previous_patch="16.23")
    assert b.patch == "16.23" and not b.low_sample
    p.games_by_patch = {"16.24": 50, "16.23": 60}
    chain = make_chain([p], clock)
    b = await chain.get_build(103, "middle", "emerald_plus", "16.24", previous_patch="16.23")
    assert b.patch == "16.24" and b.low_sample


@pytest.mark.asyncio
async def test_low_sample_without_patch_support() -> None:
    clock = FakeClock()
    p = FakeProvider("opgg_mcp", supports_patch=False, games=10)
    chain = make_chain([p], clock)
    b = await chain.get_build(103, "middle", "emerald_plus", "16.24", previous_patch="16.23")
    assert b.low_sample and p.calls == ["16.24"]


@pytest.mark.asyncio
async def test_prefetch_warms_cache_and_swallows_misses() -> None:
    clock = FakeClock()
    p = FakeProvider("lolalytics")
    chain = make_chain([p], clock)
    await chain.prefetch([103, 7], "middle", "emerald_plus", "16.24")
    assert len(p.calls) == 2
    p.outcome = ProviderError("x")
    chain2 = make_chain([p], clock)
    await chain2.prefetch([103], "middle", "emerald_plus", "16.24")


def test_build_model_rules() -> None:
    with pytest.raises(ValidationError):
        make_build("x").model_validate({**make_build("x").model_dump(), "spells": [4]})
    with pytest.raises(ValidationError):
        Runes(primary_style_id=8100, sub_style_id=8100, perk_ids=[1] * 9)
