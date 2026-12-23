# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Condicoes do aceite automatico de convites (AJ-26), com o formato real do cenario 06."""

from __future__ import annotations

import asyncio
import random
from pathlib import Path
from typing import Any

import pytest

from draftsage.config.settings import AutoAcceptInvitesOpts, Paths, Settings
from draftsage.core.clock import FakeClock
from draftsage.core.supervisor import Context
from draftsage.features.actions import ActionRejectedError, Proposal
from draftsage.features.invites import (
    FRIENDS_URI,
    LOBBY_URI,
    URI,
    InviteAccept,
    check_invite,
    others_in_lobby,
    pending_invites,
)
from draftsage.features.registry import ACK_TEXT_VERSION, Registry
from draftsage.features.tasks import TaskSet
from draftsage.lcu.http import LcuResponse, LcuUnavailable
from draftsage.lcu.policy import PolicyBlocked, PolicyGuard, invite_accept_path

FRIEND = "00000000-0000-4000-a000-000000000019"
IID = "00000000-0000-4000-b000-000000000002"
INVITE: dict[str, Any] = {
    "canAcceptInvitation": True,
    "fromPuuid": FRIEND,
    "fromSummonerId": 9100020,
    "fromSummonerName": "",
    "gameConfig": {"gameMode": "KIWI", "inviteGameType": "KIWI", "mapId": 12, "queueId": 2400},
    "invitationId": IID,
    "invitationType": "party",
    "isSelfInvite": False,
    "restrictions": [],
    "state": "Pending",
    "timestamp": "1798054816000",
}
OPTS = AutoAcceptInvitesOpts(friends=[FRIEND])
ALONE = {"members": [{"puuid": "eu", "isBot": False}]}
WITH_OTHERS = {"members": [{"puuid": "eu"}, {"puuid": "outro"}]}


@pytest.mark.parametrize("phase", ["None", "Lobby"])
def test_amigo_marcado_fora_de_fila_pode_aceitar(phase: str) -> None:
    assert check_invite(INVITE, phase, OPTS) is None


@pytest.mark.parametrize(
    "phase",
    ["Matchmaking", "ReadyCheck", "ChampSelect", "InProgress", "Reconnect", "PreEndOfGame"],
)
def test_fase_com_fila_ou_partida_nao_aceita(phase: str) -> None:
    assert check_invite(INVITE, phase, OPTS) == "phase"


def test_amigo_nao_marcado_e_convite_invalido() -> None:
    assert check_invite(INVITE, "None", AutoAcceptInvitesOpts()) == "not_friend"
    assert check_invite({**INVITE, "canAcceptInvitation": False}, "None", OPTS) == "cannot_accept"
    assert check_invite({**INVITE, "isSelfInvite": True}, "None", OPTS) == "cannot_accept"


def test_filas_permitidas() -> None:
    only_arena = AutoAcceptInvitesOpts(friends=[FRIEND], allowed_queues=[1750])
    assert check_invite(INVITE, "Lobby", only_arena) == "queue_not_allowed"
    aram = AutoAcceptInvitesOpts(friends=[FRIEND], allowed_queues=[2400])
    assert check_invite(INVITE, "Lobby", aram) is None


def test_lista_e_lobby() -> None:
    assert list(pending_invites([INVITE, {**INVITE, "invitationId": "x", "state": "Accepted"}]))
    assert pending_invites([]) == {} and pending_invites(None) == {}
    assert others_in_lobby(ALONE) == 0
    assert others_in_lobby(WITH_OTHERS) == 1
    assert others_in_lobby({"members": [{"puuid": "eu"}, {"isBot": True}]}) == 0
    assert others_in_lobby(None) == 0


def _policy(
    path: str, *, kind: str = "invite_accept", phase: str = "Lobby", auto: bool = True
) -> None:
    PolicyGuard().check(
        "POST",
        path,
        None,
        kind=kind,
        phase=phase,
        read_only=False,
        automation=frozenset({"auto_accept_invites"} if auto else ()),
    )


def test_policy_libera_so_o_aceite_do_convite() -> None:
    path = invite_accept_path(IID)
    assert path.startswith(f"{URI}/{IID}/")
    _policy(path)
    _policy(path, phase="None")
    for kw in (
        {"auto": False},
        {"phase": "ChampSelect"},
        {"phase": "Matchmaking"},
        {"kind": "accept"},
    ):
        with pytest.raises(PolicyBlocked):
            _policy(path, **kw)  # type: ignore[arg-type]
    for other in (
        f"{URI}/{IID}/decline",
        f"{URI}/../lobby/accept",
        "/lol-lobby/v2/lobby/matchmaking/search",
    ):
        with pytest.raises(PolicyBlocked):
            _policy(other)


