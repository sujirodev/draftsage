# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Cache de builds: LRU em memoria + SQLite, TTL por (fonte, patch, campeao, posicao, tier,
adversario) (spec 01 RF-23)."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from datetime import timedelta

from pydantic import ValidationError

from draftsage.builds.models import BuildModel
from draftsage.core.clock import Clock
from draftsage.obs.logging import get_logger
from draftsage.storage.db import Database

log = get_logger(__name__)


@dataclass(frozen=True)
class CacheKey:
    source: str
    patch: str
    champion_id: int
    position: str
    tier: str
    vs_champion_id: int | None = None

    def row(self) -> tuple[str, str, int, str, str, int]:
        return (
            self.source,
            self.patch,
            self.champion_id,
            self.position,
            self.tier,
            self.vs_champion_id or 0,
        )


class BuildCache:
    def __init__(
        self, db: Database | None, clock: Clock, ttl_h: float, max_items: int = 256
    ) -> None:
        self._db = db
        self._clock = clock
        self._ttl = timedelta(hours=ttl_h)
        self._max = max_items
        self._mem: OrderedDict[CacheKey, BuildModel] = OrderedDict()

    def _fresh(self, build: BuildModel) -> bool:
        return self._clock.now() - build.fetched_at < self._ttl

    async def get(self, key: CacheKey) -> BuildModel | None:
        build = self._mem.get(key)
        if build is not None:
            if self._fresh(build):
                self._mem.move_to_end(key)
                return build
            del self._mem[key]
            return None
        if self._db is None:
            return None
        row = await self._db.fetchone(
            "SELECT payload FROM build_cache WHERE source=? AND patch=? AND champion_id=? "
            "AND position=? AND tier=? AND vs_champion_id=?",
            key.row(),
        )
        if row is None:
            return None
        try:
            build = BuildModel.model_validate_json(row["payload"])
        except ValidationError:
            log.warning("builds.cache_invalid", source=key.source)
            return None
        if not self._fresh(build):
            return None
        self._remember(key, build)
        return build

    async def put(self, key: CacheKey, build: BuildModel) -> None:
        self._remember(key, build)
        if self._db is not None:
            await self._db.execute(
                "INSERT OR REPLACE INTO build_cache (source, patch, champion_id, position, tier, "
                "vs_champion_id, payload, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*key.row(), build.model_dump_json(), build.fetched_at.isoformat()),
            )

    def _remember(self, key: CacheKey, build: BuildModel) -> None:
        self._mem[key] = build
        self._mem.move_to_end(key)
        while len(self._mem) > self._max:
            self._mem.popitem(last=False)
