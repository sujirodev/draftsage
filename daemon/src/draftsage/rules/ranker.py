# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Ranqueador deterministico de picks/bans (RF-16): fallback do advisor e validador de sanidade.

Entrada so numerica: estatisticas por campeao na posicao, confrontos conhecidos e pool do
usuario. Mesma entrada -> mesma saida (empate desfeito pelo menor `champion_id`).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from draftsage.rules.champion_pool import ChampionPool

ActionType = Literal["pick", "ban"]
Source = Literal["ranker", "advisor"]

MAX_SUGGESTIONS = 3
META_PRIOR_GAMES = 500  # encolhe a taxa de vitoria para 50% quando a amostra e pequena
MATCHUP_PRIOR_GAMES = 200

# pesos (somam 1)
PICK_WEIGHTS = {"meta": 0.45, "matchup": 0.25, "comfort": 0.30}
BAN_WEIGHTS = {"meta": 0.5, "presence": 0.3, "threat": 0.2}


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ChampionStat(_Frozen):
    """Estatistica do campeao na posicao/patch/tier pedidos (ex.: `BuildModel.stats`)."""

    champion_id: int = Field(gt=0)
    games: int = Field(ge=0)
    win_rate: float = Field(ge=0, le=1)
    pick_rate: float | None = Field(default=None, ge=0, le=1)


class MatchupStat(_Frozen):
    """Taxa de vitoria de `champion_id` contra `vs_champion_id`."""

    champion_id: int = Field(gt=0)
    vs_champion_id: int = Field(gt=0)
    games: int = Field(ge=0)
    win_rate: float = Field(ge=0, le=1)


class SuggestionItem(_Frozen):
    champion_id: int
    score: float = Field(ge=0, le=1)
    reason: str
    source: Source


class Suggestions(_Frozen):
    """Fatia `suggestions` do estado (00-visao-geral secao 4)."""

    for_action_id: int | None
    action_type: ActionType
    champ_select_id: str
    items: list[SuggestionItem] = Field(default_factory=list)


@dataclass(frozen=True)
class RankInput:
    action_type: ActionType
    allowed_ids: frozenset[int]  # pickable-champion-ids ou bannable-champion-ids
    unavailable_ids: frozenset[int] = frozenset()  # banidos, escolhidos, hover de aliado
    stats: Sequence[ChampionStat] = ()
    matchups: Sequence[MatchupStat] = ()
    enemy_ids: Sequence[int] = ()
    my_champion_id: int | None = None  # ban: ameaca contra o meu campeao
    pool: ChampionPool = field(default_factory=ChampionPool)

    def available(self, champion_id: int) -> bool:
        return champion_id in self.allowed_ids and champion_id not in self.unavailable_ids


@dataclass(frozen=True)
class Ranked:
    """Componentes numericos do score; vao para o prompt do advisor."""

    champion_id: int
    score: float
    games: int
    win_rate: float | None
    pick_rate: float | None
    matchup_win_rate: float | None
    matchup_games: int
    comfort: float
    off_pool: bool = False  # pick fora do pool conhecido do usuario
    reason: str | None = None  # motivo pronto (Arena, AJ-25); None = reason_text

    def to_item(self, action_type: ActionType, source: Source = "ranker") -> SuggestionItem:
        return SuggestionItem(
            champion_id=self.champion_id,
            score=self.score,
            reason=self.reason or reason_text(self, action_type),
            source=source,
        )


def _shrink(win_rate: float, games: int, prior: int) -> float:
    return (win_rate * games + 0.5 * prior) / (games + prior)


def _norm(value: float, low: float, high: float) -> float:
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _wr_norm(win_rate: float) -> float:
    return _norm(win_rate, 0.45, 0.55)


def rank(inp: RankInput, limit: int = MAX_SUGGESTIONS) -> list[Ranked]:
    stats = {s.champion_id: s for s in inp.stats}
    if inp.action_type == "pick":
        candidates = set(stats) | {c for c in inp.pool.comfort if inp.pool.get(c) > 0}
        scored = [_score_pick(c, stats.get(c), inp) for c in candidates if inp.available(c)]
    else:
        candidates = set(stats) | {e for e in inp.enemy_ids if e > 0}
        skip = {inp.my_champion_id} if inp.my_champion_id else set()
        scored = [
            _score_ban(c, stats.get(c), inp)
            for c in candidates
            if inp.available(c) and c not in skip
        ]
    scored.sort(key=lambda r: (-r.score, r.champion_id))
    return scored[:limit]


