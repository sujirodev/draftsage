# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Teto de gasto diario do advisor sobre a tabela `llm_usage` (RF-26, Q-11)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from draftsage.core.clock import Clock
from draftsage.storage.db import Database

Outcome = Literal["ok", "refusal", "timeout", "error"]

# USD por milhao de tokens: (entrada, saida, leitura de cache). Escrita de cache (5 min) =
# 1,25x a entrada. Conferido na tabela de modelos da Anthropic em 2026-12-22; revisar a cada
# troca de modelo. Modelo desconhecido usa o preco mais alto para o teto nunca ficar frouxo.
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-opus-5": (5.0, 25.0, 0.50),
    "claude-opus-4-8": (5.0, 25.0, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-fable-5-1": (10.0, 50.0, 0.25),
}
UNKNOWN_PRICE = (10.0, 50.0, 1.0)


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


def price_of(model: str) -> tuple[float, float, float]:
    return PRICES.get(model, UNKNOWN_PRICE)


def cost_usd(model: str, usage: TokenUsage) -> float:
    inp, out, cache_read = price_of(model)
    total = (
        usage.input_tokens * inp
        + usage.output_tokens * out
        + usage.cache_read_tokens * cache_read
        + usage.cache_write_tokens * inp * 1.25
    )
    return total / 1_000_000


class SpendTracker:
    """Soma do dia em memoria, carregada do SQLite na primeira consulta ou na virada do dia.
    O dia e o local do usuario (o teto e "por dia" para ele)."""

    def __init__(self, db: Database, clock: Clock, cap_usd: float) -> None:
        self._db = db
        self._clock = clock
        self.cap_usd = cap_usd
        self._day: str | None = None
        self._total = 0.0

    def _today(self) -> str:
        return self._clock.now().astimezone().date().isoformat()

    async def spent_today(self) -> float:
        day = self._today()
        if day != self._day:
            row = await self._db.fetchone(
                "SELECT COALESCE(SUM(cost_usd), 0) FROM llm_usage WHERE day = ?", (day,)
            )
            self._total = float(row[0]) if row is not None else 0.0
            self._day = day
        return self._total

    async def cap_reached(self) -> bool:
        return await self.spent_today() >= self.cap_usd

    async def record(
        self,
        model: str,
        usage: TokenUsage,
        cost: float,
        outcome: Outcome,
        latency_ms: int | None,
    ) -> None:
        await self.spent_today()  # garante o dia carregado antes de somar
        now = self._clock.now()
        await self._db.execute(
            "INSERT INTO llm_usage (ts, day, model, input_tokens, output_tokens, "
            "cache_read_tokens, cache_write_tokens, cost_usd, latency_ms, outcome) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                now.isoformat(),
                self._today(),
                model,
                usage.input_tokens,
                usage.output_tokens,
                usage.cache_read_tokens,
                usage.cache_write_tokens,
                cost,
                latency_ms,
                outcome,
            ),
        )
        self._total += cost
