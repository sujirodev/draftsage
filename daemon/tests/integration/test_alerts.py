# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Alertas do client contra o FakeLcu: partida pendente, queda na champ select e recusas."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio

from draftsage.core.events import Toast
from draftsage.lcu.wamp import topic_for
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import PHASE, SESSION, Running, running_daemon, seed, session, until

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def d(tmp_path: Path) -> AsyncIterator[Running]:
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake) as running:
            alerts = running.core.alerts
            alerts.game_running = lambda: False
            alerts.reconnect_grace_s = 0.3
            alerts.tick_s = 0.05
            yield running


async def next_toast(sub: Any, within: float = 5.0) -> Toast:
    async with asyncio.timeout(within):
        while True:
            ev = await sub.get()
            if isinstance(ev, Toast):
                return ev


async def test_reconnect_sem_jogo_vira_toast_estado_e_diagnostics(d: Running) -> None:
    with d.core.ctx.bus.subscribe(["toast"]) as sub:
        await d.fake.emit(PHASE, "Update", "Reconnect")
        toast = await next_toast(sub)
    assert toast.level == "error" and "Partida pendente" in toast.message
    state = (await d.api.get("/v1/state")).json()
    assert [a["code"] for a in state["health"]["alerts"]] == ["reconnect_pending"]
    diag = (await d.api.get("/v1/diagnostics")).json()
    assert diag["alerts"]["active"][0]["code"] == "reconnect_pending"
    # O daemon so avisa: nenhuma escrita (nada de reconnect nem dismiss).
    assert d.fake.writes == []
    await d.fake.emit(PHASE, "Update", "None")
    await until(lambda: not d.core.alerts.alerts)
    state = (await d.api.get("/v1/state")).json()
    assert state["health"]["alerts"] == []


async def test_queda_da_lcu_na_champ_select(d: Running) -> None:
    await d.fake.emit(PHASE, "Update", "ChampSelect")
    await d.fake.emit(SESSION, "Update", session())
    await until(lambda: d.core.ctx.state.snapshot.champ_select is not None)
    await asyncio.sleep(0.1)
    with d.core.ctx.bus.subscribe(["toast"]) as sub:
        await d.fake.drop_clients()
        lost = await next_toast(sub)
        back = await next_toast(sub, 10)
    assert lost.level == "error" and "caiu durante a selecao" in lost.message
    assert back.level == "info"
    await d.fake.wait_subscribed(topic_for(SESSION))
    assert d.core.alerts.alerts == {}


async def test_auto_import_sem_espaco_de_runas_vira_toast(d: Running) -> None:
    d.fake.set("/lol-perks/v1/inventory", {"canAddCustomPage": False, "ownedPageCount": 2})
    with d.core.ctx.bus.subscribe(["toast"]) as sub:
        await d.fake.emit(PHASE, "Update", "ChampSelect")
        await d.fake.emit(SESSION, "Update", session(champion=103, completed=True))
        toast = await next_toast(sub)
    assert toast.level == "error"
    assert toast.message.startswith("Runas: Sem espaco para pagina de runas")


async def test_falha_de_escrita_vira_mensagem_clara(d: Running) -> None:
    d.fake.write_responses[("PATCH", "/lol-champ-select/v1/session/my-selection")] = (
        500,
        {"message": "erro interno"},
    )
    with d.core.ctx.bus.subscribe(["toast"]) as sub:
        await d.fake.emit(PHASE, "Update", "ChampSelect")
        await d.fake.emit(SESSION, "Update", session(champion=103, completed=True))
        toast = await next_toast(sub)
    assert toast.message == (
        "Feiticos: O client do League recusou a gravacao (HTTP 500): erro interno."
    )
