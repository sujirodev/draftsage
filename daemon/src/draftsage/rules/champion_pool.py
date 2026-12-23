# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Pool do usuario: conforto por campeao a partir da maestria da LCU."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ChampionPool:
    """`comfort[champion_id]` em [0, 1]; campeao fora do mapa = 0."""

    comfort: Mapping[int, float] = field(default_factory=dict)

    def get(self, champion_id: int) -> float:
        return self.comfort.get(champion_id, 0.0)

    def __contains__(self, champion_id: object) -> bool:
        return isinstance(champion_id, int) and self.get(champion_id) > 0


def pool_from_mastery(rows: Iterable[Mapping[str, Any]], *, top: int = 30) -> ChampionPool:
    """Linhas de `/lol-champion-mastery/v1/local-player/champion-mastery` -> pool.

    Conforto em escala log dos pontos, relativo ao campeao com mais pontos. So os `top`
    primeiros entram, para o pool nao virar a lista inteira de campeoes.
    """
    points: dict[int, int] = {}
    for r in rows:
        cid, pts = r.get("championId"), r.get("championPoints")
        if isinstance(cid, int) and cid > 0 and isinstance(pts, int) and pts > 0:
            points[cid] = max(points.get(cid, 0), pts)
    best = sorted(points.items(), key=lambda kv: (-kv[1], kv[0]))[:top]
    if not best:
        return ChampionPool()
    ceiling = math.log1p(best[0][1])
    return ChampionPool({cid: round(math.log1p(pts) / ceiling, 4) for cid, pts in best})
