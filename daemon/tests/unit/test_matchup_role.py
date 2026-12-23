# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Preditor de rota (spec 05 secao 6, CA-M03) e mapeamento nome OP.GG -> id."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from draftsage.builds.models import POSITIONS
from draftsage.builds.opgg_mcp import parse_compact
from draftsage.builds.static_data import StaticData
from draftsage.matchup.lane_priors import name_index, normalize, parse_lane_meta
from draftsage.matchup.role import (
    assign,
    lane_distribution,
    main_position,
    with_hover,
    with_smite,
)

MATCHUP = Path(__file__).resolve().parents[1] / "fixtures" / "matchup"
YASUO, MORDE, LEE, AHRI = 157, 82, 64, 103


@pytest.fixture(scope="module")
def static() -> StaticData:
    files = ("champion-summary", "perkstyles", "summoner-spells", "items")
    raw = {n: json.loads((MATCHUP / f"static/16.24/{n}.json").read_text("utf-8")) for n in files}
    return StaticData.from_raw("16.24", raw)


@pytest.fixture(scope="module")
def meta(static: StaticData) -> dict[int, dict[str, float]]:
    text = (MATCHUP / "opgg_mcp/16.24/lane_meta_all.txt").read_text(encoding="utf-8")
    fractions, unmapped = parse_lane_meta(parse_compact(text), name_index(static))
    assert unmapped == []
    return fractions


def p_top(
    meta: dict[int, dict[str, float]], ids: list[int], hover: tuple[int, ...] = ()
) -> list[float]:
    dists = []
    for c in ids:
        d = lane_distribution(meta.get(c), 0.01)
        dists.append(with_hover(d, 0.6) if c in hover else d)
    return [p["top"] for p in assign(dists)]


@pytest.mark.parametrize(
    ("ids", "hover", "expected", "unknown"),
    [
        ([YASUO, MORDE, LEE], (), [0.009, 0.969, 0.000], 0.021),
        ([MORDE, LEE, AHRI], (), [0.978, 0.000, 0.000], 0.021),
        ([MORDE], (), [0.958], 0.042),
        ([YASUO, LEE], (), [0.223, 0.008], 0.769),
        ([LEE, MORDE], (MORDE,), [0.004, 0.714], 0.282),
    ],
)
def test_ca_m03_tabela_6_5(
    meta: dict[int, dict[str, float]],
    ids: list[int],
    hover: tuple[int, ...],
    expected: list[float],
    unknown: float,
) -> None:
    got = p_top(meta, ids, hover)
    assert got == pytest.approx(expected, abs=0.005)
    assert 1 - sum(got) == pytest.approx(unknown, abs=0.005)


def test_mapeamento_nomes_da_fixture(static: StaticData, meta: dict[int, dict[str, float]]) -> None:
    idx = name_index(static)
    assert idx[normalize("Nunu & Willump")] == 20
    assert idx[normalize("Dr. Mundo")] == 36
    assert idx[normalize("Cho'Gath")] == 31
    assert len(meta) == 173
    assert meta[MORDE]["top"] == 0.91


def _random_dist(rng: random.Random) -> dict[str, float]:
    return lane_distribution({r: rng.random() ** 3 for r in POSITIONS}, 0.01)


@pytest.mark.parametrize("seed", range(20))
def test_propriedades_da_atribuicao(seed: int) -> None:
    rng = random.Random(seed)
    k = rng.randint(1, 5)
    probs = assign([_random_dist(rng) for _ in range(k)])
    for p in probs:  # cada inimigo esta em exatamente uma rota
        assert sum(p.values()) == pytest.approx(1.0)
        assert all(0.0 <= v <= 1.0 + 1e-9 for v in p.values())
    for r in POSITIONS:  # ninguem divide rota: soma por rota <= 1, = 1 com 5 inimigos
        total = sum(p[r] for p in probs)
        assert total <= 1.0 + 1e-9
        if k == 5:
            assert total == pytest.approx(1.0)


def test_distribuicao_suavizada_e_uniforme_sem_dado() -> None:
    d = lane_distribution({"top": 1.0}, 0.01)
    assert sum(d.values()) == pytest.approx(1.0)
    assert d["jungle"] > 0  # EPS: rota ausente da fonte nao vira zero
    assert lane_distribution(None, 0.01) == pytest.approx(dict.fromkeys(POSITIONS, 0.2))


def test_hover_pesa_menos_e_smite_puxa_jungle() -> None:
    d = lane_distribution({"top": 0.9, "jungle": 0.1}, 0.01)
    h = with_hover(d, 0.6)
    assert h["top"] < d["top"] and sum(h.values()) == pytest.approx(1.0)
    s = with_smite(d)
    assert s["jungle"] > 0.5 and sum(s.values()) == pytest.approx(1.0)


def test_sem_inimigos_e_mais_de_cinco() -> None:
    assert assign([]) == []
    with pytest.raises(ValueError):
        assign([lane_distribution(None, 0.01)] * 6)


def test_rota_principal(meta: dict[int, dict[str, float]]) -> None:
    assert main_position(meta[YASUO]) == "middle"
    assert main_position(meta[MORDE]) == "top"
    assert main_position(None) is None
    assert main_position({}) is None
