# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Tipos comuns das features e ponto de injecao do ranqueador.

O `Ranker` padrao e `features/advisor_feature.AdvisorFeature` (rules/ + llm/); testes injetam
outro por `build_core(ranker=...)`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

Risk = Literal["low", "automation"]
ActionType = Literal["pick", "ban"]


@dataclass(frozen=True)
class FeatureSpec:
    id: str
    risk: Risk = "low"
    requires: str | None = None  # "ack" ou "anthropic_api_key"


FEATURES: tuple[FeatureSpec, ...] = (
    FeatureSpec("runes"),
    FeatureSpec("spells"),
    FeatureSpec("item_sets"),
    FeatureSpec("auto_import"),
    FeatureSpec("pick_ban_suggest"),
    FeatureSpec("hover_on_click"),
    FeatureSpec("matchup"),
    FeatureSpec("advisor", requires="anthropic_api_key"),
    FeatureSpec("auto_accept", "automation", "ack"),
    FeatureSpec("auto_ban", "automation", "ack"),
    FeatureSpec("auto_lock", "automation", "ack"),
    FeatureSpec("auto_accept_invites", "automation", "ack"),
)
AUTOMATIONS = frozenset(f.id for f in FEATURES if f.risk == "automation")


class Suggestion(BaseModel):
    """Item de `suggestions.items` (00-visao-geral secao 4)."""

    model_config = ConfigDict(frozen=True)

    champion_id: int = Field(gt=0)
    score: float
    reason: str
    source: Literal["ranker", "advisor"] = "ranker"


class Ranker(Protocol):
    """Ranqueador de pick/ban (rules/ranker.py).

    `champ_select` e a fatia `champ_select` do estado (spec 01 4.4); `candidates` ja vem
    filtrado por pickable (pick) ou bannable (ban). Devolve no maximo `limit` itens.
    """

    async def suggest(
        self,
        champ_select: dict[str, Any],
        action_type: ActionType,
        candidates: Sequence[int],
        *,
        limit: int = 3,
    ) -> list[Suggestion]: ...
