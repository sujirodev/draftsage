# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Modelos do advisor: saida estruturada do Claude, contexto de entrada e resultado."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from draftsage.rules.ranker import ActionType, Ranked, RankInput, SuggestionItem, Suggestions

FallbackReason = Literal[
    "no_candidates",
    "deadline",
    "spend_cap_reached",
    "timeout",
    "refusal",
    "invalid_output",
    "error",
]


class AdvisorChoice(BaseModel):
    """Sem limites no schema: o structured output nao garante minItems/maxItems e a
    validacao local (ranker.sanitize + corte em 3) vale de qualquer jeito."""

    model_config = ConfigDict(extra="forbid")

    champion_id: int = Field(description="Id de um campeao da lista de candidatos")
    reason: str = Field(description="Motivo curto em pt-BR, baseado nos numeros recebidos")


class AdvisorOutput(BaseModel):
    """`output_format` do `messages.parse`."""

    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(description="Explicacao curta em pt-BR (ate 3 frases)")
    choices: list[AdvisorChoice] = Field(description="Ate 3 campeoes, do melhor para o pior")


@dataclass(frozen=True)
class AdvisorContext:
    """O que a feature/API entrega ao advisor. So ids e numeros, nunca nomes de conta."""

    action_type: ActionType
    rank_input: RankInput
    champ_select_id: str = ""
    for_action_id: int | None = None
    position: str | None = None
    ally_champion_ids: tuple[int, ...] = ()
    enemy_champion_ids: tuple[int, ...] = ()
    banned_champion_ids: tuple[int, ...] = ()
    time_left_ms: int | None = None  # adjustedTimeLeftInPhase ja descontado o tempo decorrido
    mode: str = "rift"  # rift | aram | arena | outro (AJ-25)
    partner_champion_ids: tuple[int, ...] = ()  # Arena: campeoes (lock ou hover) do trio
    # Candidatos ja ranqueados por regra propria do modo (Arena); None = rank(rank_input).
    ranked: tuple[Ranked, ...] | None = None


@dataclass(frozen=True)
class AdvisorReply:
    """Resposta normalizada do `AdvisorClient` (real ou falso)."""

    parsed: AdvisorOutput | None
    stop_reason: str | None
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    fallback_model: str | None = None  # modelo que serviu via `fallbacks`, se houve troca
    cost_usd: float | None = None  # custo informado pelo backend (claude_cli); None = calcular


@dataclass(frozen=True)
class AdvisorResult:
    suggestions: Suggestions
    explanation: str
    model: str
    latency_ms: int
    fallback_used: bool
    fallback_reason: FallbackReason | None = None
    items_from_advisor: list[SuggestionItem] = field(default_factory=list)

    @property
    def proposal(self) -> SuggestionItem | None:
        """Primeira escolha valida do Claude; segue o pipeline de validacao da API."""
        return self.items_from_advisor[0] if self.items_from_advisor else None