class _Gateway:
    def __init__(self, lobby: Any = ALONE) -> None:
        self.rest: dict[str, Any] = {
            LOBBY_URI: lobby,
            FRIENDS_URI: [{"puuid": FRIEND, "gameName": "Amigo", "gameTag": "BR1"}],
        }

    async def get(self, path: str) -> LcuResponse:
        if path in self.rest:
            return LcuResponse(200, self.rest[path])
        return LcuResponse(404, {})


class _Pipeline:
    def __init__(self, reject: str | None = None) -> None:
        self.submitted: list[Proposal] = []
        self.reject = reject

    async def submit(self, p: Proposal) -> Any:
        self.submitted.append(p)
        if self.reject:
            raise ActionRejectedError(self.reject, "recusado")


class _Registry:
    def __init__(self, on: bool = True) -> None:
        self.on = on

    def active(self, fid: str) -> bool:
        return self.on


def _feature(
    tmp_path: Path,
    *,
    phase: str = "Lobby",
    lobby: Any = ALONE,
    on: bool = True,
    opts: AutoAcceptInvitesOpts = OPTS,
) -> tuple[InviteAccept, FakeClock, _Pipeline, list[Any]]:
    clock = FakeClock()
    settings = Settings()
    settings.features.auto_accept_invites_opts = opts
    ctx = Context(settings=settings, paths=Paths(tmp_path), clock=clock)
    pipeline = _Pipeline()
    toasts: list[Any] = []
    inv = InviteAccept(ctx, _Registry(on), pipeline, _Gateway(lobby), TaskSet(), random.Random(5))  # type: ignore[arg-type]
    ctx.state._snap = ctx.state.snapshot.model_copy(  # fase sem passar pelo conector
        update={"gameflow": ctx.state.snapshot.gameflow.model_copy(update={"phase": phase})}
    )
    return inv, clock, pipeline, toasts


async def _adv(clock: FakeClock, seconds: float) -> None:
    """Deixa a tarefa agendada chegar ao sleep, avanca o relogio e deixa ela terminar."""
    for _ in range(20):
        await asyncio.sleep(0)
    await clock.advance(seconds)
    for _ in range(20):
        await asyncio.sleep(0)


def _last(inv: InviteAccept) -> Any:
    return inv.ctx.state.snapshot.invites["last"]


@pytest.mark.asyncio
async def test_aceita_entre_1_5_e_4_5_s_uma_vez_so(tmp_path: Path) -> None:
    inv, clock, pipeline, _ = _feature(tmp_path)
    await inv.on_invitations([INVITE])
    assert _last(inv)["outcome"] == "scheduled"
    delay = _last(inv)["delay_ms"]
    assert 1500 <= delay <= 4500
    # Oscilacao do aceite: o mesmo convite chega de novo enquanto agendado.
    await inv.on_invitations([INVITE])
    await _adv(clock, delay / 1000 - 0.01)
    assert pipeline.submitted == []
    await _adv(clock, 0.02)
    await asyncio.sleep(0)
    assert [p.params["invitation_id"] for p in pipeline.submitted] == [IID]
    assert _last(inv)["outcome"] == "accepted" and _last(inv)["from_name"] == "Amigo#BR1"
    await inv.on_invitations([INVITE])  # reaparece Pending depois do aceite
    await _adv(clock, 5)
    assert len(pipeline.submitted) == 1


@pytest.mark.asyncio
async def test_lobby_com_outras_pessoas_nao_aceita(tmp_path: Path) -> None:
    inv, clock, pipeline, _ = _feature(tmp_path, lobby=WITH_OTHERS)
    await inv.on_invitations([INVITE])
    await _adv(clock, 5)
    await asyncio.sleep(0)
    assert pipeline.submitted == []
    assert _last(inv)["reason"] == "party_has_others"


@pytest.mark.asyncio
async def test_opcao_explicita_aceita_mesmo_em_grupo(tmp_path: Path) -> None:
    opts = AutoAcceptInvitesOpts(friends=[FRIEND], allow_leave_party=True)
    inv, clock, pipeline, _ = _feature(tmp_path, lobby=WITH_OTHERS, opts=opts)
    await inv.on_invitations([INVITE])
    await _adv(clock, 5)
    await asyncio.sleep(0)
    assert len(pipeline.submitted) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["Matchmaking", "ChampSelect", "InProgress"])
