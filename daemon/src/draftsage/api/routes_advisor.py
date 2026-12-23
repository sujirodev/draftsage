# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""POST /v1/advisor/ask (RF-27): pergunta ao Claude com fallback para o ranqueador.
POST /v1/advisor/test: chamada minima ao backend efetivo (botao Testar do painel)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from draftsage.api.deps import Core, get_core, require_token
from draftsage.api.errors import ApiError
from draftsage.core.events import AdvisorAnswered
from draftsage.features.advisor_feature import AdvisorUnavailable, NoChampSelect
from draftsage.features.pick_ban_auto import LIST_URI
from draftsage.lcu.gateway import LcuNotConnected
from draftsage.lcu.http import LcuUnavailable

router = APIRouter(dependencies=[Depends(require_token)])


class AskRequest(BaseModel):
    question: str | None = Field(default=None, max_length=500)


class AskResponse(BaseModel):
    explanation: str
    proposal: dict[str, Any] | None
    suggestions: dict[str, Any]
    model: str
    latency_ms: int
    fallback_used: bool
    fallback_reason: str | None


@router.post("/v1/advisor/ask", response_model=AskResponse)
async def ask(body: AskRequest, core: Annotated[Core, Depends(get_core)]) -> AskResponse:
    if not core.advisor.active():
        raise ApiError(503, "advisor_unavailable", "Conselheiro desligado ou sem chave.")
    from draftsage.llm.advisor import SpendCapReached  # ja carregado com o advisor ativo

    cs = core.ctx.state.snapshot.champ_select or {}
    action_type = (cs.get("my_action") or {}).get("type")
    candidates: list[int] = []
    if action_type in LIST_URI:
        try:
            r = await core.gateway.get(LIST_URI[action_type])
        except (LcuNotConnected, LcuUnavailable) as e:
            raise ApiError(409, "lcu_disconnected", "Client do League nao conectado.") from e
        candidates = [int(c) for c in r.body] if r.ok and isinstance(r.body, list) else []
    try:
        result = await core.advisor.ask(body.question, candidates)
    except AdvisorUnavailable as e:
        raise ApiError(503, "advisor_unavailable", "Conselheiro desligado ou sem chave.") from e
    except NoChampSelect as e:
        raise ApiError(409, "not_my_turn", "Sem escolha ou banimento seu em andamento.") from e
    except SpendCapReached as e:
        raise ApiError(503, "spend_cap_reached", "Teto de gasto diario do Claude atingido.") from e
    proposal = result.proposal
    resp = AskResponse(
        explanation=result.explanation,
        proposal=proposal.model_dump() if proposal else None,
        suggestions=result.suggestions.model_dump(),
        model=result.model,
        latency_ms=result.latency_ms,
        fallback_used=result.fallback_used,
        fallback_reason=result.fallback_reason,
    )
    await core.ctx.bus.publish(AdvisorAnswered(result=resp.model_dump()))
    return resp


class ProbeResponse(BaseModel):
    ok: bool
    backend: str | None
    model: str
    latency_ms: int
    explanation: str


@router.post("/v1/advisor/test", response_model=ProbeResponse)
async def probe(core: Annotated[Core, Depends(get_core)]) -> ProbeResponse:
    try:
        result = await core.advisor.probe()
    except AdvisorUnavailable as e:
        raise ApiError(
            503, "advisor_unavailable", "Sem backend do Claude: sem chave e sem Claude Code CLI."
        ) from e
    except TimeoutError as e:
        raise ApiError(504, "advisor_timeout", "O Claude nao respondeu a tempo.") from e
    except Exception as e:
        raise ApiError(
            502, "advisor_failed", f"Falha no backend do Claude: {type(e).__name__}."
        ) from e
    return ProbeResponse(
        ok=not result.fallback_used,
        backend=core.advisor.backend,
        model=result.model,
        latency_ms=result.latency_ms,
        explanation=result.explanation,
    )
