# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio
import random
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from draftsage.config.migrations import migrate
from draftsage.config.settings import AutoAcceptOpts, Paths, Settings, load_settings
from draftsage.core.clock import FakeClock
from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionRejectedError, Proposal
from draftsage.features.auto_accept import AutoAccept, pick_delay_ms, skip_reason
from draftsage.features.tasks import TaskSet

PENDING = {"state": "InProgress", "playerResponse": "None", "timer": 0.0}


def test_sorteio_fica_entre_min_e_max_com_seed() -> None:
    rng = random.Random(42)
    delays = [pick_delay_ms(1500, 4500, 2000, 0, rng) for _ in range(500)]
    assert min(delays) >= 1500
    assert max(delays) <= 4500
    assert len(set(delays)) > 100  # variavel de verdade
    again = random.Random(42)
    assert delays[:3] == [pick_delay_ms(1500, 4500, 2000, 0, again) for _ in range(3)]


def test_timer_avancado_corta_o_maximo_pela_margem() -> None:
    rng = random.Random(1)
    # 12 s de janela, 7 s ja passados, 2 s de margem: no maximo 3 s.
    assert all(pick_delay_ms(1500, 4500, 2000, 7000, rng) <= 3000 for _ in range(200))
    # Sem folga para o minimo: usa o limite (abaixo do minimo), nunca passa da janela.
    assert pick_delay_ms(1500, 4500, 2000, 9000, rng) == 1000
    assert pick_delay_ms(1500, 4500, 2000, 11000, rng) == 0


def test_opts_validam_ordem() -> None:
    with pytest.raises(ValidationError):
        AutoAcceptOpts(min_delay_ms=4000, max_delay_ms=1000)
    assert AutoAcceptOpts().model_dump() == {
        "min_delay_ms": 1500,
        "max_delay_ms": 4500,
        "safety_margin_ms": 2000,
    }


def test_delay_ms_antigo_migra_para_faixa(tmp_path: Path) -> None:
    out, changed = migrate(
        {"schema_version": 1, "features": {"auto_accept_opts": {"delay_ms": 2000}}}
    )
    assert changed
    assert out["features"]["auto_accept_opts"] == {"min_delay_ms": 2000, "max_delay_ms": 4500}
    cfg = tmp_path / "config.toml"
    cfg.write_text("schema_version = 1\n[features.auto_accept_opts]\ndelay_ms = 6000\n", "utf-8")
    opts = load_settings(cfg).features.auto_accept_opts
    assert (opts.min_delay_ms, opts.max_delay_ms) == (6000, 6000)
    assert "\ndelay_ms" not in cfg.read_text("utf-8")


class _Registry:
    def __init__(self, active: bool = True) -> None:
        self.on = active

    def active(self, fid: str) -> bool:
        return self.on


class _Pipeline:
    def __init__(self, reject: str | None = None) -> None:
        self.submitted: list[Proposal] = []
        self.reject = reject

    async def submit(self, p: Proposal) -> Any:
        self.submitted.append(p)
        if self.reject:
            raise ActionRejectedError(self.reject, "recusado")


def _feature(
    tmp_path: Path, seed: int, *, active: bool = True, reject: str | None = None
) -> tuple[AutoAccept, FakeClock, _Pipeline]:
    clock = FakeClock()
    ctx = Context(settings=Settings(), paths=Paths(tmp_path), clock=clock)
    pipeline = _Pipeline(reject)
    aa = AutoAccept(ctx, _Registry(active), pipeline, TaskSet(), random.Random(seed))  # type: ignore[arg-type]
    return aa, clock, pipeline


def _last(aa: AutoAccept) -> Any:
    return aa.ctx.state.snapshot.auto_accept["last"]


@pytest.mark.asyncio
async def test_aceita_depois_do_atraso_sorteado(tmp_path: Path) -> None:
    aa, clock, pipeline = _feature(tmp_path, 7)
    expected = pick_delay_ms(1500, 4500, 2000, 0, random.Random(7))
    aa.on_ready_check(PENDING)
    aa.on_ready_check({**PENDING, "timer": 1.0})  # tick nao reagenda
    await asyncio.sleep(0)
    assert clock.pending == 1
    await clock.advance(expected / 1000 - 0.01)
    assert pipeline.submitted == []
    await clock.advance(0.02)
    assert [p.kind for p in pipeline.submitted] == ["accept"]


@pytest.mark.asyncio
async def test_nao_aceita_se_o_ready_check_acabou(tmp_path: Path) -> None:
    aa, clock, pipeline = _feature(tmp_path, 3)
    aa.on_ready_check(PENDING)
    aa.on_ready_check({**PENDING, "playerResponse": "Accepted"})  # o jogador aceitou antes
    await clock.advance(5)
    await asyncio.sleep(0)
    assert pipeline.submitted == []


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        ({**PENDING, "playerResponse": "Accepted"}, "already_accepted"),
        ({**PENDING, "state": "EveryoneReady", "playerResponse": "Accepted"}, "already_accepted"),
        ({**PENDING, "state": "StrangerNotReady", "playerResponse": "Declined"}, "declined"),
        ({**PENDING, "state": "Invalid"}, "ready_check_over"),
        (None, "ready_check_over"),
    ],
)
def test_aj10_motivo_do_pulo(data: Any, reason: str) -> None:
    assert skip_reason(data) == reason


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("after", "reason"),
    [
        ({**PENDING, "playerResponse": "Accepted"}, "already_accepted"),
        ({**PENDING, "playerResponse": "Declined"}, "declined"),
        (None, "ready_check_over"),
    ],
)
async def test_aj10_pulo_publica_motivo_no_estado(tmp_path: Path, after: Any, reason: str) -> None:
    aa, clock, pipeline = _feature(tmp_path, 3)
    aa.on_ready_check(PENDING)
    await asyncio.sleep(0)
    last = _last(aa)
    assert (last["outcome"], last["reason"], last["episode"]) == ("scheduled", None, 1)
    assert last["delay_ms"] == pick_delay_ms(1500, 4500, 2000, 0, random.Random(3))
    aa.on_ready_check(after)
    await clock.advance(5)
    await asyncio.sleep(0)
    assert pipeline.submitted == []
    assert (_last(aa)["outcome"], _last(aa)["reason"]) == ("skipped", reason)


@pytest.mark.asyncio
async def test_aj10_aceite_e_recusa_publicados(tmp_path: Path) -> None:
    aa, clock, _ = _feature(tmp_path, 1)
    aa.on_ready_check(PENDING)
    await asyncio.sleep(0)
    await clock.advance(5)
    await asyncio.sleep(0)
    assert (_last(aa)["outcome"], _last(aa)["reason"]) == ("accepted", None)

    aa, clock, _ = _feature(tmp_path, 1, reject="read_only")
    aa.on_ready_check(PENDING)
    await asyncio.sleep(0)
    await clock.advance(5)
    await asyncio.sleep(0)
    assert (_last(aa)["outcome"], _last(aa)["reason"]) == ("rejected", "read_only")


@pytest.mark.asyncio
async def test_aj10_feature_desligada_publica_motivo(tmp_path: Path) -> None:
    aa, _, pipeline = _feature(tmp_path, 1, active=False)
    assert _last(aa) is None
    aa.on_ready_check(PENDING)
    await asyncio.sleep(0)
    assert pipeline.submitted == []
    assert (_last(aa)["outcome"], _last(aa)["reason"]) == ("skipped", "feature_inactive")
