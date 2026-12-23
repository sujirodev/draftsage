# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""AJ-06: sugestoes recalculam na troca de rota e descartam resposta pedida com a rota antiga."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from draftsage.builds.arena import ArenaChampion, ArenaDuo, ArenaTierRow
from draftsage.config.settings import Paths, Settings
from draftsage.core.supervisor import Context
from draftsage.features.advisor_feature import AdvisorFeature
from draftsage.features.base import Suggestion
from draftsage.features.pick_ban_suggest import PickBanSuggest, _signature
from draftsage.features.tasks import TaskSet
from draftsage.lcu.projections import project_champ_select


class _Registry:
    def active(self, fid: str) -> bool:
        return True

    def active_in(self, fid: str, mode: str | None = None) -> bool:
        return True


class _Resp:
    def __init__(self) -> None:
        self.ok = True
        self.body = [1, 2, 3]


class _Gateway:
    async def get(self, uri: str) -> _Resp:
        return _Resp()


class _SlowRanker:
    """Primeira chamada espera `gate` (advisor lento); as seguintes respondem na hora."""

    def __init__(self) -> None:
        self.gate = asyncio.Event()
        self.positions: list[str | None] = []

    async def suggest(
        self, cs: dict[str, Any], action_type: str, candidates: Any, *, limit: int = 3
    ) -> list[Suggestion]:
        self.positions.append(cs.get("my_position"))
        if len(self.positions) == 1:
            await self.gate.wait()
        cid = 1 if cs.get("my_position") == "top" else 2
        return [Suggestion(champion_id=cid, score=1.0, reason="x", source="advisor")]


def _cs(position: str) -> dict[str, Any]:
    return {
        "id": "cs1",
        "my_position": position,
        "my_action": {"id": 7, "type": "pick", "is_in_progress": True, "champion_id": 0},
    }


@pytest.mark.asyncio
async def test_troca_de_rota_recalcula_e_descarta_resposta_da_rota_antiga(tmp_path: Path) -> None:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    ranker = _SlowRanker()
    tasks = TaskSet()
    feat = PickBanSuggest(ctx, _Registry(), _Gateway(), tasks, ranker)  # type: ignore[arg-type]

    await ctx.state.set_slice("champ_select", _cs("top"))
    feat.on_champ_select(_cs("top"))
    await asyncio.sleep(0)
    await ctx.state.set_slice("champ_select", _cs("middle"))
    feat.on_champ_select(_cs("middle"))
    for _ in range(5):
        await asyncio.sleep(0)
    assert ctx.state.snapshot.suggestions["items"][0]["champion_id"] == 2

    ranker.gate.set()  # a resposta da rota top chega depois da de middle
    for _ in range(5):
        await asyncio.sleep(0)
    assert ranker.positions == ["top", "middle"]
    assert ctx.state.snapshot.suggestions["items"][0]["champion_id"] == 2
    await tasks.cancel_all()


@pytest.mark.asyncio
async def test_resposta_da_acao_anterior_nao_sobrescreve_a_atual(tmp_path: Path) -> None:
    """Revisao do lote 1: advisor lento no ban responde depois que a vez de pick ja comecou."""
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    ranker = _SlowRanker()
    tasks = TaskSet()
    feat = PickBanSuggest(ctx, _Registry(), _Gateway(), tasks, ranker)  # type: ignore[arg-type]
    ban = _cs("top") | {"my_action": {"id": 3, "type": "ban", "is_in_progress": True}}
    pick = _cs("top")

    await ctx.state.set_slice("champ_select", ban)
    feat.on_champ_select(ban)
    await asyncio.sleep(0)
    await ctx.state.set_slice("champ_select", pick)
    feat.on_champ_select(pick)
    for _ in range(5):
        await asyncio.sleep(0)
    assert ctx.state.snapshot.suggestions["for_action_id"] == 7

    ranker.gate.set()  # a resposta do ban chega depois
    for _ in range(5):
        await asyncio.sleep(0)
    assert ctx.state.snapshot.suggestions["for_action_id"] == 7
    assert ctx.state.snapshot.suggestions["action_type"] == "pick"
    await tasks.cancel_all()


class _QueueRanker:
    """Responde com a fonte da fila, na ordem (AJ-04)."""

    def __init__(self, *sources: str) -> None:
        self.sources = list(sources)

    async def suggest(
        self, cs: dict[str, Any], action_type: str, candidates: Any, *, limit: int = 3
    ) -> list[Suggestion]:
        src = self.sources.pop(0)
        cid = 1 if src == "advisor" else 3
        return [Suggestion(champion_id=cid, score=1.0, reason="x", source=src)]


def _feat(ctx: Context, ranker: Any) -> PickBanSuggest:
    registry: Any = _Registry()
    gateway: Any = _Gateway()
    return PickBanSuggest(ctx, registry, gateway, TaskSet(), ranker)


