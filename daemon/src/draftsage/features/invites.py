# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Aceite automatico de convites de amigos marcados (AJ-26), desligado por padrao.

Formato real (cenario 06): `/lol-lobby/v2/received-invitations` sempre `Update` com a lista
inteira; cada convite traz `invitationId`, `state`, `canAcceptInvitation`, `isSelfInvite`,
`fromPuuid` e `gameConfig.queueId`. O convite pode chegar fora de None/Lobby (fim de partida) e
continuar pendente, entao a decisao e refeita quando a fase muda. No aceite a lista oscila
(o convite reaparece `Pending` por ~0,4 s): o mesmo `invitationId` nunca e aceito duas vezes.
"""

from __future__ import annotations

import random
from typing import Any

import structlog

from draftsage.config.settings import AutoAcceptInvitesOpts
from draftsage.core.events import Toast
from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionPipeline, ActionRejectedError, Proposal
from draftsage.features.registry import Registry
from draftsage.features.tasks import TaskSet
from draftsage.lcu.gateway import LcuGateway, LcuNotConnected
from draftsage.lcu.http import LcuUnavailable
from draftsage.lcu.policy import INVITE_PHASES, invite_accept_path

log = structlog.stdlib.get_logger(__name__)

URI = "/lol-lobby/v2/received-invitations"
LOBBY_URI = "/lol-lobby/v2/lobby"
FRIENDS_URI = "/lol-chat/v1/friends"
FEATURE = "auto_accept_invites"

_REASONS = {
    "phase": "fora do lobby (fase {phase})",
    "party_has_others": "voce esta num grupo com outras pessoas",
    "queue_not_allowed": "fila {queue} fora das filas permitidas",
    "cannot_accept": "o client nao permite aceitar este convite",
    "lobby_unknown": "nao deu para ler o lobby atual",
}


async def apply_invite_accept(p: Proposal, gw: LcuGateway) -> dict[str, Any]:
    iid = p.params["invitation_id"]
    await gw.write("POST", invite_accept_path(iid), None, kind="invite_accept")
    return {"invitation_id": iid}


def pending_invites(data: Any) -> dict[str, dict[str, Any]]:
    """Convites pendentes da lista do evento, por `invitationId`."""
    if not isinstance(data, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for inv in data:
        if isinstance(inv, dict) and inv.get("state") == "Pending" and inv.get("invitationId"):
            out[str(inv["invitationId"])] = inv
    return out


def _queue(inv: dict[str, Any]) -> Any:
    cfg = inv.get("gameConfig")
    return cfg.get("queueId") if isinstance(cfg, dict) else None


def check_invite(inv: dict[str, Any], phase: str, opts: AutoAcceptInvitesOpts) -> str | None:
    """Motivo para nao aceitar agora (None = pode agendar). Lobby e checado no aceite."""
    if inv.get("fromPuuid") not in opts.friends:
        return "not_friend"
    if inv.get("isSelfInvite") or inv.get("canAcceptInvitation") is not True:
        return "cannot_accept"
    if phase not in INVITE_PHASES:
        return "phase"
    if opts.allowed_queues and _queue(inv) not in opts.allowed_queues:
        return "queue_not_allowed"
    return None


def others_in_lobby(lobby: Any) -> int:
    """Pessoas no lobby atual alem do usuario (bots nao contam)."""
    members = lobby.get("members") if isinstance(lobby, dict) else None
    if not isinstance(members, list):
        return 0
    people = [m for m in members if isinstance(m, dict) and not m.get("isBot")]
    return max(0, len(people) - 1)


def friend_name(friend: dict[str, Any]) -> str:
    name, tag = friend.get("gameName") or "", friend.get("gameTag") or ""
    return f"{name}#{tag}" if name and tag else str(name or friend.get("name") or "")


class InviteAccept:
    def __init__(
        self,
        ctx: Context,
        registry: Registry,
        pipeline: ActionPipeline,
        gateway: LcuGateway,
        tasks: TaskSet,
        rng: random.Random | None = None,
    ) -> None:
        self.ctx = ctx
        self.registry = registry
        self.pipeline = pipeline
        self.gateway = gateway
        self.tasks = tasks
        self._rng = rng or random.Random()  # noqa: S311 - atraso humano, nao e criptografia
        self._invites: dict[str, dict[str, Any]] = {}
        self._scheduled: set[str] = set()
        self._accepted: set[str] = set()
        self._told: set[tuple[str, str, str | None]] = set()
        self._names: dict[str, str] = {}

    async def on_invitations(self, data: Any) -> None:
        self._invites = pending_invites(data)
        await self._evaluate()

    async def on_phase(self, phase: Any) -> None:
        if phase not in INVITE_PHASES:
            return
        # O evento do convite pode ter chegado antes da assinatura: rele a lista.
        try:
            r = await self.gateway.get(URI)
        except (LcuNotConnected, LcuUnavailable):
            r = None
        if r is not None and r.ok:
            self._invites = pending_invites(r.body)
        await self._evaluate()

    async def _evaluate(self) -> None:
        if not self._invites or not self.registry.active(FEATURE):
            return
        opts = self.ctx.settings.features.auto_accept_invites_opts
        phase = self.ctx.state.snapshot.gameflow.phase
        for iid, inv in list(self._invites.items()):
            if iid in self._scheduled or iid in self._accepted:
                continue
            reason = check_invite(inv, phase, opts)
            if reason == "not_friend":
                continue
            if reason is not None:
                outcome = "waiting" if reason == "phase" else "skipped"
                await self._decide(inv, outcome, reason)
                continue
            delay = round(self._rng.uniform(opts.min_delay_ms, opts.max_delay_ms))
            self._scheduled.add(iid)
            await self._decide(inv, "scheduled", None, delay)
            self.tasks.spawn(self._accept(iid, delay), "auto_accept_invites")

    async def _accept(self, iid: str, delay_ms: int) -> None:
        try:
            await self.ctx.clock.sleep(delay_ms / 1000)
            inv = self._invites.get(iid)
            if inv is None:
                log.info("invites.skipped", reason="invitation_gone", invitation_id=iid)
                return
            opts = self.ctx.settings.features.auto_accept_invites_opts
            reason = None if self.registry.active(FEATURE) else "feature_inactive"
            reason = reason or check_invite(inv, self.ctx.state.snapshot.gameflow.phase, opts)
            if reason == "not_friend":  # desmarcado durante o atraso: nada a avisar
                log.info("invites.skipped", reason=reason, invitation_id=iid)
                return
            if reason is None and not opts.allow_leave_party:
                # Sem conseguir ler o lobby nao da para saber se o usuario sairia de um grupo.
                try:
                    lobby = await self.gateway.get(LOBBY_URI)
                except (LcuNotConnected, LcuUnavailable):
                    reason = "lobby_unknown"
                else:
                    if not lobby.ok and lobby.status != 404:  # 404 = sem lobby (sozinho)
                        reason = "lobby_unknown"
                    elif lobby.ok and others_in_lobby(lobby.body) > 0:
                        reason = "party_has_others"
            if reason is not None:
                outcome = "waiting" if reason == "phase" else "skipped"
                await self._decide(inv, outcome, reason, delay_ms)
                return
            p = Proposal("invite_accept", "feature", {"invitation_id": iid}, f"invite:{iid}")
            try:
                await self.pipeline.submit(p)
            except ActionRejectedError as e:
                await self._decide(inv, "rejected", e.code, delay_ms)
                return
            self._accepted.add(iid)
            await self._decide(inv, "accepted", None, delay_ms)
        finally:
            self._scheduled.discard(iid)

    async def _name(self, puuid: str) -> str:
        if puuid not in self._names:
            try:
                r = await self.gateway.get(FRIENDS_URI)
            except (LcuNotConnected, LcuUnavailable):
                r = None
            if r is not None and r.ok and isinstance(r.body, list):
                for f in r.body:
                    if isinstance(f, dict) and f.get("puuid"):
                        self._names[str(f["puuid"])] = friend_name(f)
        return self._names.get(puuid) or "um amigo"

    async def _decide(
        self,
        inv: dict[str, Any],
        outcome: str,
        reason: str | None,
        delay_ms: int | None = None,
    ) -> None:
        """Fatia `invites` com a ultima decisao, log e toast (uma vez por convite e motivo)."""
        iid = str(inv.get("invitationId"))
        puuid = str(inv.get("fromPuuid") or "")
        phase = self.ctx.state.snapshot.gameflow.phase
        name = await self._name(puuid)
        log.info(
            f"invites.{outcome}", reason=reason, invitation_id=iid, phase=phase, delay_ms=delay_ms
        )
        last = {
            "invitation_id": iid,
            "from_puuid": puuid,
            "from_name": name,
            "outcome": outcome,
            "reason": reason,
            "phase": phase,
            "queue_id": _queue(inv),
            "delay_ms": delay_ms,
            "at": self.ctx.clock.now().isoformat(),
        }
        await self.ctx.state.set_slice("invites", {"last": last})
        key = (iid, outcome, reason)
        if outcome == "scheduled" or key in self._told:
            return
        self._told.add(key)
        if outcome == "accepted":
            level, msg = "info", f"Convite de {name} aceito automaticamente."
        elif outcome == "rejected":
            level, msg = "warn", f"Convite de {name} nao aceito: recusado ({reason})."
        else:
            why = _REASONS.get(reason or "", reason or "")
            why = why.format(phase=phase, queue=_queue(inv))
            head = "aguardando" if outcome == "waiting" else "nao aceito automaticamente"
            level, msg = "info", f"Convite de {name} {head}: {why}."
        await self.ctx.bus.publish(Toast(level=level, message=msg))
