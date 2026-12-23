# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Cenario fila -> ready check -> champ select -> lock -> InProgress (CA-02, CA-03) e automacoes."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from draftsage.features.base import FEATURES
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import (
    ITEM_SETS,
    PHASE,
    PICKABLE,
    READY_CHECK,
    SESSION,
    Running,
    running_daemon,
    seed,
    session,
    until,
)

pytestmark = pytest.mark.asyncio

READY = {"state": "InProgress", "playerResponse": "None", "timer": 3}


async def play_until_lock(d: Running, champion: int = 103) -> None:
    for phase in ("Lobby", "Matchmaking", "ReadyCheck"):
        await d.fake.emit(PHASE, "Update", phase)
    await d.fake.emit(READY_CHECK, "Update", READY)
    await asyncio.sleep(0.3)
    await d.fake.emit(READY_CHECK, "Update", {**READY, "state": "EveryoneReady"})
    await d.fake.emit(PHASE, "Update", "ChampSelect")
    await d.fake.emit(PICKABLE, "Update", [1, 103, 157, 238])
    await d.fake.emit(SESSION, "Update", session())
    await d.fake.emit(SESSION, "Update", session(champion=champion))
    await until(lambda: d.core.ctx.state.snapshot.builds["status"] == "ready")
    await d.fake.emit(
        SESSION, "Update", session(champion=champion, completed=True, in_progress=False)
    )
    await until(lambda: (d.core.ctx.state.snapshot.champ_select or {}).get("locked") is True)


def has_completed(w: dict[str, Any]) -> bool:
    return isinstance(w["body"], dict) and "completed" in w["body"]


async def test_ca02_padrao_so_importa_depois_do_lock(tmp_path: Path) -> None:
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake) as d:
            await play_until_lock(d)
            assert d.writes() == []  # nada antes do lock
            await until(lambda: any(w["uri"] == ITEM_SETS for w in d.writes()))
            await until(lambda: len(d.writes()) == 4)
            build = d.core.ctx.state.snapshot.builds["current"]
            assert build["champion_id"] == 103
            await d.fake.emit(PHASE, "Update", "InProgress")
            await until(lambda: d.core.ctx.state.snapshot.gameflow.phase == "InProgress")
            await asyncio.sleep(0.3)
            writes = d.writes()
            uris = [(w["method"], w["uri"]) for w in writes]
            assert sorted(uris) == sorted(
                [
                    ("POST", "/lol-perks/v1/pages"),
                    ("PUT", "/lol-perks/v1/currentpage"),
                    ("PATCH", "/lol-champ-select/v1/session/my-selection"),
                    ("PUT", ITEM_SETS),
                ]
            )
            assert not any("ready-check" in w["uri"] for w in writes)
            assert not any(has_completed(w) for w in writes)
            # Reimport do mesmo lock nao repete (idempotencia por champSelectId+campeao+parte).
            await d.fake.emit(PHASE, "Update", "ChampSelect")
            await d.fake.emit(
                SESSION, "Update", session(champion=103, completed=True, in_progress=False)
            )
            await asyncio.sleep(0.3)
            assert len(d.writes()) == 4


async def test_ca03_tudo_desligado_zero_escritas(tmp_path: Path) -> None:
    off = {f.id: False for f in FEATURES}
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake, features=off) as d:
            assert d.core.ctx.settings.features.read_only is False
            await play_until_lock(d)
            await asyncio.sleep(0.5)
            await d.fake.emit(PHASE, "Update", "InProgress")
            await asyncio.sleep(0.3)
            assert d.writes() == []


async def test_automacoes_com_ack_aceitam_e_travam(tmp_path: Path) -> None:
    ack = {"enabled": True, "ack_risk": True, "ack_text_version": 1}
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake, features={"auto_import": False}) as d:
            opts = {
                "auto_accept_opts": {"min_delay_ms": 50, "max_delay_ms": 50},
                "pick_ban_auto_opts": {"act_before_end_ms": 29_900, "ban_priority": [555]},
            }
            assert (await d.api.patch("/v1/config", json={"features": opts})).status_code == 200
            for fid in ("auto_accept", "auto_ban", "auto_lock"):
                r = await d.api.put(f"/v1/features/{fid}", json=ack)
                assert r.status_code == 200, r.text

            await d.fake.emit(PHASE, "Update", "ReadyCheck")
            await d.fake.emit(READY_CHECK, "Update", READY)
            await until(lambda: any(w["uri"].endswith("/accept") for w in d.writes()))
            assert d.writes()[0] == {
                "method": "POST",
                "uri": "/lol-matchmaking/v1/ready-check/accept",
                "body": None,
            }

            await d.fake.emit(PHASE, "Update", "ChampSelect")
            await d.fake.emit(SESSION, "Update", session(action_type="ban"))
            await until(lambda: len(d.writes()) == 2)
            assert d.writes()[1]["body"] == {"championId": 555, "completed": True}

            await d.fake.emit(SESSION, "Update", session(cs_id="cs-2", champion=157))
            await until(lambda: len(d.writes()) == 3)
            assert d.writes()[2] == {
                "method": "PATCH",
                "uri": "/lol-champ-select/v1/session/actions/7",
                "body": {"championId": 157, "completed": True},
            }
            # Mesma action de novo: nao repete.
            await d.fake.emit(SESSION, "Update", session(cs_id="cs-2", champion=157))
            await asyncio.sleep(0.3)
            assert len(d.writes()) == 3
