# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Preditor de rota do time inimigo (spec 05 secao 6). Funcao pura, sem I/O.

Ideia do `vigovlugt/draftgap` (MIT, `role-predictor.ts`): enumerar as atribuicoes injetivas
inimigo -> rota, peso = produto das fracoes de rota, normalizar e marginalizar. Implementacao
propria; nada do codigo original foi copiado.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import permutations

from draftsage.builds.models import POSITIONS, Position

Dist = dict[Position, float]
SMITE = 11


def lane_distribution(fractions: Mapping[str, float] | None, eps: float) -> Dist:
    """`d(c, r) = (f(c, r) + EPS) / soma`; sem dado, uniforme."""
    raw = {r: max(0.0, float((fractions or {}).get(r, 0.0))) + eps for r in POSITIONS}
    total = sum(raw.values())
    return {r: v / total for r, v in raw.items()}


def with_hover(d: Dist, weight: float) -> Dist:
    """Hover vale menos que pick: `H * d + (1 - H) / 5`."""
    return {r: weight * v + (1 - weight) / len(POSITIONS) for r, v in d.items()}


def with_smite(d: Dist) -> Dist:
    """Smite visivel: jungle x20, outras rotas x0.05, normaliza."""
    raw = {r: v * (20 if r == "jungle" else 0.05) for r, v in d.items()}
    total = sum(raw.values())
    return {r: v / total for r, v in raw.items()}


def assign(dists: Sequence[Dist]) -> list[Dist]:
    """P(inimigo i na rota r) pela soma sobre as atribuicoes injetivas (no maximo 5P5 = 120).

    Inimigos desconhecidos ficam com as rotas que sobram (prior uniforme, constante que some
    na normalizacao).
    """
    k = len(dists)
    if k == 0:
        return []
    if k > len(POSITIONS):
        raise ValueError("mais de 5 inimigos")
    acc: list[dict[Position, float]] = [dict.fromkeys(POSITIONS, 0.0) for _ in dists]
    z = 0.0
    for perm in permutations(POSITIONS, k):
        w = 1.0
        for d, r in zip(dists, perm, strict=True):
            w *= d[r]
        if w == 0.0:
            continue
        z += w
        for a, r in zip(acc, perm, strict=True):
            a[r] += w
    if z == 0.0:
        return [dict.fromkeys(POSITIONS, 1 / len(POSITIONS)) for _ in dists]
    return [{r: v / z for r, v in a.items()} for a in acc]


def main_position(fractions: Mapping[str, float] | None) -> Position | None:
    """Rota mais jogada do campeao (inferir minha rota sem `assignedPosition`)."""
    if not fractions:
        return None
    best = max(POSITIONS, key=lambda r: fractions.get(r, 0.0))
    return best if fractions.get(best, 0.0) > 0 else None
