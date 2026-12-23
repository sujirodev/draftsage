# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Pipeline unico de efeitos na LCU: Proposal -> Validator -> Executor (RF-20, ADR-06).

Idempotencia por chave (CA-09), auditoria no SQLite e eventos `action.executed` /
`action.rejected` no bus.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import structlog

from draftsage.core.events import ActionExecuted, ActionRejected
from draftsage.core.supervisor import Context
from draftsage.features.registry import Registry
from draftsage.lcu.gateway import LcuGateway, LcuNotConnected, LcuWriteFailed
from draftsage.lcu.http import LcuUnavailable
from draftsage.lcu.policy import PolicyBlocked
from draftsage.storage.db import Database

log = structlog.stdlib.get_logger(__name__)

Kind = Literal["hover", "ban", "lock", "accept", "invite_accept", "runes", "spells", "item_sets"]
Origin = Literal["user", "feature", "advisor"]

# Feature que precisa estar ativa para cada tipo de acao.
KIND_FEATURE: dict[str, str] = {
    "hover": "hover_on_click",
    "ban": "auto_ban",
    "lock": "auto_lock",
    "accept": "auto_accept",
    "invite_accept": "auto_accept_invites",
    "runes": "runes",
    "spells": "spells",
    "item_sets": "item_sets",
}
IMPORT_KINDS = frozenset({"runes", "spells", "item_sets"})
CHAMP_KINDS = frozenset({"hover", "ban", "lock"})
AUTOMATION_KINDS = frozenset({"ban", "lock", "accept", "invite_accept"})
_STATUS = {
    "lcu_disconnected": 409,
    "risk_ack_required": 409,
    "not_my_turn": 409,
    "already_locked": 409,
    "read_only": 409,
    "no_rune_page_slot": 409,
    "champion_not_pickable": 422,
    "champion_not_bannable": 422,
    "policy_blocked": 403,
    "feature_disabled": 423,
    "internal": 502,
}


class ActionRejectedError(Exception):
    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    @property
    def http_status(self) -> int:
        return _STATUS.get(self.code, 409)


@dataclass(frozen=True)
class Proposal:
    kind: Kind
    origin: Origin
    params: dict[str, Any]
    idempotency_key: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])


@dataclass(frozen=True)
class ActionResult:
    proposal_id: str
    kind: str
    status: Literal["executed", "duplicate"]
    details: dict[str, Any]


Handler = Callable[[Proposal, LcuGateway], Awaitable[dict[str, Any]]]


class Validator:
    """Regras de dominio antes de qualquer escrita (o PolicyGuard e a ultima barreira)."""

    def __init__(self, ctx: Context, registry: Registry, gateway: LcuGateway) -> None:
        self.ctx = ctx
        self.registry = registry
        self.gateway = gateway

    async def validate(self, p: Proposal) -> None:
        feature = KIND_FEATURE[p.kind]
        # Import manual (origem user) sempre disponivel (RF-15); o resto segue o toggle.
        manual_import = p.origin == "user" and p.kind in IMPORT_KINDS
        if not manual_import and not self.registry.active(feature):
            if p.kind in AUTOMATION_KINDS and not self.registry.has_ack(feature):
                raise ActionRejectedError("risk_ack_required", "Automacao sem aceite de risco.")
            raise ActionRejectedError("feature_disabled", f"Funcao {feature} desligada.")
        if self.ctx.settings.features.read_only:
            raise ActionRejectedError("read_only", "Modo somente leitura ligado.")
        if self.ctx.state.snapshot.connection.state != "connected":
            raise ActionRejectedError("lcu_disconnected", "Client do League nao conectado.")
        if p.kind in CHAMP_KINDS:
            await self._champ_action(p)

    async def _champ_action(self, p: Proposal) -> None:
        cs = self.ctx.state.snapshot.champ_select
        action = cs.get("my_action") if cs else None
        if not cs or not action or not action.get("is_in_progress"):
            raise ActionRejectedError("not_my_turn", "Nao e a sua vez de escolher.")
        details = {"action_id": action["id"]}
        if p.params.get("action_id") not in (None, action["id"]):
            raise ActionRejectedError("not_my_turn", "Nao e a sua vez de escolher.", details)
        if p.params.get("champ_select_id") not in (None, cs["id"]):
            raise ActionRejectedError("not_my_turn", "Outro champ select.", details)
        want = {"hover": None, "ban": "ban", "lock": "pick"}[p.kind]
        if want is not None and action.get("type") != want:
            raise ActionRejectedError("not_my_turn", "A action atual e de outro tipo.", details)
        if action.get("type") == "pick" and cs.get("locked"):
            raise ActionRejectedError("already_locked", "Campeao ja travado.")
        champion = p.params["champion_id"]
        if action.get("type") == "ban":
            uri, code = "/lol-champ-select/v1/bannable-champion-ids", "champion_not_bannable"
        else:
            uri, code = "/lol-champ-select/v1/pickable-champion-ids", "champion_not_pickable"
        r = await self.gateway.get(uri)
        if not r.ok or not isinstance(r.body, list) or champion not in r.body:
            raise ActionRejectedError(code, "Campeao indisponivel para esta action.")
        if p.params.get("action_id") is None:
            p.params["action_id"] = action["id"]


