# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Replay da fila real gravada em 2026-12-22 (ready-check que nao foi aceito ao vivo)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from tests.fake_lcu.app import FakeLcu, serve
from tests.fake_lcu.replay import replay
from tests.fake_lcu.scenario import load
from tests.integration.harness import READY_CHECK, Running, running_daemon, seed, until

pytestmark = pytest.mark.asyncio

ACCEPT = "/lol-matchmaking/v1/ready-check/accept"
ACK = {"enabled": True, "ack_risk": True, "ack_text_version": 1}
SCENARIO = "real_queue_ready_check.jsonl"


async def _ligar(d: Running) -> None:
    opts = {"auto_accept_opts": {"min_delay_ms": 100, "max_delay_ms": 300}}
    assert (await d.api.patch("/v1/config", json={"features": opts})).status_code == 200
    assert (await d.api.put("/v1/features/auto_accept", json=ACK)).status_code == 200


def _accepts(d: Running) -> list[dict[str, object]]:
    return [w for w in d.writes() if w["uri"] == ACCEPT]


async def test_replay_fila_real_aceita_ready_check(tmp_path: Path) -> None:
    async with serve(FakeLcu()) as fake:
        seed(fake)
        fake.set("/lol-gameflow/v1/gameflow-phase", "Lobby")
        async with running_daemon(tmp_path, fake, features={"auto_import": False}) as d:
            await _ligar(d)
            # 33 s de gravacao em ~3,3 s; o ready-check dura ~1,3 s nessa velocidade.
            await replay(fake, load(SCENARIO), speed=10)
            await until(lambda: bool(_accepts(d)), within=2)
            assert _accepts(d) == [{"method": "POST", "uri": ACCEPT, "body": None}]


async def test_ready_check_sem_evento_wamp_ainda_aceita(tmp_path: Path) -> None:
    """Sintoma ao vivo: a fase ReadyCheck chegou, o evento do ready-check nao chegou as features.

    Antes da correcao o pipeline nunca recebia a proposta; agora a entrada na fase le o
    ready-check por GET.
    """
    async with serve(FakeLcu()) as fake:
        seed(fake)
        fake.set("/lol-gameflow/v1/gameflow-phase", "Lobby")
        async with running_daemon(tmp_path, fake, features={"auto_import": False}) as d:
            await _ligar(d)
            await replay(fake, load(SCENARIO), speed=10, mute=[READY_CHECK])
            await until(lambda: bool(_accepts(d)), within=2)
            await asyncio.sleep(0.3)
            assert len(_accepts(d)) == 1