def _matchup(champion_id: int, vs_ids: Iterable[int], inp: RankInput) -> tuple[float | None, int]:
    vs = set(vs_ids)
    rows = [m for m in inp.matchups if m.champion_id == champion_id and m.vs_champion_id in vs]
    games = sum(m.games for m in rows)
    if not rows or games == 0:
        return None, 0
    wr = sum(m.win_rate * m.games for m in rows) / games
    return wr, games


def _score_pick(cid: int, stat: ChampionStat | None, inp: RankInput) -> Ranked:
    games = stat.games if stat else 0
    wr = stat.win_rate if stat else None
    meta = _wr_norm(_shrink(wr, games, META_PRIOR_GAMES)) if wr is not None else 0.5
    m_wr, m_games = _matchup(cid, [e for e in inp.enemy_ids if e > 0], inp)
    matchup = _wr_norm(_shrink(m_wr, m_games, MATCHUP_PRIOR_GAMES)) if m_wr is not None else 0.5
    comfort = inp.pool.get(cid)
    w = PICK_WEIGHTS
    score = w["meta"] * meta + w["matchup"] * matchup + w["comfort"] * comfort
    return Ranked(
        cid,
        round(score, 4),
        games,
        wr,
        stat.pick_rate if stat else None,
        m_wr,
        m_games,
        comfort,
        off_pool=bool(inp.pool.comfort) and comfort == 0,
    )


def _score_ban(cid: int, stat: ChampionStat | None, inp: RankInput) -> Ranked:
    games = stat.games if stat else 0
    wr = stat.win_rate if stat else None
    meta = _wr_norm(_shrink(wr, games, META_PRIOR_GAMES)) if wr is not None else 0.5
    pick_rate = stat.pick_rate if stat else None
    presence = _norm(pick_rate, 0.0, 0.15) if pick_rate is not None else 0.0
    m_wr, m_games = (None, 0)
    if inp.my_champion_id:
        m_wr, m_games = _matchup(cid, [inp.my_champion_id], inp)
    threat = _wr_norm(_shrink(m_wr, m_games, MATCHUP_PRIOR_GAMES)) if m_wr is not None else 0.5
    w = BAN_WEIGHTS
    score = w["meta"] * meta + w["presence"] * presence + w["threat"] * threat
    return Ranked(cid, round(score, 4), games, wr, pick_rate, m_wr, m_games, inp.pool.get(cid))


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%".replace(".", ",")


def _int(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def reason_text(r: Ranked, action_type: ActionType) -> str:
    parts: list[str] = []
    if r.win_rate is not None:
        parts.append(f"{_pct(r.win_rate)} de vitoria em {_int(r.games)} partidas")
    if action_type == "pick":
        if r.matchup_win_rate is not None:
            parts.append(
                f"{_pct(r.matchup_win_rate)} contra os inimigos conhecidos "
                f"({_int(r.matchup_games)} partidas)"
            )
        if r.comfort >= 0.5:
            parts.append("no seu pool")
        elif r.off_pool:
            parts.append("fora do seu pool")
    else:
        if r.pick_rate is not None:
            parts.append(f"{_pct(r.pick_rate)} de pick")
        if r.matchup_win_rate is not None:
            parts.append(f"{_pct(r.matchup_win_rate)} contra o seu campeao")
    return "; ".join(parts) or "sem dados suficientes"


def sanitize(champion_ids: Iterable[int], inp: RankInput) -> list[int]:
    """Validador de sanidade: so ids disponiveis, sem repeticao, na ordem recebida."""
    out: list[int] = []
    for cid in champion_ids:
        own = inp.action_type == "ban" and cid == inp.my_champion_id
        if inp.available(cid) and cid not in out and not own:
            out.append(cid)
    return out