class ActionPipeline:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        gateway: LcuGateway,
        handlers: dict[str, Handler],
        db: Database | None = None,
        *,
        max_keys: int = 512,
    ) -> None:
        self.ctx = ctx
        self.gateway = gateway
        self.handlers = handlers
        self.db = db
        self.validator = Validator(ctx, registry, gateway)
        self._done: OrderedDict[str, ActionResult] = OrderedDict()
        self._max_keys = max_keys
        self._lock = asyncio.Lock()
        self.executed = 0
        self.rejected = 0

    async def submit(self, p: Proposal) -> ActionResult:
        """Valida e executa. Levanta ActionRejectedError (ja auditada e publicada)."""
        # Serializa: duas propostas iguais ao mesmo tempo nao podem escrever duas vezes.
        async with self._lock:
            if p.idempotency_key and p.idempotency_key in self._done:
                prev = self._done[p.idempotency_key]
                return ActionResult(p.id, p.kind, "duplicate", prev.details)
            try:
                await self.validator.validate(p)
                details = await self.handlers[p.kind](p, self.gateway)
            except ActionRejectedError as e:
                await self._rejected(p, e)
                raise
            except PolicyBlocked as e:
                err = ActionRejectedError(e.code, e.message)
                await self._rejected(p, err)
                raise err from e
            except (LcuNotConnected, LcuUnavailable) as e:
                err = ActionRejectedError("lcu_disconnected", "Client do League nao conectado.")
                await self._rejected(p, err)
                raise err from e
            except LcuWriteFailed as e:
                lcu_msg = e.body.get("message") if isinstance(e.body, dict) else None
                msg = f"O client do League recusou a gravacao (HTTP {e.status})"
                msg = f"{msg}: {lcu_msg}." if lcu_msg else f"{msg}."
                err = ActionRejectedError("internal", msg, {"status": e.status, "lcu": str(e)})
                await self._rejected(p, err)
                raise err from e
            result = ActionResult(p.id, p.kind, "executed", details)
            if p.idempotency_key:
                self._done[p.idempotency_key] = result
                while len(self._done) > self._max_keys:
                    self._done.popitem(last=False)
            self.executed += 1
        await self._audit("action.executed", p, None, details)
        log.info("action.executed", kind=p.kind, origin=p.origin, proposal_id=p.id)
        await self.ctx.bus.publish(
            ActionExecuted(proposal_id=p.id, kind=p.kind, origin=p.origin, details=details)
        )
        return result

    async def _rejected(self, p: Proposal, e: ActionRejectedError) -> None:
        self.rejected += 1
        log.info("action.rejected", kind=p.kind, origin=p.origin, reason=e.code)
        await self._audit("action.rejected", p, e.code, {"message": e.message, **e.details})
        await self.ctx.bus.publish(
            ActionRejected(
                proposal_id=p.id,
                kind=p.kind,
                reason_code=e.code,
                message=e.message,
                origin=p.origin,
            )
        )

    async def _audit(
        self, kind: str, p: Proposal, reason: str | None, details: dict[str, Any]
    ) -> None:
        if self.db is None:
            return
        try:
            await self.db.execute(
                "INSERT INTO audit_log (ts, kind, action, origin, idempotency_key, reason_code, "
                "details) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    self.ctx.clock.now().isoformat(),
                    kind,
                    p.kind,
                    p.origin,
                    p.idempotency_key,
                    reason,
                    json.dumps(details, ensure_ascii=False, default=str),
                ),
            )
        except Exception:
            log.exception("action.audit_failed")
