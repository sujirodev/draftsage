# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""BuildModel normalizado (spec 01 secao 4.5)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Position = Literal["top", "jungle", "middle", "bottom", "utility"]  # valores da LCU
Skill = Literal["Q", "W", "E", "R"]
POSITIONS: tuple[Position, ...] = ("top", "jungle", "middle", "bottom", "utility")
BuildMode = Literal["rift", "aram"]  # Arena nao tem BuildModel (sem runas): builds/arena.py


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Runes(_Frozen):
    primary_style_id: int
    sub_style_id: int
    perk_ids: list[int] = Field(min_length=9, max_length=9)

    @model_validator(mode="after")
    def _styles_differ(self) -> Runes:
        if self.primary_style_id == self.sub_style_id:
            raise ValueError("estilo primario e secundario iguais")
        return self


class Items(_Frozen):
    start: list[int] = Field(default_factory=list)
    core: list[int] = Field(min_length=1)
    situational: list[int] = Field(default_factory=list)


class BuildStats(_Frozen):
    games: int = Field(ge=0)
    win_rate: float = Field(ge=0, le=1)
    pick_rate: float | None = Field(default=None, ge=0, le=1)


class BuildModel(_Frozen):
    champion_id: int = Field(gt=0)
    position: Position | None  # None no ARAM (sem rota)
    patch: str = Field(pattern=r"^\d+\.\d+$")
    tier: str
    vs_champion_id: int | None = None
    runes: Runes
    spells: list[int] = Field(min_length=2, max_length=2)
    items: Items
    skill_order: list[Skill] = Field(max_length=18)
    stats: BuildStats
    source: str
    low_sample: bool = False
    mode: BuildMode = "rift"  # AJ-25: build de ARAM (mapa 12) ou de Summoner's Rift
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
