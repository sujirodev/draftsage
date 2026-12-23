# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Cache de matchup: LRU em memoria + SQLite (`matchup_cache`, migracao 002), TTL por
(fonte, patch, campeao, adversario, rota, tier). Mesmo desenho de `builds/cache.py` (ADR-M08)."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import timedelta

from pydantic import ValidationError

from draftsage.builds.matchup_models import MatchupData
from draftsage.core.clock import Clock
from draftsage.obs.logging import get_logger
from draftsage.storage.db import Database

log = get_logger(__name__)


@dataclass(frozen=True)
class MatchupKey:
    source: str
    patch: str
    champion_id: int
    vs_champion_id: int
    position: str
    tier: str

    def row(self) -> tuple[str, str, int, int, str, str]:
        return (
            self.source,
            self.patch,
            self.champion_id,
            self.vs_champion_id,
            self.position,
            self.tier,
        )


class MatchupCache:
    def __init__(
        self, db: Database | None, clock: Clock, ttl_h: float, max_items: int = 128
    ) -> None:
        self._db = db
        self._clock = clock
        self._ttl = timedelta(hours=ttl_h)
        self._max = max_items
        self._mem: OrderedDict[MatchupKey, MatchupData] = OrderedDict()

    def _fresh(self, data: MatchupData) -> bool:
        return self._clock.now() - data.fetched_at < self._ttl

    async def get(self, key: MatchupKey) -> MatchupData | None:
        data = self._mem.get(key)
        if data is not None:
            if self._fresh(data):
                self._mem.move_to_end(key)
                return data
            del self._mem[key]
            return None
        if self._db is None:
            return None
        row = await self._db.fetchone(
            "SELECT payload FROM matchup_cache WHERE source=? AND patch=? AND champion_id=? "
            "AND vs_champion_id=? AND position=? AND tier=?",
            key.row(),
        )
        if row is None:
            return None
        try:
            data = MatchupData.model_validate_json(row["payload"])
        except ValidationError:
            log.warning("matchup.cache_invalid", source=key.source)
            return None
        if not self._fresh(data):
            return None
        self._remember(key, data)
        return data

    async def put(self, key: MatchupKey, data: MatchupData) -> None:
        self._remember(key, data)
        if self._db is not None:
            await self._db.execute(
                "INSERT OR REPLACE INTO matchup_cache (source, patch, champion_id, "
                "vs_champion_id, position, tier, payload, fetched_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*key.row(), data.model_dump_json(), data.fetched_at.isoformat()),
            )

    def _remember(self, key: MatchupKey, data: MatchupData) -> None:
        self._mem[key] = data
        self._mem.move_to_end(key)
        while len(self._mem) > self._max:
            self._mem.popitem(last=False)
