# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Ranqueador e advisor ligados as features: sugestoes no estado, /v1/advisor/ask e segredo."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from anthropic.types.beta import BetaMessageParam, BetaTextBlockParam

from draftsage.config.settings import AdvisorSettings
from draftsage.core.events import AdvisorAnswered
from draftsage.features.advisor_feature import MASTERY_URI
from draftsage.llm.schemas import AdvisorChoice, AdvisorOutput, AdvisorReply
from tests.conftest import MemoryKeyring
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import PHASE, SESSION, Running, running_daemon, seed, session, until

pytestmark = pytest.mark.asyncio

KEY = "sk-ant-teste-123"
MASTERY = [
    {"championId": 238, "championPoints": 300_000},
    {"championId": 103, "championPoints": 90_000},
    {"championId": 157, "championPoints": 1_000},
]


class FakeAnthropic:
    def __init__(self) -> None:
        self.calls = 0

    async def parse(
        self,
        *,
        model: str,
        system: list[BetaTextBlockParam],
        messages: list[BetaMessageParam],
        max_tokens: int,
    ) -> AdvisorReply:
        self.calls += 1
        out = AdvisorOutput(
            explanation="Ahri e segura contra a composicao inimiga.",
            choices=[AdvisorChoice(champion_id=103, reason="conforto e meta")],
        )
        return AdvisorReply(parsed=out, stop_reason="end_turn", model=model, input_tokens=100)

    async def check_model(self, model: str) -> None:
        return None


def suggestions(d: Running) -> dict[str, Any]:
    return d.core.ctx.state.snapshot.suggestions or {}


async def champ_select(d: Running) -> None:
    await d.fake.emit(PHASE, "Update", "ChampSelect")
    await d.fake.emit(SESSION, "Update", session())
    await until(lambda: bool(suggestions(d).get("items")))