@pytest.mark.asyncio
async def test_aj04_lista_do_advisor_fica_marcada_stale_quando_cai_no_ranqueador(
    tmp_path: Path,
) -> None:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    feat = _feat(ctx, _QueueRanker("advisor", "ranker", "advisor"))
    await ctx.state.set_slice("champ_select", _cs("top"))
    seen: list[dict[str, Any] | None] = []
    for _ in range(3):
        seen.append(await feat.refresh())
    assert [v["items"][0]["source"] for v in seen if v] == ["advisor", "advisor", "advisor"]
    assert [bool(v.get("stale")) for v in seen if v] == [False, True, False]


@pytest.mark.asyncio
async def test_aj04_outra_acao_nao_reaproveita_a_lista_do_advisor(tmp_path: Path) -> None:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    feat = _feat(ctx, _QueueRanker("advisor", "ranker"))
    ban = _cs("top") | {"my_action": {"id": 3, "type": "ban", "is_in_progress": True}}
    await ctx.state.set_slice("champ_select", ban)
    assert (await feat.refresh() or {})["items"][0]["source"] == "advisor"
    await ctx.state.set_slice("champ_select", _cs("top"))
    value = await feat.refresh() or {}
    assert value["items"][0]["source"] == "ranker"
    assert "stale" not in value


class _GatedRanker:
    """Revisao: o 1o recalculo (advisor lento que cai no ranqueador) termina depois do 2o."""

    def __init__(self) -> None:
        self.gate = asyncio.Event()
        self.calls = 0

    async def suggest(
        self, cs: dict[str, Any], action_type: str, candidates: Any, *, limit: int = 3
    ) -> list[Suggestion]:
        self.calls += 1
        if self.calls == 1:
            await self.gate.wait()
            return [Suggestion(champion_id=3, score=1.0, reason="x", source="ranker")]
        return [Suggestion(champion_id=1, score=1.0, reason="x", source="advisor")]


@pytest.mark.asyncio
async def test_aj04_recalculo_antigo_que_termina_depois_nao_sobrescreve_o_novo(
    tmp_path: Path,
) -> None:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    ranker = _GatedRanker()
    tasks = TaskSet()
    feat = PickBanSuggest(ctx, _Registry(), _Gateway(), tasks, ranker)  # type: ignore[arg-type]
    first = _cs("top")
    second = first | {"ally_champion_ids": [25]}  # hover de aliado: mesma acao, novo recalculo
    await ctx.state.set_slice("champ_select", first)
    feat.on_champ_select(first)
    await asyncio.sleep(0)
    await ctx.state.set_slice("champ_select", second)
    feat.on_champ_select(second)
    for _ in range(5):
        await asyncio.sleep(0)
    assert ctx.state.snapshot.suggestions["items"][0]["source"] == "advisor"
    ranker.gate.set()
    for _ in range(5):
        await asyncio.sleep(0)
    assert ctx.state.snapshot.suggestions["items"][0]["source"] == "advisor"
    await tasks.cancel_all()


class _MasteryGateway:
    async def get(self, uri: str) -> Any:
        r = _Resp()
        r.ok, r.body = False, None
        return r


@pytest.mark.asyncio
async def test_revisao_intent_de_aliado_nao_vira_sugestao_de_ban_nem_de_pick(
    tmp_path: Path,
) -> None:
    """Cenario 02 (flex em grupo): aliados mostram intent (90, 82) durante a minha vez de ban."""
    session = {
        "id": "cs1",
        "queueId": 440,
        "localPlayerCellId": 0,
        "myTeam": [
            {"cellId": 0, "championId": 0, "assignedPosition": "bottom"},
            {"cellId": 1, "championId": 0, "championPickIntent": 90},
            {"cellId": 2, "championId": 0, "championPickIntent": 82},
        ],
        "theirTeam": [{"cellId": 5, "championId": 0}],
        "actions": [[{"id": 5, "actorCellId": 0, "type": "ban", "isInProgress": True}]],
        "bans": {"myTeamBans": [], "theirTeamBans": []},
        "timer": {"adjustedTimeLeftInPhase": 20000},
    }
    cs = project_champ_select(session, received_at=datetime(2026, 12, 22, tzinfo=UTC))
    assert cs is not None and cs["ally_pick_intent_ids"] == [90, 82]
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    advisor = AdvisorFeature(ctx, _Registry(), _MasteryGateway(), None)  # type: ignore[arg-type]
    for action in ("ban", "pick"):
        actx = await advisor.context(cs, action, [90, 82, 3])  # type: ignore[arg-type]
        assert {90, 82} <= actx.rank_input.unavailable_ids
    # Novo intent de aliado muda a assinatura: as sugestoes recalculam.
    other = cs | {"ally_pick_intent_ids": [90]}
    assert _signature(cs, "bottom") != _signature(other, "bottom")


