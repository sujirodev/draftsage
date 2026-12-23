# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import anthropic
import httpx2
import pytest
import pytest_asyncio
from anthropic.types.beta import BetaMessageParam, BetaTextBlockParam

from draftsage.config.settings import AdvisorSettings
from draftsage.core.clock import FakeClock
from draftsage.llm import advisor as advisor_mod
from draftsage.llm import prompts
from draftsage.llm.advisor import (
    Advisor,
    AnthropicAdvisorClient,
    SpendCapReached,
    ranker_suggestions,
)
from draftsage.llm.schemas import AdvisorChoice, AdvisorContext, AdvisorOutput, AdvisorReply
from draftsage.llm.spend import SpendTracker, TokenUsage, cost_usd
from draftsage.rules.ranker import ChampionStat, RankInput
from draftsage.storage.db import Database

MODEL = "claude-opus-5-5"


class FakeClient:
    def __init__(
        self,
        reply: AdvisorReply | None = None,
        *,
        delay: float = 0,
        exc: Exception | None = None,
    ) -> None:
        self.reply = reply
        self.delay = delay
        self.exc = exc
        self.calls: list[dict[str, Any]] = []
        self.model_exc: Exception | None = None

    async def parse(
        self,
        *,
        model: str,
        system: list[BetaTextBlockParam],
        messages: list[BetaMessageParam],
        max_tokens: int,
    ) -> AdvisorReply:
        self.calls.append({"model": model, "system": system, "messages": messages})
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.exc:
            raise self.exc
        assert self.reply is not None
        return self.reply

    async def check_model(self, model: str) -> None:
        if self.model_exc:
            raise self.model_exc


class LogSpy:
    def __init__(self) -> None:
        self.levels: list[str] = []

    def __getattr__(self, level: str) -> Any:
        return lambda *_a, **_k: self.levels.append(level)


def _resp(status: int) -> httpx2.Response:
    return httpx2.Response(status, request=httpx2.Request("POST", "https://api.anthropic.com/v1"))


def reply(choices: list[tuple[int, str]], **kw: Any) -> AdvisorReply:
    out = AdvisorOutput(
        explanation="Time precisa de dano magico.",
        choices=[AdvisorChoice(champion_id=c, reason=r) for c, r in choices],
    )
    base: dict[str, Any] = {
        "parsed": out,
        "stop_reason": "end_turn",
        "model": MODEL,
        "input_tokens": 1000,
        "output_tokens": 200,
    }
    base.update(kw)
    return AdvisorReply(**base)


def ctx(time_left_ms: int | None = None) -> AdvisorContext:
    stats = [
        ChampionStat(champion_id=c, games=5000, win_rate=wr)
        for c, wr in [(1, 0.54), (2, 0.52), (3, 0.50), (4, 0.49)]
    ]
    return AdvisorContext(
        action_type="pick",
        rank_input=RankInput("pick", frozenset({1, 2, 3, 4}), stats=stats, enemy_ids=[99]),
        champ_select_id="cs1",
        for_action_id=7,
        position="middle",
        ally_champion_ids=(50, 0, 10),
        enemy_champion_ids=(99,),
        time_left_ms=time_left_ms,
    )


@pytest_asyncio.fixture
async def db() -> AsyncIterator[Database]:
    d = Database(":memory:")
    await d.open()
    yield d
    await d.close()


def make(
    db: Database, client: FakeClient, cap: float = 1.0, **cfg: Any
) -> tuple[Advisor, SpendTracker]:
    spend = SpendTracker(db, FakeClock(), cap)
    return Advisor(client, spend, AdvisorSettings(daily_cap_usd=cap, **cfg)), spend


async def outcomes(db: Database) -> list[str]:
    return [r["outcome"] for r in await db.fetchall("SELECT outcome FROM llm_usage ORDER BY id")]


@pytest.mark.asyncio
async def test_ca14_deadline_falls_back_to_ranker_in_time(db: Database) -> None:
    client = FakeClient(reply([(3, "x")]), delay=10)
    adv, _ = make(db, client, deadline_cap_s=0.6)
    t0 = time.monotonic()
    res = await adv.suggest(ctx())
    elapsed = time.monotonic() - t0
    assert elapsed < 0.6 + 0.2
    assert res.fallback_used and res.fallback_reason == "timeout"
    assert res.suggestions == ranker_suggestions(ctx())
    assert [i.source for i in res.suggestions.items] == ["ranker"] * 3
    assert await outcomes(db) == ["timeout"]


@pytest.mark.asyncio
async def test_deadline_from_timer(db: Database) -> None:
    client = FakeClient(reply([(3, "x")]))
    adv, _ = make(db, client)
    assert adv.deadline_for(None) == 8
    assert adv.deadline_for(60_000) == 8
    assert adv.deadline_for(10_000) == 5
    res = await adv.suggest(ctx(time_left_ms=5_200))
    assert res.fallback_reason == "deadline" and client.calls == []


