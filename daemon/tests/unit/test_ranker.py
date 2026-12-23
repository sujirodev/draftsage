# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from typing import Any

from draftsage.rules.champion_pool import ChampionPool, pool_from_mastery
from draftsage.rules.ranker import (
    ChampionStat,
    MatchupStat,
    RankInput,
    rank,
    reason_text,
    sanitize,
)

ALL = frozenset(range(1, 200))


def stat(cid: int, wr: float, games: int = 5000, pr: float | None = 0.05) -> ChampionStat:
    return ChampionStat(champion_id=cid, games=games, win_rate=wr, pick_rate=pr)


def test_pool_from_mastery_log_scale_and_top() -> None:
    rows: list[dict[str, Any]] = [
        {"championId": 10, "championPoints": 1_000_000},
        {"championId": 20, "championPoints": 1000},
        {"championId": 30, "championPoints": 0},
        {"championId": "x", "championPoints": 5},
        {"championId": 40, "championPoints": 500},
    ]
    pool = pool_from_mastery(rows, top=2)
    assert pool.get(10) == 1.0
    assert 0 < pool.get(20) < 1
    assert 40 not in pool and 30 not in pool
    assert pool_from_mastery([]).comfort == {}


def test_pick_ranks_by_win_rate_and_filters_unavailable() -> None:
    inp = RankInput(
        action_type="pick",
        allowed_ids=frozenset({1, 2, 3, 4}),
        unavailable_ids=frozenset({4}),
        stats=[stat(1, 0.48), stat(2, 0.54), stat(3, 0.51), stat(4, 0.60), stat(5, 0.60)],
    )
    out = rank(inp)
    assert [r.champion_id for r in out] == [2, 3, 1]
    assert all(0 <= r.score <= 1 for r in out)


def test_small_sample_is_shrunk() -> None:
    inp = RankInput(
        action_type="pick",
        allowed_ids=ALL,
        stats=[stat(1, 0.70, games=20), stat(2, 0.53, games=20000)],
    )
    assert rank(inp)[0].champion_id == 2


def test_pool_and_matchup_change_order() -> None:
    base = [stat(1, 0.52), stat(2, 0.52)]
    pool = ChampionPool({2: 1.0})
    assert rank(RankInput("pick", ALL, stats=base, pool=pool))[0].champion_id == 2
    mu = [MatchupStat(champion_id=1, vs_champion_id=99, games=3000, win_rate=0.56)]
    r = rank(RankInput("pick", ALL, stats=base, matchups=mu, enemy_ids=[99]))[0]
    assert r.champion_id == 1
    assert r.matchup_games == 3000


def test_pool_champion_without_stats_is_candidate() -> None:
    out = rank(RankInput("pick", ALL, stats=[], pool=ChampionPool({7: 0.9})))
    assert [r.champion_id for r in out] == [7]
    assert reason_text(out[0], "pick") == "no seu pool"


def test_pick_outside_known_pool_is_marked() -> None:
    pool = ChampionPool({7: 0.9})
    out = rank(
        RankInput("pick", frozenset({1, 2}), stats=[stat(1, 0.53), stat(2, 0.51)], pool=pool)
    )
    assert [r.champion_id for r in out] == [1, 2]
    assert all(reason_text(r, "pick").endswith("fora do seu pool") for r in out)
    no_pool = rank(RankInput("pick", frozenset({1}), stats=[stat(1, 0.53)]))
    assert "pool" not in reason_text(no_pool[0], "pick")


def test_deterministic_tie_break() -> None:
    inp = RankInput("pick", ALL, stats=[stat(9, 0.5), stat(3, 0.5), stat(5, 0.5)])
    assert [r.champion_id for r in rank(inp)] == [3, 5, 9]
    assert rank(inp) == rank(inp)


def test_ban_uses_presence_threat_and_skips_own_champion() -> None:
    stats = [stat(1, 0.52, pr=0.01), stat(2, 0.52, pr=0.15), stat(3, 0.53, pr=0.15)]
    threat = [MatchupStat(champion_id=1, vs_champion_id=3, games=5000, win_rate=0.60)]
    out = rank(RankInput("ban", ALL, stats=stats, matchups=threat, my_champion_id=3))
    assert 3 not in [r.champion_id for r in out]
    assert out[0].champion_id == 2
    assert "contra o seu campeao" in reason_text(out[1], "ban")


def test_reason_text_ptbr_numbers() -> None:
    mu = [MatchupStat(champion_id=1, vs_champion_id=99, games=4210, win_rate=0.531)]
    inp = RankInput("pick", ALL, stats=[stat(1, 0.523, 12345)], matchups=mu, enemy_ids=[99])
    text = reason_text(rank(inp)[0], "pick")
    assert text == (
        "52,3% de vitoria em 12.345 partidas; 53,1% contra os inimigos conhecidos (4.210 partidas)"
    )
    assert rank(inp)[0].to_item("pick").source == "ranker"


def test_sanitize_filters_and_dedupes() -> None:
    inp = RankInput("ban", frozenset({1, 2, 3}), unavailable_ids=frozenset({2}), my_champion_id=3)
    assert sanitize([5, 1, 2, 1, 3], inp) == [1]
    pick = RankInput("pick", frozenset({1, 3}), my_champion_id=3)
    assert sanitize([3, 1], pick) == [3, 1]


def test_empty_input() -> None:
    assert rank(RankInput("pick", frozenset())) == []
