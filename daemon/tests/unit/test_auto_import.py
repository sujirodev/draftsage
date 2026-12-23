# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Import automatico com troca de rota depois do lock (AJ-06, revisao do lote 1)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from draftsage.config.settings import Paths, Settings
from draftsage.core.supervisor import Context
from draftsage.features.auto_import import AutoImport
from draftsage.features.tasks import TaskSet


class _Registry:
    def active(self, fid: str) -> bool:
        return True

    def active_in(self, fid: str, mode: object) -> bool:
        return True


class _Builds:
    def __init__(self) -> None:
        self.gates: dict[str, asyncio.Event] = {}

    async def get(self, champion: int, position: str | None = None, mode: str = "rift") -> Any:
        gate = self.gates.get(str(position))
        if gate is not None:
            await gate.wait()
        return SimpleNamespace(
            champion_id=champion,
            position=position,
            mode=mode,
            model_dump=lambda mode="json": {"champion_id": champion, "position": position},
        )

    async def proposals(self, build: Any, parts: Any, origin: str, prefix: str) -> list[Any]:
        return [
            (p, SimpleNamespace(part=p, position=build.position, champion=build.champion_id))
            for p in parts
        ]


class _Pipeline:
    def __init__(self) -> None:
        self.applied: list[tuple[str, str]] = []
        self.champions: list[int] = []

    async def submit(self, p: Any) -> None:
        self.applied.append((p.position, p.part))
        self.champions.append(p.champion)
        await asyncio.sleep(0)


def _cs(position: str) -> dict[str, Any]:
    return {"id": "cs1", "my_position": position, "my_champion_id": 412, "locked": True}


async def _settle() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


def _feature(tmp_path: Path) -> tuple[AutoImport, _Builds, _Pipeline, TaskSet]:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    builds, pipeline, tasks = _Builds(), _Pipeline(), TaskSet()
    feat = AutoImport(ctx, _Registry(), pipeline, builds, tasks)  # type: ignore[arg-type]
    return feat, builds, pipeline, tasks


@pytest.mark.asyncio
async def test_voltar_para_a_rota_anterior_reaplica_a_build_dela(tmp_path: Path) -> None:
    feat, _, pipeline, tasks = _feature(tmp_path)
    for position in ("top", "middle", "top"):
        feat.on_champ_select(_cs(position))
        await _settle()
    # A ultima escrita de cada parte tem que ser da rota atual (top), nao da middle.
    last = {part: pos for pos, part in pipeline.applied}
    assert last == {"runes": "top", "spells": "top", "items": "top"}
    feat.on_champ_select(_cs("top"))  # mesma rota de novo: nada
    await _settle()
    assert len(pipeline.applied) == 9
    await tasks.cancel_all()


@pytest.mark.asyncio
async def test_import_da_rota_antiga_nao_escreve_depois_da_troca(tmp_path: Path) -> None:
    feat, builds, pipeline, tasks = _feature(tmp_path)
    builds.gates["top"] = asyncio.Event()
    feat.on_champ_select(_cs("top"))  # busca da build top demora
    await _settle()
    feat.on_champ_select(_cs("middle"))
    feat.on_champ_select(_cs("top"))  # volta antes da busca terminar
    await _settle()
    builds.gates["top"].set()
    await _settle()
    # Uma aplicacao so da rota top, sem duplicar.
    assert sorted(pipeline.applied) == [("top", "items"), ("top", "runes"), ("top", "spells")]
    await tasks.cancel_all()


@pytest.mark.asyncio
async def test_import_interrompido_pela_sessao_sumir_reaplica_quando_ela_volta(
    tmp_path: Path,
) -> None:
    feat, builds, pipeline, tasks = _feature(tmp_path)
    builds.gates["top"] = asyncio.Event()
    feat.on_champ_select(_cs("top"))
    await _settle()
    feat.on_champ_select(None)  # sessao some no meio da busca (reconexao)
    builds.gates["top"].set()
    await _settle()
    assert pipeline.applied == []
    feat.on_champ_select(_cs("top"))
    await _settle()
    feat.on_champ_select(_cs("top"))
    await _settle()
    assert sorted(pipeline.applied) == [("top", "items"), ("top", "runes"), ("top", "spells")]
    await tasks.cancel_all()


@pytest.mark.asyncio
async def test_revisao_aram_voltar_ao_campeao_anterior_reaplica_a_build_dele(
    tmp_path: Path,
) -> None:
    """ARAM (cenario 05): troca 136 -> 25 e depois de volta para 136 (banco ou troca com aliado).
    As runas no client sao as do 25; a volta tem de reaplicar a build do 136."""
    feat, _, pipeline, tasks = _feature(tmp_path)
    for champion in (136, 25, 136):
        cs = {"id": "cs5", "mode": "aram", "my_champion_id": champion, "locked": True}
        feat.on_champ_select(cs)
        await _settle()
    assert pipeline.champions == [136] * 3 + [25] * 3 + [136] * 3
    await tasks.cancel_all()
