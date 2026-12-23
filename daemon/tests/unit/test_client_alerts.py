# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""ClientAlerts: partida pendente, LCU caindo na champ select e recusas que viram toast."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime

import pytest
import pytest_asyncio

from draftsage.config.settings import Paths, Settings
from draftsage.core import reducers
from draftsage.core.events import ActionRejected, Toast
from draftsage.core.supervisor import Context
from draftsage.features.client_alerts import ClientAlerts

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 12, 22, tzinfo=UTC)


async def until(pred: Callable[[], bool], within: float = 3.0) -> None:
    async with asyncio.timeout(within):
        while not pred():  # noqa: ASYNC110 - polling de teste
            await asyncio.sleep(0.01)


class Game:
    def __init__(self) -> None:
        self.running = False

    def __call__(self) -> bool:
        return self.running


@pytest_asyncio.fixture
async def env(paths: Paths) -> AsyncIterator[tuple[Context, ClientAlerts, Game, list[Toast]]]:
    ctx = Context(settings=Settings(), paths=paths)
    game = Game()
    alerts = ClientAlerts(game, reconnect_grace_s=0.2, tick_s=0.02, repeat_s=30)
    toasts: list[Toast] = []
    sub = ctx.bus.subscribe(["toast"])

    async def collect() -> None:
        async for ev in sub:
            assert isinstance(ev, Toast)
            toasts.append(ev)

    tasks = [asyncio.create_task(alerts.run(ctx)), asyncio.create_task(collect())]
    await asyncio.sleep(0.05)
    await ctx.state.apply(reducers.connection("connected", NOW, "BR", "16.24"))
    try:
        yield ctx, alerts, game, toasts
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        sub.close()


def health_codes(ctx: Context) -> list[str]:
    return [a["code"] for a in ctx.state.snapshot.health.get("alerts", [])]


async def test_reconnect_sem_jogo_vira_partida_pendente_e_limpa_ao_sair(
    env: tuple[Context, ClientAlerts, Game, list[Toast]],
) -> None:
    ctx, alerts, _, toasts = env
    await ctx.state.apply(reducers.gameflow_phase("Reconnect"))
    await asyncio.sleep(0.1)
    assert alerts.alerts == {}  # ainda dentro da tolerancia
    await until(lambda: "reconnect_pending" in alerts.alerts)
    assert health_codes(ctx) == ["reconnect_pending"]
    await until(lambda: len(toasts) == 1)
    assert toasts[0].level == "error"
    assert "Partida pendente" in toasts[0].message
    await asyncio.sleep(0.1)
    assert len(toasts) == 1  # nao repete enquanto o alerta segue ativo
    await ctx.state.apply(reducers.gameflow_phase("None"))
    await until(lambda: not alerts.alerts)
    assert health_codes(ctx) == []


async def test_reconnect_com_jogo_aberto_nao_alerta(
    env: tuple[Context, ClientAlerts, Game, list[Toast]],
) -> None:
    ctx, alerts, game, toasts = env
    game.running = True
    await ctx.state.apply(reducers.gameflow_phase("Reconnect"))
    await asyncio.sleep(0.4)
    assert alerts.alerts == {} and toasts == []
    game.running = False  # jogo fechou e o client continuou em Reconnect
    await until(lambda: "reconnect_pending" in alerts.alerts)


async def test_lcu_cai_na_champ_select_e_volta(
    env: tuple[Context, ClientAlerts, Game, list[Toast]],
) -> None:
    ctx, alerts, _, toasts = env
    await ctx.state.apply(reducers.gameflow_phase("ChampSelect"))
    await ctx.state.apply(reducers.champ_select({"id": "cs-1"}))
    # Patches de estado coalescem: deixa o servico ver a champ select antes da queda.
    await asyncio.sleep(0.05)
    await ctx.state.apply(reducers.connection("waiting_client", NOW))
    await until(lambda: "lcu_lost_champ_select" in alerts.alerts)
    await until(lambda: len(toasts) == 1)
    assert toasts[0].level == "error"
    await ctx.state.apply(reducers.connection("connected", NOW, "BR", "16.24"))
    await until(lambda: not alerts.alerts)
    await until(lambda: len(toasts) == 2)
    assert toasts[1].level == "info"


async def test_lcu_cai_fora_da_champ_select_nao_alerta(
    env: tuple[Context, ClientAlerts, Game, list[Toast]],
) -> None:
    ctx, alerts, _, toasts = env
    await ctx.state.apply(reducers.connection("waiting_client", NOW))
    await asyncio.sleep(0.1)
    assert alerts.alerts == {} and toasts == []


async def test_recusas_relevantes_viram_toast_sem_repetir(
    env: tuple[Context, ClientAlerts, Game, list[Toast]],
) -> None:
    ctx, _, _, toasts = env

    def rejected(code: str, origin: str, kind: str = "runes") -> ActionRejected:
        return ActionRejected(
            proposal_id="p", kind=kind, reason_code=code, message="Sem espaco.", origin=origin
        )

    await ctx.bus.publish(rejected("no_rune_page_slot", "feature"))
    await ctx.bus.publish(rejected("no_rune_page_slot", "feature"))  # repetida em 30 s
    await ctx.bus.publish(rejected("not_my_turn", "feature", "lock"))  # irrelevante
    await ctx.bus.publish(rejected("lcu_disconnected", "user", "hover"))  # REST ja avisa
    await ctx.bus.publish(rejected("lcu_disconnected", "feature", "spells"))
    await until(lambda: len(toasts) == 2)
    await asyncio.sleep(0.05)
    assert [(t.level, t.message) for t in toasts] == [
        ("error", "Runas: Sem espaco."),
        ("error", "Feiticos: Sem espaco."),
    ]
