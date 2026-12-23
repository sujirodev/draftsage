# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Cadeia de matchup (spec 05 5.1): Lolalytics a3 -> OP.GG MCP -> Mobalytics -> build geral.

Breaker e cache por fonte; complemento de runas de pagina inteira pela OP.GG quando a primaria
e outra (ADR-M03); ordenacao por WR ajustada e cortes da fatia (secao 6.4) em `finalize`.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Sequence

from pydantic import ValidationError

from draftsage.builds.breaker import BreakerState, CircuitBreaker
from draftsage.builds.matchup_cache import MatchupCache, MatchupKey
from draftsage.builds.matchup_models import (
    Arsenal,
    BootsPick,
    CoreSlot,
    ItemStat,
    MatchupData,
    RuneOption,
    StartPick,
    Stat,
)
from draftsage.builds.matchup_provider import MatchupProvider
from draftsage.builds.models import BuildModel, Position
from draftsage.builds.provider import NoBuildData, ProviderError, ProviderUnavailable
from draftsage.builds.static_data import StaticDataLoader
from draftsage.config.settings import MatchupSettings, Settings
from draftsage.core.clock import Clock
from draftsage.obs.logging import get_logger

log = get_logger(__name__)

GeneralBuild = Callable[[int, Position, str], Awaitable[BuildModel]]
MAX_SITUATIONAL = 6
MAX_CORE = 5


def wr_adj(win_rate: float | None, games: int | None, base: float, k: float) -> float:
    """WR encolhida para a WR do confronto (so para ordenar; nao vai para o estado)."""
    if win_rate is None or not games:
        return base
    return (win_rate * games + k * base) / (games + k)


def _low(games: int | None, minimum: int) -> bool:
    return games is not None and games < minimum


def finalize(data: MatchupData, s: MatchupSettings, min_games: int) -> MatchupData:
    """Marca amostras pequenas, ordena por WR ajustada e corta as listas (RF-M08 a RF-M10)."""
    base = data.summary.win_rate if data.summary.win_rate is not None else 0.5
    k, low_min = s.shrink_k, s.min_games_option

    def order(stats: Sequence[Stat]) -> list[int]:
        idx = range(len(stats))
        return sorted(
            idx,
            key=lambda i: (
                _low(stats[i].games, low_min),
                -wr_adj(stats[i].win_rate, stats[i].games, base, k),
                -(stats[i].games or 0),
            ),
        )

    def alts[T: Stat](items: Sequence[T]) -> list[T]:
        return [items[i] for i in order(items)][: s.max_alternatives]

    runes = [
        r.model_copy(update={"low_sample": _low(r.games, low_min)}) for r in data.runes_options
    ]
    runes = [runes[i] for i in order(runes)][: s.max_rune_options]

    arsenal = data.arsenal
    if arsenal is not None:
        start = boots = None
        if arsenal.start is not None:
            start = arsenal.start.model_copy(
                update={"alternatives": alts(arsenal.start.alternatives)}
            )
        if arsenal.boots is not None:
            boots = arsenal.boots.model_copy(
                update={"alternatives": alts(arsenal.boots.alternatives)}
            )
        core = [
            c.model_copy(
                update={"alternatives": alts(c.alternatives), "low_sample": _low(c.games, low_min)}
            )
            for c in arsenal.core_order[:MAX_CORE]
        ]
        situational = [x for x in arsenal.situational if not _low(x.games, low_min)]
        arsenal = arsenal.model_copy(
            update={
                "start": start,
                "boots": boots,
                "core_order": core,
                "situational": situational[:MAX_SITUATIONAL],
            }
        )
    return data.model_copy(
        update={
            "low_sample": _low(data.summary.games, min_games),
            "runes_options": runes,
            "arsenal": arsenal,
        }
    )


def from_general(
    build: BuildModel, vs_champion_id: int, boots_ids: frozenset[int], position: Position
) -> MatchupData:
    """Build geral (sem adversario) no formato da fatia, com `scope: "general"` (RF-M11)."""
    boot_pos = next((i for i, x in enumerate(build.items.core) if x in boots_ids), None)
    boots = None
    if boot_pos is not None:
        boots = BootsPick(item_id=build.items.core[boot_pos], slot=boot_pos + 1)
    core_ids = [x for x in build.items.core if boots is None or x != boots.item_id]
    return MatchupData(
        champion_id=build.champion_id,
        vs_champion_id=vs_champion_id,
        position=build.position or position,
        scope="general",
        source=build.source,
        patch=build.patch,
        tier=build.tier,
        runes_options=[
            RuneOption(
                id=f"general:{build.source}",
                label="Build geral",
                basis="page",
                source=build.source,
                win_rate=build.stats.win_rate,
                games=build.stats.games,
                **build.runes.model_dump(),
            )
        ],
        arsenal=Arsenal(
            source=build.source,
            start=StartPick(item_ids=build.items.start) if build.items.start else None,
            boots=boots,
            core_order=[CoreSlot(item_id=x, slot=n) for n, x in enumerate(core_ids[:MAX_CORE], 1)],
            situational=[
                ItemStat(item_id=x)
                for x in build.items.situational
                if x not in core_ids and x not in boots_ids
            ],
        ),
        fetched_at=build.fetched_at,
    )


