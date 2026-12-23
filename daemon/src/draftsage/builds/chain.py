# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Cadeia de fontes OP.GG MCP -> Lolalytics -> Mobalytics com breaker e cache (RF-21 a RF-25).

Uma cadeia por modo (AJ-25): a de Summoner's Rift (`mode="rift"`) e a de ARAM (`mode="aram"`,
fontes em ordem propria e sem rota). O cache separa os modos pela fonte (`lolalytics:aram`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence

from pydantic import ValidationError

from draftsage.builds.breaker import BreakerState, CircuitBreaker
from draftsage.builds.cache import BuildCache, CacheKey
from draftsage.builds.models import BuildMode, BuildModel, Position
from draftsage.builds.provider import (
    BuildProvider,
    NoBuildData,
    ProviderError,
    ProviderUnavailable,
)
from draftsage.core.clock import Clock
from draftsage.obs.logging import get_logger

log = get_logger(__name__)


class BuildChain:
    def __init__(
        self,
        providers: Sequence[BuildProvider],
        cache: BuildCache,
        clock: Clock,
        *,
        min_games: int,
        timeout_s: float,
        enabled: Callable[[str], bool] = lambda _name: True,
        mode: BuildMode = "rift",
    ) -> None:
        self.mode = mode
        self._providers = list(providers)
        self._cache = cache
        self._clock = clock
        self._min_games = min_games
        self._timeout_s = timeout_s
        self._enabled = enabled
        self.breakers = {p.name: CircuitBreaker(clock) for p in self._providers}

    def health(self) -> dict[str, BreakerState]:
        return {name: b.state for name, b in self.breakers.items()}

    async def get_build(
        self,
        champion_id: int,
        position: Position | None,
        tier: str,
        patch: str,
        vs_champion_id: int | None = None,
        previous_patch: str | None = None,
    ) -> BuildModel:
        """Primeira fonte que responder. Amostra pequena: tenta o patch anterior na mesma fonte."""
        for p in self._providers:
            if not self._enabled(p.name):
                continue
            build = await self._fetch(p, champion_id, position, tier, patch, vs_champion_id)
            if build is None:
                continue
            if build.low_sample and previous_patch and p.supports_patch:
                older = await self._fetch(
                    p, champion_id, position, tier, previous_patch, vs_champion_id
                )
                if older is not None and not older.low_sample:
                    return older
            return build
        raise ProviderUnavailable(f"nenhuma fonte com build para {champion_id} {position}")

    async def prefetch(
        self, champion_ids: Sequence[int], position: Position, tier: str, patch: str
    ) -> None:
        """Aquece o cache (ao entrar em ChampSelect). Erros ficam no log."""
        for cid in champion_ids:
            try:
                await self.get_build(cid, position, tier, patch)
            except ProviderUnavailable:
                log.info("builds.prefetch_miss", champion_id=cid, position=position)

    async def _fetch(
        self,
        p: BuildProvider,
        champion_id: int,
        position: Position | None,
        tier: str,
        patch: str,
        vs_champion_id: int | None,
    ) -> BuildModel | None:
        # Nenhuma fonte da v1 usa adversario; a chave ignora `vs` para nao duplicar cache.
        source = p.name if self.mode == "rift" else f"{p.name}:{self.mode}"
        key = CacheKey(source, patch, champion_id, position or self.mode, tier, None)
        cached = await self._cache.get(key)
        if cached is not None:
            return self._mark(cached)
        breaker = self.breakers[p.name]
        if not breaker.allow():
            return None
        try:
            async with asyncio.timeout(self._timeout_s):
                build = await p.get_build(champion_id, position, tier, patch, None)
        except NoBuildData as e:
            breaker.record_success()
            log.info("builds.no_data", source=p.name, error=str(e))
            return None
        except ValidationError as e:
            breaker.record_failure(trip=True)
            log.warning("builds.invalid_payload", source=p.name, errors=e.error_count())
            return None
        except (ProviderError, TimeoutError) as e:
            breaker.record_failure()
            log.warning("builds.provider_failed", source=p.name, error=str(e) or type(e).__name__)
            return None
        except Exception:
            breaker.record_failure()
            log.exception("builds.provider_crashed", source=p.name)
            return None
        breaker.record_success()
        build = build.model_copy(update={"fetched_at": self._clock.now()})
        await self._cache.put(key, build)
        return self._mark(build)

    def _mark(self, build: BuildModel) -> BuildModel:
        low = build.stats.games < self._min_games
        return build if build.low_sample == low else build.model_copy(update={"low_sample": low})
