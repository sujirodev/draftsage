# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Dados do confronto (spec 05 secao 4.2): opcoes de runas e arsenal com WR por slot.

Taxas em fracao 0..1; `win_rate`/`games` nulos quando a fonte nao da (Mobalytics por item).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from draftsage.builds.models import Position

Basis = Literal["page", "keystone"]
Scope = Literal["matchup", "general"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Stat(_Frozen):
    win_rate: float | None = Field(default=None, ge=0, le=1)
    games: int | None = Field(default=None, ge=0)


class ItemStat(Stat):
    item_id: int


class ItemSetStat(Stat):
    item_ids: list[int] = Field(min_length=1)


class StartPick(ItemSetStat):
    alternatives: list[ItemSetStat] = Field(default_factory=list)


class BootsPick(ItemStat):
    slot: int | None = None  # posicao da bota na ordem de compra (1..)
    alternatives: list[ItemStat] = Field(default_factory=list)


class CoreSlot(ItemStat):
    slot: int = Field(ge=1)
    pick_rate: float | None = Field(default=None, ge=0, le=1)
    alternatives: list[ItemStat] = Field(default_factory=list)
    low_sample: bool = False


class Arsenal(_Frozen):
    source: str
    start: StartPick | None = None
    boots: BootsPick | None = None
    core_order: list[CoreSlot] = Field(default_factory=list)
    situational: list[ItemStat] = Field(default_factory=list)


class PerkStat(Stat):
    perk_id: int


class RuneOption(Stat):
    id: str
    label: str
    primary_style_id: int
    sub_style_id: int
    perk_ids: list[int] = Field(min_length=9, max_length=9)
    basis: Basis
    source: str
    perks: list[PerkStat] = Field(default_factory=list)
    low_sample: bool = False

    @model_validator(mode="after")
    def _styles_differ(self) -> RuneOption:
        if self.primary_style_id == self.sub_style_id:
            raise ValueError("estilo primario e secundario iguais")
        return self


class MatchupData(_Frozen):
    champion_id: int = Field(gt=0)
    vs_champion_id: int = Field(gt=0)
    position: Position
    scope: Scope = "matchup"
    source: str
    patch: str
    tier: str
    summary: Stat = Field(default_factory=Stat)
    low_sample: bool = False
    runes_options: list[RuneOption] = Field(default_factory=list)
    arsenal: Arsenal | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def pct(value: float) -> float:
    """Porcentagem da fonte (49.45) -> fracao (0.4945)."""
    return round(value / 100, 4)


def ratio(win: int, play: int) -> float | None:
    return round(win / play, 4) if play else None