class MatchupChain:
    def __init__(
        self,
        providers: Sequence[MatchupProvider],
        cache: MatchupCache,
        clock: Clock,
        settings: Callable[[], Settings],
        *,
        general: GeneralBuild | None = None,
        static: StaticDataLoader | None = None,
    ) -> None:
        self._providers = list(providers)
        self._cache = cache
        self._clock = clock
        self._settings = settings
        self._general = general
        self._static = static
        self._negative: dict[MatchupKey, float] = {}
        self.breakers = {p.name: CircuitBreaker(clock) for p in self._providers}
        self.requests = 0  # chamadas de rede (sem cache), para o orcamento RNF-M02

    def health(self) -> dict[str, BreakerState]:
        return {p.breaker_name: self.breakers[p.name].state for p in self._providers}

    async def get(
        self, champion_id: int, position: Position, vs_champion_id: int, tier: str, patch: str
    ) -> MatchupData:
        settings = self._settings()
        s = settings.matchup
        args = (champion_id, position, vs_champion_id, tier, patch)
        primary: MatchupData | None = None
        for p in self._providers:
            if getattr(s.sources, p.name, False):
                primary = await self._fetch(p, *args)
                if primary is not None:
                    break
        if primary is not None:
            if primary.source != "opgg_mcp" and s.complement_runes_opgg and s.sources.opgg_mcp:
                primary = await self._complement(primary, args, s.min_games_option)
            return finalize(primary, s, settings.builds.min_games)
        if s.general_fallback and self._general is not None:
            try:
                build = await self._general(champion_id, position, tier)
            except ProviderUnavailable as e:
                log.info("matchup.general_unavailable", error=str(e))
            else:
                boots: frozenset[int] = frozenset()
                if self._static is not None:
                    with contextlib.suppress(ProviderError):
                        boots = (await self._static.load(build.patch)).boots
                data = from_general(build, vs_champion_id, boots, position)
                return finalize(data, s, settings.builds.min_games)
        raise ProviderUnavailable(f"sem dados de {champion_id} vs {vs_champion_id} em {position}")

    async def _complement(
        self,
        primary: MatchupData,
        args: tuple[int, Position, int, str, str],
        min_games: int,
    ) -> MatchupData:
        opgg = next((p for p in self._providers if p.name == "opgg_mcp"), None)
        extra = await self._fetch(opgg, *args) if opgg is not None else None
        if extra is None:
            return primary
        have = {tuple(r.perk_ids) for r in primary.runes_options}
        pages = [
            r
            for r in extra.runes_options
            if (r.games or 0) >= min_games and tuple(r.perk_ids) not in have
        ]
        return primary.model_copy(update={"runes_options": [*primary.runes_options, *pages]})

    async def _fetch(
        self,
        p: MatchupProvider,
        champion_id: int,
        position: Position,
        vs_champion_id: int,
        tier: str,
        patch: str,
    ) -> MatchupData | None:
        key = MatchupKey(p.name, patch, champion_id, vs_champion_id, position, p.fixed_tier or tier)
        cached = await self._cache.get(key)
        if cached is not None:
            return cached
        until = self._negative.get(key)
        if until is not None and self._clock.monotonic() < until:
            return None
        breaker = self.breakers[p.name]
        if not breaker.allow():
            return None
        settings = self._settings()
        self.requests += 1
        try:
            async with asyncio.timeout(settings.builds.timeout_s):
                data = await p.get_matchup(champion_id, position, vs_champion_id, tier, patch)
        except NoBuildData as e:
            breaker.record_success()
            self._negative[key] = self._clock.monotonic() + settings.matchup.negative_ttl_min * 60
            log.info("matchup.no_data", source=p.name, error=str(e))
            return None
        except ValidationError as e:
            breaker.record_failure(trip=True)
            log.warning("matchup.invalid_payload", source=p.name, errors=e.error_count())
            return None
        except ProviderError as e:
            breaker.record_failure(trip=e.trip)
            log.warning("matchup.provider_failed", source=p.name, error=str(e))
            return None
        except TimeoutError:
            breaker.record_failure()
            log.warning("matchup.provider_timeout", source=p.name)
            return None
        except Exception:
            breaker.record_failure()
            log.exception("matchup.provider_crashed", source=p.name)
            return None
        breaker.record_success()
        data = data.model_copy(update={"fetched_at": self._clock.now(), "tier": key.tier})
        await self._cache.put(key, data)
        return data
