# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Advisor: o Claude sugere, a regra local valida; qualquer falha cai no ranqueador (ADR-10).

Interface para features/API:
    advisor = Advisor(client, spend, settings)        # client = AnthropicAdvisorClient(...)
    await advisor.check_model()                       # no start (models.retrieve)
    result = await advisor.suggest(ctx)               # nunca levanta; fallback_used indica ranker
    result = await advisor.ask(ctx, "pergunta")       # levanta SpendCapReached no teto
    advisor.state()                                   # fatia `advisor` do estado
Sem advisor (feature desligada ou sem chave): `ranker_suggestions(ctx)`.
"""

from __future__ import annotations

import asyncio
from typing import Literal, Protocol

import anthropic
from anthropic.types.beta import BetaMessageParam, BetaTextBlockParam

from draftsage.config.settings import AdvisorSettings
from draftsage.llm import prompts
from draftsage.llm.schemas import (
    AdvisorContext,
    AdvisorOutput,
    AdvisorReply,
    AdvisorResult,
    FallbackReason,
)
from draftsage.llm.spend import Outcome, SpendTracker, TokenUsage, cost_usd, price_of
from draftsage.obs.logging import get_logger
from draftsage.rules.ranker import (
    MAX_SUGGESTIONS,
    Ranked,
    RankInput,
    SuggestionItem,
    Suggestions,
    rank,
    sanitize,
)

log = get_logger(__name__)

CANDIDATES_FOR_LLM = 10
MIN_DEADLINE_S = 0.5  # abaixo disso nem tenta: nao da tempo de responder
TIMER_MARGIN_S = 5.0  # RNF-03: nunca mais que adjustedTimeLeftInPhase - 5 s
FALLBACK_BETA = "server-side-fallback-2026-07-01"
Effort = Literal["low", "medium", "high", "xhigh", "max"]
EFFORTS: tuple[Effort, ...] = ("low", "medium", "high", "xhigh", "max")
AdvisorStatus = Literal["ready", "spend_cap_reached", "invalid_model", "unauthorized"]


class SpendCapReached(Exception):
    """Teto diario atingido (API: `spend_cap_reached`)."""


class AdvisorClient(Protocol):
    """Fronteira com a Anthropic. Testes injetam um falso."""

    async def parse(
        self,
        *,
        model: str,
        system: list[BetaTextBlockParam],
        messages: list[BetaMessageParam],
        max_tokens: int,
    ) -> AdvisorReply: ...

    async def check_model(self, model: str) -> None: ...


class AnthropicAdvisorClient:
    """`AsyncAnthropic.beta.messages.parse` com `fallbacks="default"` (Q-09: o parametro so
    existe no namespace beta do SDK 2.24.0; o `messages.parse` estavel nao aceita)."""

    def __init__(
        self,
        client: anthropic.AsyncAnthropic,
        *,
        effort: Effort,
        timeout_s: float,
        max_retries: int,
    ) -> None:
        self._client = client.with_options(timeout=timeout_s, max_retries=max_retries)
        self._effort: Effort = effort

    @classmethod
    def from_settings(cls, api_key: str, cfg: AdvisorSettings) -> AnthropicAdvisorClient:
        effort: Effort = cfg.effort if cfg.effort in EFFORTS else "low"
        return cls(
            anthropic.AsyncAnthropic(api_key=api_key),
            effort=effort,
            timeout_s=cfg.timeout_s,
            max_retries=cfg.max_retries,
        )

    async def parse(
        self,
        *,
        model: str,
        system: list[BetaTextBlockParam],
        messages: list[BetaMessageParam],
        max_tokens: int,
    ) -> AdvisorReply:
        msg = await self._client.beta.messages.parse(
            model=model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,
            output_config={"effort": self._effort},
            output_format=AdvisorOutput,
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        u = msg.usage
        fallback_model = next(
            (str(it.model) for it in u.iterations or [] if it.type == "fallback_message"), None
        )
        parsed = msg.parsed_output if msg.stop_reason != "refusal" else None
        return AdvisorReply(
            parsed=parsed,
            stop_reason=msg.stop_reason,
            model=str(msg.model),
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
            fallback_model=fallback_model,
        )

    async def check_model(self, model: str) -> None:
        await self._client.models.retrieve(model)


def ranker_suggestions(ctx: AdvisorContext, ranked: list[Ranked] | None = None) -> Suggestions:
    if ranked is None:
        ranked = list(ctx.ranked) if ctx.ranked is not None else rank(ctx.rank_input)
    return Suggestions(
        for_action_id=ctx.for_action_id,
        action_type=ctx.action_type,
        champ_select_id=ctx.champ_select_id,
        items=[r.to_item(ctx.action_type) for r in ranked[:MAX_SUGGESTIONS]],
    )


class Advisor:
    def __init__(
        self,
        client: AdvisorClient,
        spend: SpendTracker,
        cfg: AdvisorSettings,
        *,
        model: str | None = None,
    ) -> None:
        self._client = client
        self._spend = spend
        self._cfg = cfg
        self._model = model
        self.status: AdvisorStatus = "ready"

    @property
    def model(self) -> str:
        return self._model or self._cfg.model

    def deadline_for(self, time_left_ms: int | None) -> float:
        cap = self._cfg.deadline_cap_s
        if time_left_ms is None:
            return cap
        return min(cap, time_left_ms / 1000 - TIMER_MARGIN_S)

    async def check_model(self) -> bool:
        """Valida o modelo da config no start. Falha de rede nao muda o status."""
        try:
            await self._client.check_model(self.model)
        except anthropic.NotFoundError:
            self.status = "invalid_model"
            log.warning("advisor_model_invalid", model=self.model)
            return False
        except anthropic.AuthenticationError:
            self.status = "unauthorized"
            log.warning("advisor_unauthorized")
            return False
        except anthropic.APIError as e:
            log.warning("advisor_model_check_failed", error=type(e).__name__)
            return True
        if self.status in ("invalid_model", "unauthorized"):
            self.status = "ready"
        return True

    async def state(self) -> dict[str, object]:
        spent = await self._spend.spent_today()
        status = self.status
        if status == "ready" and spent >= self._spend.cap_usd:
            status = "spend_cap_reached"
        return {
            "status": status,
            "model": self.model,
            "spend_today_usd": round(spent, 4),
            "cap_usd": self._spend.cap_usd,
        }

    async def suggest(self, ctx: AdvisorContext) -> AdvisorResult:
        """Sugestoes de pick/ban. Nunca levanta: em qualquer falha devolve o ranqueador."""
        return await self._run(ctx, None, raise_on_cap=False)

    async def ask(self, ctx: AdvisorContext, question: str | None = None) -> AdvisorResult:
        """Pergunta livre (RF-27). Levanta `SpendCapReached` no teto; outras falhas viram
        fallback do ranqueador com `fallback_used=True`."""
        return await self._run(ctx, question, raise_on_cap=True)

    async def probe(self, timeout_s: float = 30.0) -> AdvisorResult:
        """Chamada minima para o botao Testar do painel (fora da champ select)."""
        loop = asyncio.get_running_loop()
        started = loop.time()
        ctx = AdvisorContext(
            action_type="pick", rank_input=RankInput(action_type="pick", allowed_ids=frozenset())
        )
        empty = Suggestions(for_action_id=None, action_type="pick", champ_select_id="", items=[])
        question = "Teste de conexao: responda so 'ok' em explanation e choices vazio."
        async with asyncio.timeout(timeout_s):
            reply = await self._client.parse(
                model=self.model,
                system=prompts.build_system(),
                messages=prompts.build_messages(ctx, [], question),
                max_tokens=self._cfg.max_tokens,
            )
        latency_ms = int((loop.time() - started) * 1000)
        await self._record(reply, "ok" if reply.parsed is not None else "error", latency_ms)
        return AdvisorResult(
            suggestions=empty,
            explanation=reply.parsed.explanation.strip() if reply.parsed else "",
            model=reply.model,
            latency_ms=latency_ms,
            fallback_used=reply.parsed is None,
            fallback_reason=None if reply.parsed is not None else "invalid_output",
        )

    async def _run(
        self, ctx: AdvisorContext, question: str | None, *, raise_on_cap: bool
    ) -> AdvisorResult:
        loop = asyncio.get_running_loop()
        started = loop.time()
        if ctx.ranked is not None:
            ranked = list(ctx.ranked[:CANDIDATES_FOR_LLM])
        else:
            ranked = rank(ctx.rank_input, limit=CANDIDATES_FOR_LLM)

        def fallback(reason: FallbackReason, explanation: str = "") -> AdvisorResult:
            return AdvisorResult(
                suggestions=ranker_suggestions(ctx, ranked),
                explanation=explanation or "Sugestoes do ranqueador local.",
                model=self.model,
                latency_ms=int((loop.time() - started) * 1000),
                fallback_used=True,
                fallback_reason=reason,
            )

        if await self._spend.cap_reached():
            if raise_on_cap:
                raise SpendCapReached
            return fallback("spend_cap_reached")
        if not ranked and question is None:
            return fallback("no_candidates")
        deadline = self.deadline_for(ctx.time_left_ms)
        if deadline < MIN_DEADLINE_S:
            return fallback("deadline")

        outcome: Outcome = "error"
        reply: AdvisorReply | None = None
        try:
            async with asyncio.timeout(deadline):
                reply = await self._client.parse(
                    model=self.model,
                    system=prompts.build_system(),
                    messages=prompts.build_messages(ctx, ranked, question),
                    max_tokens=self._cfg.max_tokens,
                )
        except (TimeoutError, anthropic.APITimeoutError):
            outcome = "timeout"
            log.info("advisor_timeout", deadline_s=round(deadline, 2))
        except anthropic.AuthenticationError:
            self.status = "unauthorized"
            log.warning("advisor_unauthorized")
        except anthropic.NotFoundError:
            self.status = "invalid_model"
            log.warning("advisor_model_invalid", model=self.model)
        except Exception as e:  # RNF-06: falha isolada, nunca derruba quem chamou
            log.warning("advisor_failed", error=type(e).__name__)

        latency_ms = int((loop.time() - started) * 1000)
        if reply is None:
            await self._spend.record(self.model, TokenUsage(), 0.0, outcome, latency_ms)
            return fallback(outcome if outcome == "timeout" else "error")

        if reply.stop_reason == "refusal":
            outcome = "refusal"
        elif reply.parsed is not None:
            outcome = "ok"
        await self._record(reply, outcome, latency_ms)

        if outcome == "refusal":
            log.info("advisor_refusal")  # CA-15: sem nivel error
            return fallback("refusal")
        if reply.parsed is None:
            log.info("advisor_invalid_output", stop_reason=reply.stop_reason)
            return fallback("invalid_output")
        return self._merge(ctx, ranked, reply, reply.parsed, latency_ms)

    async def _record(self, reply: AdvisorReply, outcome: Outcome, latency_ms: int) -> None:
        usage = TokenUsage(
            reply.input_tokens,
            reply.output_tokens,
            reply.cache_read_tokens,
            reply.cache_write_tokens,
        )
        if reply.cost_usd is not None:  # claude_cli: custo reportado pelo proprio CLI
            await self._spend.record(reply.model, usage, reply.cost_usd, outcome, latency_ms)
            return
        # com troca de modelo via fallbacks, cobra pelo mais caro dos dois (teto conservador)
        model = self.model
        if reply.fallback_model and price_of(reply.fallback_model) > price_of(model):
            model = reply.fallback_model
        await self._spend.record(reply.model, usage, cost_usd(model, usage), outcome, latency_ms)

    def _merge(
        self,
        ctx: AdvisorContext,
        ranked: list[Ranked],
        reply: AdvisorReply,
        parsed: AdvisorOutput,
        latency_ms: int,
    ) -> AdvisorResult:
        by_id = {r.champion_id: r for r in ranked}
        reasons = {c.champion_id: c.reason.strip() for c in parsed.choices}
        # so candidatos que o ranqueador mandou e que continuam disponiveis
        valid = [
            c
            for c in sanitize((c.champion_id for c in parsed.choices), ctx.rank_input)
            if c in by_id
        ][:MAX_SUGGESTIONS]
        from_advisor = [
            SuggestionItem(
                champion_id=c,
                score=by_id[c].score,
                reason=reasons[c] or by_id[c].to_item(ctx.action_type).reason,
                source="advisor",
            )
            for c in valid
        ]
        rest = [r.to_item(ctx.action_type) for r in ranked if r.champion_id not in valid]
        items = (from_advisor + rest)[:MAX_SUGGESTIONS]
        return AdvisorResult(
            suggestions=Suggestions(
                for_action_id=ctx.for_action_id,
                action_type=ctx.action_type,
                champ_select_id=ctx.champ_select_id,
                items=items,
            ),
            explanation=parsed.explanation.strip(),
            model=reply.fallback_model or reply.model,
            latency_ms=latency_ms,
            fallback_used=not from_advisor,
            # escolhas que nao passaram na validacao; lista vazia do Claude nao e erro
            fallback_reason="invalid_output" if parsed.choices and not from_advisor else None,
            items_from_advisor=from_advisor,
        )