@pytest.mark.asyncio
async def test_ca15_refusal_falls_back_without_error_log(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    spy = LogSpy()
    monkeypatch.setattr(advisor_mod, "log", spy)
    client = FakeClient(reply([], parsed=None, stop_reason="refusal"))
    adv, spend = make(db, client)
    res = await adv.suggest(ctx())
    assert res.fallback_used and res.fallback_reason == "refusal"
    assert res.suggestions.items[0].source == "ranker"
    assert "error" not in spy.levels and "exception" not in spy.levels
    assert await outcomes(db) == ["refusal"]
    assert await spend.spent_today() > 0  # recusa tambem e cobrada


@pytest.mark.asyncio
async def test_ca16_spend_cap(db: Database) -> None:
    client = FakeClient(reply([(3, "x")]))
    adv, spend = make(db, client, cap=1.0)
    await spend.record(MODEL, TokenUsage(), 1.0, "ok", 10)
    with pytest.raises(SpendCapReached):
        await adv.ask(ctx(), "quem eu pego?")
    res = await adv.suggest(ctx())
    assert res.fallback_used and res.fallback_reason == "spend_cap_reached"
    assert len(res.suggestions.items) == 3
    assert client.calls == []
    state = await adv.state()
    assert state["status"] == "spend_cap_reached" and state["spend_today_usd"] == 1.0


@pytest.mark.asyncio
async def test_spend_reloads_from_db_and_resets_by_day(db: Database) -> None:
    clock = FakeClock()
    s1 = SpendTracker(db, clock, 1.0)
    await s1.record(
        MODEL, TokenUsage(1_000_000, 0), cost_usd(MODEL, TokenUsage(1_000_000)), "ok", 5
    )
    assert await SpendTracker(db, clock, 1.0).spent_today() == pytest.approx(4.0)
    await clock.advance(2 * 86400)
    assert await s1.spent_today() == 0


def test_cost_table() -> None:
    assert cost_usd(MODEL, TokenUsage(0, 1_000_000)) == pytest.approx(20.0)
    assert cost_usd(MODEL, TokenUsage(cache_read_tokens=1_000_000)) == pytest.approx(0.2)
    assert cost_usd(MODEL, TokenUsage(cache_write_tokens=1_000_000)) == pytest.approx(5.0)
    assert cost_usd("modelo-novo", TokenUsage(1_000_000)) == pytest.approx(10.0)


@pytest.mark.asyncio
async def test_success_merges_validated_choices(db: Database) -> None:
    client = FakeClient(reply([(999, "fora"), (3, " bom em teamfight "), (3, "dup"), (2, "")]))
    adv, spend = make(db, client)
    res = await adv.suggest(ctx())
    items = res.suggestions.items
    assert [(i.champion_id, i.source) for i in items] == [
        (3, "advisor"),
        (2, "advisor"),
        (1, "ranker"),
    ]
    assert items[0].reason == "dup"  # ultimo motivo do mesmo id
    assert items[1].reason.startswith("52,0% de vitoria")  # motivo vazio -> do ranqueador
    assert not res.fallback_used and res.proposal is not None and res.proposal.champion_id == 3
    assert res.explanation == "Time precisa de dano magico."
    assert res.suggestions.for_action_id == 7 and res.suggestions.champ_select_id == "cs1"
    assert await outcomes(db) == ["ok"]
    assert await spend.spent_today() == pytest.approx(cost_usd(MODEL, TokenUsage(1000, 200)))
    sent = json.loads(client.calls[0]["messages"][0]["content"])
    assert [c["champion_id"] for c in sent["candidates"]] == [1, 2, 3, 4]


@pytest.mark.asyncio
async def test_only_invalid_choices_is_fallback(db: Database) -> None:
    adv, _ = make(db, FakeClient(reply([(999, "x")])))
    res = await adv.suggest(ctx())
    assert res.fallback_used and res.fallback_reason == "invalid_output"
    assert res.proposal is None


@pytest.mark.asyncio
async def test_fallback_model_priced_conservatively(db: Database) -> None:
    adv, spend = make(db, FakeClient(reply([(1, "x")], fallback_model="claude-fable-5-1")))
    res = await adv.suggest(ctx())
    assert res.model == "claude-fable-5-1"
    assert await spend.spent_today() == pytest.approx(
        cost_usd("claude-fable-5-1", TokenUsage(1000, 200))
    )


@pytest.mark.asyncio
async def test_parsed_none_is_invalid_output(db: Database) -> None:
    adv, _ = make(db, FakeClient(reply([], parsed=None, stop_reason="max_tokens")))
    res = await adv.suggest(ctx())
    assert res.fallback_reason == "invalid_output"
    assert await outcomes(db) == ["error"]


@pytest.mark.asyncio
async def test_errors_fall_back_and_set_status(db: Database) -> None:
    adv, _ = make(db, FakeClient(exc=RuntimeError("boom")))
    res = await adv.suggest(ctx())
    assert res.fallback_reason == "error" and adv.status == "ready"

    auth = anthropic.AuthenticationError("no", response=_resp(401), body=None)
    adv2, _ = make(db, FakeClient(exc=auth))
    res2 = await adv2.ask(ctx(), "e ai?")
    assert res2.fallback_used and adv2.status == "unauthorized"
    assert (await adv2.state())["status"] == "unauthorized"

    sdk_timeout = anthropic.APITimeoutError(request=_resp(408).request)
    adv3, _ = make(db, FakeClient(exc=sdk_timeout))
    assert (await adv3.suggest(ctx())).fallback_reason == "timeout"


@pytest.mark.asyncio
async def test_no_candidates(db: Database) -> None:
    client = FakeClient(reply([], parsed=AdvisorOutput(explanation="Sem dados.", choices=[])))
    adv, _ = make(db, client)
    empty = AdvisorContext(action_type="ban", rank_input=RankInput("ban", frozenset()))
    res = await adv.suggest(empty)
    assert res.fallback_reason == "no_candidates" and client.calls == []
    res = await adv.ask(empty, "o que banir?")  # pergunta vai mesmo sem candidatos
    assert len(client.calls) == 1
    assert res.explanation == "Sem dados." and res.fallback_reason is None
    assert res.suggestions.items == []


@pytest.mark.asyncio
async def test_check_model(db: Database) -> None:
    client = FakeClient()
    adv, _ = make(db, client)
    client.model_exc = anthropic.NotFoundError("x", response=_resp(404), body=None)
    assert not await adv.check_model() and adv.status == "invalid_model"
    client.model_exc = anthropic.InternalServerError("x", response=_resp(500), body=None)
    assert await adv.check_model() and adv.status == "invalid_model"
    client.model_exc = None
    assert await adv.check_model()
    assert str(adv.status) == "ready"


def test_prompt_prefix_stable_and_payload_deterministic() -> None:
    system = prompts.build_system()
    assert system == prompts.build_system()
    assert system[0]["cache_control"] == {"type": "ephemeral"}
    c1 = ctx()
    c2 = AdvisorContext(
        action_type="pick",
        rank_input=c1.rank_input,
        ally_champion_ids=(10, 50),
        enemy_champion_ids=(99,),
        position="middle",
    )
    from draftsage.rules.ranker import rank

    ranked = rank(c1.rank_input, limit=10)
    m1 = prompts.build_messages(c1, ranked)
    assert m1 == prompts.build_messages(c2, ranked)
    body = json.loads(str(m1[0]["content"]))
    assert body["ally_champion_ids"] == [10, 50]
    assert "question" not in body
    with_q = json.loads(str(prompts.build_messages(c1, ranked, " por que? ")[0]["content"]))
    assert with_q["question"] == "por que?"


@pytest.mark.asyncio
async def test_anthropic_client_request_and_parse() -> None:
    """Confere os nomes reais do SDK 2.24.0 sem rede: MockTransport no httpx2."""
    seen: list[httpx2.Request] = []
    output = {"explanation": "ok", "choices": [{"champion_id": 1, "reason": "forte"}]}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path.startswith("/v1/models/"):
            return httpx2.Response(
                200,
                json={
                    "id": MODEL,
                    "type": "model",
                    "display_name": "Claude Opus 5.5",
                    "created_at": "2026-10-01T00:00:00Z",
                    "lifecycle": "active",
                },
            )
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": MODEL,
                "content": [{"type": "text", "text": json.dumps(output)}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "cache_read_input_tokens": 5,
                    "cache_creation_input_tokens": 7,
                },
            },
        )

    sdk = anthropic.AsyncAnthropic(
        api_key="sk-test",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    client = AnthropicAdvisorClient(sdk, effort="low", timeout_s=6, max_retries=0)
    rep = await client.parse(
        model=MODEL,
        system=prompts.build_system(),
        messages=[{"role": "user", "content": "{}"}],
        max_tokens=1024,
    )
    assert rep.parsed == AdvisorOutput(
        explanation="ok", choices=[AdvisorChoice(champion_id=1, reason="forte")]
    )
    assert (rep.input_tokens, rep.output_tokens, rep.cache_read_tokens) == (100, 20, 5)
    assert rep.cache_write_tokens == 7 and rep.fallback_model is None

    body = json.loads(seen[0].content)
    assert seen[0].headers["anthropic-beta"] == "server-side-fallback-2026-07-01"
    assert body["fallbacks"] == "default"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "thinking" not in body and "tool_choice" not in body

    await client.check_model(MODEL)
    assert seen[1].url.path == f"/v1/models/{MODEL}"
    await sdk.close()
