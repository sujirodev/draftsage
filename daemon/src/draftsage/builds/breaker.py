# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Circuit breaker por fonte (spec 01 RF-22)."""

from __future__ import annotations

from typing import Literal

from draftsage.core.clock import Clock

BreakerState = Literal["closed", "open", "half_open"]


class CircuitBreaker:
    """Abre apos `threshold` falhas seguidas (ou na hora, com `trip=True`).

    Aberto, recusa chamadas por `open_s` segundos; depois fica meio aberto e deixa passar uma
    tentativa: sucesso fecha, falha reabre.
    """

    def __init__(self, clock: Clock, threshold: int = 3, open_s: float = 120.0) -> None:
        self._clock = clock
        self._threshold = threshold
        self._open_s = open_s
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> BreakerState:
        if self._opened_at is None:
            return "closed"
        if self._clock.monotonic() - self._opened_at >= self._open_s:
            return "half_open"
        return "open"

    def allow(self) -> bool:
        return self.state != "open"

    def record_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def record_failure(self, *, trip: bool = False) -> None:
        half_open = self.state == "half_open"
        self._failures += 1
        if trip or half_open or self._failures >= self._threshold:
            self._opened_at = self._clock.monotonic()