class _ArenaData:
    """Tier list com 876 no topo; 222 (alvo do meu hover de ban) faz dupla forte com 876."""

    async def tier_list(self, patch: str) -> list[ArenaTierRow]:
        return [
            ArenaTierRow(champion_id=c, win_rate=wr, games=5000)
            for c, wr in [(876, 0.6), (888, 0.59), (902, 0.58), (14, 0.57)]
        ]

    async def champion(self, champion_id: int, patch: str, tier: str) -> ArenaChampion:
        duos = [ArenaDuo(champion_id=876, win_rate=0.62, games=500)] if champion_id == 222 else []
        return ArenaChampion(
            champion_id=champion_id, patch=patch, tier=tier, games=1, win_rate=0.5, duos=duos
        )


@pytest.mark.asyncio
async def test_revisao_arena_hover_de_ban_nao_conta_como_meu_campeao(tmp_path: Path) -> None:
    """Na vez de ban da Arena o campeao da acao e o alvo do ban, nao o meu campeao: as duplas
    dele nao podem tirar 876 das sugestoes de ban."""
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    await ctx.state.set_slice("connection", {"state": "connected", "patch": "16.24"})
    arena: Any = _ArenaData()
    advisor = AdvisorFeature(ctx, _Registry(), _MasteryGateway(), None, arena=arena)  # type: ignore[arg-type]
    cs = {
        "id": "cs-a",
        "mode": "arena",
        "my_champion_id": 0,
        "my_action": {"id": 3, "type": "ban", "is_in_progress": True, "champion_id": 222},
        "partners": [],
    }
    items = await advisor.suggest(cs, "ban", [876, 888, 902, 14, 222])
    assert items[0].champion_id == 876


class _GatedAdvisorFirst:
    """1o recalculo responde pelo advisor quando `gate` abre; o 2o, ja em curso, cai no
    ranqueador e termina depois do 1o."""

    def __init__(self) -> None:
        self.first, self.second = asyncio.Event(), asyncio.Event()
        self.calls = 0

    async def suggest(
        self, cs: dict[str, Any], action_type: str, candidates: Any, *, limit: int = 3
    ) -> list[Suggestion]:
        self.calls += 1
        if self.calls == 1:
            await self.first.wait()
            return [Suggestion(champion_id=1, score=1.0, reason="x", source="advisor")]
        await self.second.wait()
        return [Suggestion(champion_id=3, score=1.0, reason="x", source="ranker")]


@pytest.mark.asyncio
async def test_aj04_recalculo_que_cai_no_ranqueador_mantem_o_advisor_que_chegou_no_meio(
    tmp_path: Path,
) -> None:
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    ranker = _GatedAdvisorFirst()
    tasks = TaskSet()
    feat = PickBanSuggest(ctx, _Registry(), _Gateway(), tasks, ranker)  # type: ignore[arg-type]
    first = _cs("top")
    second = first | {"ally_pick_intent_ids": [25]}
    await ctx.state.set_slice("champ_select", first)
    feat.on_champ_select(first)
    await asyncio.sleep(0)
    await ctx.state.set_slice("champ_select", second)
    feat.on_champ_select(second)
    await _settle_loop()
    ranker.first.set()
    await _settle_loop()
    assert ctx.state.snapshot.suggestions["items"][0]["source"] == "advisor"
    ranker.second.set()
    await _settle_loop()
    value = ctx.state.snapshot.suggestions
    assert value["items"][0]["source"] == "advisor" and value.get("stale") is True
    await tasks.cancel_all()


async def _settle_loop() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_validacao_campeao_banido_ou_escolhido_sai_da_lista_mantida(tmp_path: Path) -> None:
    """Validacao do lote 1 (cenarios 02 e 03): a lista de pickable da LCU nao tira banidos nem
    escolhidos; a lista do advisor mantida no recalculo nao pode trazer esses campeoes."""
    ctx = Context(settings=Settings(), paths=Paths(tmp_path))
    feat = _feat(ctx, _QueueRanker("advisor", "ranker", "ranker"))
    await ctx.state.set_slice("champ_select", _cs("top"))
    assert (await feat.refresh() or {})["items"][0]["champion_id"] == 1

    published: list[Any] = []
    real = feat._publish

    async def spy(value: Any) -> None:
        published.append(value)
        await real(value)

    feat._publish = spy  # type: ignore[method-assign]
    await ctx.state.set_slice("champ_select", _cs("top") | {"banned_champion_ids": [1]})
    await feat.refresh()
    await ctx.state.set_slice("champ_select", _cs("top") | {"enemy_champion_ids": [1]})
    await feat.refresh()
    ids = [i["champion_id"] for v in published if v for i in v["items"]]
    assert 1 not in ids
    assert ctx.state.snapshot.suggestions["items"][0]["champion_id"] == 3
