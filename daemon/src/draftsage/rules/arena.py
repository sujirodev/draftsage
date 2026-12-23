# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Ranqueador da Arena (AJ-25): bans pela maior taxa de top 3 e picks pela sinergia de dupla.

Regras do usuario (2026-12-22, docs/backlog/AJ-25.md 2b):
- Ban: os campeoes com MAIOR taxa de vitoria da Arena no patch, fora dos banidos e escolhidos e,
  se possivel, fora dos que fazem boa dupla com o meu campeao ou o do parceiro.
- Pick: com o campeao do parceiro conhecido (hover ou lock), os melhores parceiros dele pela taxa
  da dupla; sem parceiro, a tier list da Arena. Conforto (maestria) pesa nos dois.
Deterministico: mesma entrada, mesma saida (empate pelo menor id).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from draftsage.builds.arena import ArenaDuo, ArenaTierRow
from draftsage.rules.champion_pool import ChampionPool
from draftsage.rules.ranker import MAX_SUGGESTIONS, Ranked

MIN_TIER_GAMES = 1000  # linha da tier list com menos partidas fica de fora (se sobrar alguma)
MIN_DUO_GAMES = 30
DUO_PRIOR_GAMES = 100
AVOID_TOP_DUOS = 5  # melhores parceiros do meu campeao/duo que nao sugerimos banir
PICK_WEIGHTS = {"duo": 0.7, "comfort": 0.3}
SOLO_WEIGHTS = {"meta": 0.6, "comfort": 0.4}


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%".replace(".", ",")


def _int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _norm(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _shrink(win_rate: float, games: int, prior: int, base: float = 0.5) -> float:
    return (win_rate * games + base * prior) / (games + prior)


def avoid_for_synergy(duo_lists: Iterable[Sequence[ArenaDuo]]) -> set[int]:
    """Melhores parceiros (com amostra) do meu campeao e do parceiro: nao sugerir banir."""
    out: set[int] = set()
    for duos in duo_lists:
        good = [d for d in duos if d.games >= MIN_DUO_GAMES]
        out.update(d.champion_id for d in good[:AVOID_TOP_DUOS])
    return out


def rank_bans(
    rows: Sequence[ArenaTierRow],
    allowed: frozenset[int],
    unavailable: frozenset[int],
    avoid: set[int] | frozenset[int] = frozenset(),
    limit: int = MAX_SUGGESTIONS,
) -> list[Ranked]:
    base = [r for r in rows if r.champion_id in allowed and r.champion_id not in unavailable]
    solid = [r for r in base if r.games >= MIN_TIER_GAMES] or base
    kept = [r for r in solid if r.champion_id not in avoid] or solid
    kept.sort(key=lambda r: (-r.win_rate, r.champion_id))
    return [
        Ranked(
            champion_id=r.champion_id,
            score=round(_norm(r.win_rate, 0.45, 0.62), 4),
            games=r.games,
            win_rate=r.win_rate,
            pick_rate=r.pick_rate,
            matchup_win_rate=None,
            matchup_games=0,
            comfort=0.0,
            reason=f"{_pct(r.win_rate)} de top 3 na Arena em {_int(r.games)} partidas",
        )
        for r in kept[:limit]
    ]


def rank_picks(
    rows: Sequence[ArenaTierRow],
    allowed: frozenset[int],
    unavailable: frozenset[int],
    pool: ChampionPool,
    duos: Sequence[ArenaDuo] = (),
    limit: int = MAX_SUGGESTIONS,
) -> list[Ranked]:
    """Com `duos` (parceiros do campeao do meu duo), ranqueia pela dupla; senao pela tier list."""
    tier = {r.champion_id: r for r in rows}
    out: list[Ranked] = []
    pairs = [
        d
        for d in duos
        if d.games >= MIN_DUO_GAMES
        and d.champion_id in allowed
        and d.champion_id not in unavailable
    ]
    if pairs:
        for d in pairs:
            comfort = pool.get(d.champion_id)
            duo = _norm(_shrink(d.win_rate, d.games, DUO_PRIOR_GAMES), 0.45, 0.65)
            w = PICK_WEIGHTS
            row = tier.get(d.champion_id)
            reason = f"{_pct(d.win_rate)} de top 3 com o campeao do seu duo em {_int(d.games)}"
            reason += " partidas" + ("; no seu pool" if comfort >= 0.5 else "")
            out.append(
                Ranked(
                    champion_id=d.champion_id,
                    score=round(w["duo"] * duo + w["comfort"] * comfort, 4),
                    games=row.games if row else 0,
                    win_rate=row.win_rate if row else None,
                    pick_rate=row.pick_rate if row else None,
                    matchup_win_rate=d.win_rate,
                    matchup_games=d.games,
                    comfort=comfort,
                    reason=reason,
                )
            )
    else:
        candidates = set(tier) | {c for c in pool.comfort if pool.get(c) > 0}
        for cid in candidates:
            if cid not in allowed or cid in unavailable:
                continue
            row = tier.get(cid)
            comfort = pool.get(cid)
            meta = _norm(row.win_rate, 0.45, 0.62) if row else 0.5
            w = SOLO_WEIGHTS
            parts = []
            if row:
                parts.append(
                    f"{_pct(row.win_rate)} de top 3 na Arena em {_int(row.games)} partidas"
                )
            if comfort >= 0.5:
                parts.append("no seu pool")
            out.append(
                Ranked(
                    champion_id=cid,
                    score=round(w["meta"] * meta + w["comfort"] * comfort, 4),
                    games=row.games if row else 0,
                    win_rate=row.win_rate if row else None,
                    pick_rate=row.pick_rate if row else None,
                    matchup_win_rate=None,
                    matchup_games=0,
                    comfort=comfort,
                    reason="; ".join(parts) or "sem dados suficientes",
                )
            )
    out.sort(key=lambda r: (-r.score, r.champion_id))
    return out[:limit]
