# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Interface das fontes de matchup (spec 05 3.2). Erros reaproveitam os de `builds/provider.py`."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from draftsage.builds.matchup_models import MatchupData
from draftsage.builds.models import Position


class MatchupProvider(Protocol):
    name: str  # valor de `source` na fatia
    breaker_name: str  # nome em health.providers (spec 05 4.6)
    fixed_tier: str | None  # fonte sem filtro de tier: chave de cache usa este valor

    async def get_matchup(
        self,
        champion_id: int,
        position: Position,
        vs_champion_id: int,
        tier: str,
        patch: str,
    ) -> MatchupData: ...


def pick_order[T](
    slots: Sequence[Sequence[T]], key: Callable[[T], int], games: Callable[[T], int]
) -> list[tuple[T, list[T]]]:
    """Ordem de compra (spec 05 6.4): em cada slot, o item mais comprado ainda nao escolhido.

    Devolve (escolhido, outros do slot) por slot; slot sem item novo e pulado.
    """
    chosen: set[int] = set()
    out: list[tuple[T, list[T]]] = []
    for entries in slots:
        ranked = sorted(entries, key=games, reverse=True)
        pick = next((e for e in ranked if key(e) not in chosen), None)
        if pick is None:
            continue
        chosen.add(key(pick))
        out.append((pick, [e for e in ranked if e is not pick]))
    return out