async def test_fase_ruim_ignora_com_motivo(tmp_path: Path, phase: str) -> None:
    inv, clock, pipeline, _ = _feature(tmp_path, phase=phase)
    await inv.on_invitations([INVITE])
    await _adv(clock, 5)
    assert pipeline.submitted == []
    assert _last(inv)["reason"] == "phase" and _last(inv)["phase"] == phase


@pytest.mark.asyncio
async def test_reavalia_quando_a_fase_vira_lobby(tmp_path: Path) -> None:
    """Cenario 06: o convite chega em PreEndOfGame e o aceite so vale ao entrar no Lobby."""
    inv, clock, pipeline, _ = _feature(tmp_path, phase="PreEndOfGame")
    await inv.on_invitations([INVITE])
    assert _last(inv)["outcome"] == "waiting"
    inv.gateway.rest[URI] = [INVITE]  # type: ignore[attr-defined]
    snap = inv.ctx.state.snapshot
    inv.ctx.state._snap = snap.model_copy(
        update={"gameflow": snap.gameflow.model_copy(update={"phase": "Lobby"})}
    )
    await inv.on_phase("Lobby")
    await _adv(clock, 5)
    await asyncio.sleep(0)
    assert len(pipeline.submitted) == 1


@pytest.mark.asyncio
async def test_amigo_nao_marcado_ou_funcao_desligada_nada_acontece(tmp_path: Path) -> None:
    inv, clock, pipeline, _ = _feature(tmp_path, opts=AutoAcceptInvitesOpts())
    await inv.on_invitations([INVITE])
    off, clock2, pipeline2, _ = _feature(tmp_path, on=False)
    await off.on_invitations([INVITE])
    await _adv(clock, 5)
    await _adv(clock2, 5)
    assert pipeline.submitted == [] and pipeline2.submitted == []
    assert _last(inv) is None and _last(off) is None


@pytest.mark.asyncio
async def test_sem_ack_ou_em_kr_a_automacao_fica_inativa(tmp_path: Path) -> None:
    settings = Settings()
    settings.features.auto_accept_invites = True
    ctx = Context(settings=settings, paths=Paths(tmp_path), clock=FakeClock())
    reg = Registry(ctx)
    assert reg.enabled("auto_accept_invites") and not reg.active("auto_accept_invites")
    reg._acks["auto_accept_invites"] = {"text_version": ACK_TEXT_VERSION, "acked_at": "x"}
    assert reg.active("auto_accept_invites")
    await ctx.state.set_slice("connection", {"state": "connected", "region": "KR"})
    assert reg.blocked_reason("auto_accept_invites") == "region_kr"
    assert not reg.active("auto_accept_invites")
    assert "auto_accept_invites" not in reg.automation()


class _BrokenLobbyGateway(_Gateway):
    """Revisao do lote 1: a leitura do lobby falha (client ocupado) no momento do aceite."""

    def __init__(self, status: int = 0) -> None:
        super().__init__()
        self.status = status

    async def get(self, path: str) -> LcuResponse:
        if path == LOBBY_URI:
            if not self.status:
                raise LcuUnavailable("timeout")
            return LcuResponse(self.status, {})
        return await super().get(path)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [0, 500])
async def test_revisao_lobby_ilegivel_nao_aceita_para_nao_sair_do_grupo(
    tmp_path: Path, status: int
) -> None:
    inv, clock, pipeline, _ = _feature(tmp_path)
    inv.gateway = _BrokenLobbyGateway(status)  # type: ignore[assignment]
    await inv.on_invitations([INVITE])
    await _adv(clock, 5)
    await asyncio.sleep(0)
    assert pipeline.submitted == []
    assert _last(inv)["outcome"] == "skipped" and _last(inv)["reason"] == "lobby_unknown"


@pytest.mark.asyncio
async def test_revisao_amigo_desmarcado_no_atraso_nao_gera_aviso(tmp_path: Path) -> None:
    """Convite de quem saiu da lista durante o atraso: nada aceito e nada no estado ou toast."""
    inv, clock, pipeline, _ = _feature(tmp_path)
    with inv.ctx.bus.subscribe(["toast"]) as sub:
        await inv.on_invitations([INVITE])
        assert _last(inv)["outcome"] == "scheduled"
        inv.ctx.settings.features.auto_accept_invites_opts = AutoAcceptInvitesOpts()
        await _adv(clock, 5)
        await asyncio.sleep(0)
        assert sub.qsize() == 0
    assert pipeline.submitted == []
    assert _last(inv)["outcome"] == "scheduled"