async def test_ranqueador_padrao_usa_pool_da_maestria(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    async with serve(FakeLcu()) as fake:
        seed(fake)
        fake.set(MASTERY_URI, MASTERY)
        async with running_daemon(tmp_path, fake) as d:
            await d.core.advisor.configure()
            await champ_select(d)
            sug = suggestions(d)
            assert sug["action_type"] == "pick" and sug["for_action_id"] == 7
            items = sug["items"]
            assert [i["champion_id"] for i in items] == [238, 103, 157]
            assert {i["source"] for i in items} == {"ranker"}
            assert "no seu pool" in items[0]["reason"]
            assert d.core.ctx.state.snapshot.advisor["status"] == "disabled"
            r = await d.api.post("/v1/advisor/ask", json={"question": "quem escolho?"})
            assert r.status_code == 503
            assert r.json()["error"]["code"] == "advisor_unavailable"
            assert d.writes() == []


async def test_advisor_com_chave_refina_e_responde(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    client = FakeAnthropic()

    def factory(key: str, cfg: AdvisorSettings) -> FakeAnthropic:
        assert key == KEY
        return client

    async with serve(FakeLcu()) as fake:
        seed(fake)
        fake.set(MASTERY_URI, MASTERY)
        async with running_daemon(
            tmp_path, fake, features={"advisor": True}, advisor_client=factory
        ) as d:
            r = await d.api.put("/v1/secrets/anthropic", json={"api_key": KEY})
            assert r.json() == {"stored": True}
            adv = d.core.ctx.state.snapshot.advisor
            assert adv["status"] == "ready" and adv["key"] == "configured"
            await champ_select(d)
            items = suggestions(d)["items"]
            assert items[0]["champion_id"] == 103
            assert items[0]["reason"] == "conforto e meta"
            assert items[0]["source"] == "advisor"
            assert [i["source"] for i in items[1:]] == ["ranker", "ranker"]

            with d.core.ctx.bus.subscribe(["advisor.result"]) as sub:
                r = await d.api.post("/v1/advisor/ask", json={"question": "quem escolho?"})
                ev = await asyncio.wait_for(sub.get(), 2)
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["fallback_used"] is False
            assert body["proposal"]["champion_id"] == 103
            assert body["explanation"].startswith("Ahri")
            assert isinstance(ev, AdvisorAnswered) and ev.result == body
            assert d.core.ctx.state.snapshot.advisor["spend_today_usd"] > 0
            assert d.writes() == []  # a proposta nao vira escrita sozinha

            r = await d.api.put("/v1/features/advisor", json={"enabled": False})
            assert r.status_code == 200
            assert d.core.ctx.state.snapshot.advisor["status"] == "disabled"
            assert (await d.api.delete("/v1/secrets/anthropic")).json() == {"stored": False}
            assert d.core.ctx.state.snapshot.advisor["key"] == "missing"


async def test_ca16_teto_atingido_ask_recusa_e_sugestoes_seguem(
    tmp_path: Path, memory_keyring: MemoryKeyring
) -> None:
    client = FakeAnthropic()
    memory_keyring.store[("draftsage", "anthropic_api_key")] = KEY
    async with serve(FakeLcu()) as fake:
        seed(fake)
        fake.set(MASTERY_URI, MASTERY)
        async with running_daemon(
            tmp_path, fake, features={"advisor": True}, advisor_client=lambda k, c: client
        ) as d:
            cfg = d.core.ctx.settings.advisor.model_copy(update={"daily_cap_usd": 0.0})
            d.core.ctx.settings = d.core.ctx.settings.model_copy(update={"advisor": cfg})
            await d.core.advisor.configure()
            assert d.core.ctx.state.snapshot.advisor["status"] == "spend_cap_reached"
            await champ_select(d)
            r = await d.api.post("/v1/advisor/ask", json={})
            assert r.status_code == 503
            assert r.json()["error"]["code"] == "spend_cap_reached"
            assert {i["source"] for i in suggestions(d)["items"]} == {"ranker"}
            assert client.calls == 0


async def test_ask_fora_do_champ_select(tmp_path: Path, memory_keyring: MemoryKeyring) -> None:
    memory_keyring.store[("draftsage", "anthropic_api_key")] = KEY
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(
            tmp_path, fake, features={"advisor": True}, advisor_client=lambda k, c: FakeAnthropic()
        ) as d:
            await d.core.advisor.configure()
            r = await d.api.post("/v1/advisor/ask", json={})
            assert r.status_code == 409
            assert r.json()["error"]["code"] == "not_my_turn"


async def test_status_nao_passa_por_disabled_ao_reconfigurar(
    tmp_path: Path, memory_keyring: MemoryKeyring, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AJ-17: inicializacao e PATCH em advisor.* nao publicam `disabled` intermediario."""
    memory_keyring.store[("draftsage", "anthropic_api_key")] = KEY
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(
            tmp_path, fake, features={"advisor": True}, advisor_client=lambda k, c: FakeAnthropic()
        ) as d:
            seen: list[Any] = []
            state = d.core.ctx.state
            original = state.set_slice

            async def spy(name: str, value: Any) -> Any:
                if name == "advisor":
                    seen.append(value["status"])
                return await original(name, value)

            monkeypatch.setattr(state, "set_slice", spy)
            await d.core.advisor.configure()
            assert seen[0] == "starting" and seen[-1] == "ready", seen
            # Grava a feature ligada no config.toml (o harness so liga em memoria).
            r = await d.api.put("/v1/features/advisor", json={"enabled": True})
            assert r.status_code == 200, r.text
            r = await d.api.patch("/v1/config", json={"advisor": {"daily_cap_usd": 3.0}})
            assert r.status_code == 200, r.text
            assert seen[-1] == "ready", seen
            assert "disabled" not in seen

            # Sem chave e com o CLI disponivel: backend CLI, sem "no_api_key".
            del memory_keyring.store[("draftsage", "anthropic_api_key")]
            monkeypatch.setattr(
                "draftsage.llm.claude_cli.find_claude_cli", lambda configured="": "claude"
            )
            await d.core.advisor.configure()
            feats = {f["id"]: f for f in (await d.api.get("/v1/features")).json()}
            assert feats["advisor"]["blocked_reason"] is None
            assert d.core.ctx.state.snapshot.advisor["backend"] == "claude_cli"
            assert "disabled" not in seen
