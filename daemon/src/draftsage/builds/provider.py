# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Interface BuildProvider e erros comuns das fontes (spec 01 RF-21)."""

from __future__ import annotations

from typing import Protocol

from draftsage import __version__
from draftsage.builds.models import BuildModel, Position, Skill


class ProviderError(Exception):
    """Falha da fonte (rede, HTTP, payload inesperado). Conta para o breaker.

    `trip=True`: formato mudou (ex.: endpoint invalido); abre o breaker na hora.
    """

    def __init__(self, *args: object, trip: bool = False) -> None:
        super().__init__(*args)
        self.trip = trip


class NoBuildData(ProviderError):
    """A fonte respondeu, mas nao tem dados para o pedido. Nao conta para o breaker."""


class ProviderUnavailable(Exception):
    """Nenhuma fonte entregou build (API: 503 provider_unavailable)."""


class BuildProvider(Protocol):
    name: str
    supports_patch: bool  # aceita patch anterior (fallback de amostra, RF-25)

    async def get_build(
        self,
        champion_id: int,
        position: Position | None,  # None na cadeia de ARAM (AJ-25)
        tier: str,
        patch: str,
        vs_champion_id: int | None = None,
    ) -> BuildModel: ...


def user_agent(template: str) -> str:
    return template.replace("<versao>", __version__)


def skills_from_digits(digits: str) -> list[Skill]:
    """'2131...' (1=Q, 2=W, 3=E, 4=R) -> ['W', 'Q', 'E', ...]."""
    letters: dict[str, Skill] = {"1": "Q", "2": "W", "3": "E", "4": "R"}
    try:
        return [letters[d] for d in digits]
    except KeyError as e:
        raise ProviderError(f"ordem de skills invalida: {digits!r}") from e


def unique(ids: list[int], exclude: list[int] | None = None) -> list[int]:
    seen = set(exclude or [])
    out: list[int] = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out
