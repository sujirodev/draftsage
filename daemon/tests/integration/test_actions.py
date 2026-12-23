# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Pipeline de acoes contra o FakeLcu (CA-06 a CA-11)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio

from draftsage.core.events import ActionExecuted, ActionRejected, SuggestionUpdated
from draftsage.features.actions import ActionRejectedError, Proposal
from draftsage.features.base import Suggestion
from draftsage.lcu.policy import PolicyBlocked
from tests.fake_lcu.app import FakeLcu, serve
from tests.integration.harness import (
    ITEM_SETS,
    PHASE,
    SESSION,
    USER_SETS,
    Running,
    running_daemon,
    seed,
    session,
    until,
)

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def d(tmp_path: Path) -> AsyncIterator[Running]:
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake) as running:
            yield running


async def enter_champ_select(d: Running, **kw: Any) -> None:
    await d.fake.emit(PHASE, "Update", "ChampSelect")
    await d.fake.emit(SESSION, "Update", session(**kw))
    await until(
        lambda: (
            (cs := d.core.ctx.state.snapshot.champ_select) is not None
            and cs["my_action"] is not None
        )
    )


def non_get(d: Running) -> list[dict[str, Any]]:
    return d.writes()


async def test_ca06_em_partida_gateway_bloqueia_e_publica_rejected(d: Running) -> None:
    await d.fake.emit(PHASE, "Update", "InProgress")
    await until(lambda: d.core.ctx.state.snapshot.gameflow.phase == "InProgress")
    with pytest.raises(PolicyBlocked):
        await d.core.gateway.write("PUT", "/lol-perks/v1/currentpage", 1, kind="runes")
    with d.core.ctx.bus.subscribe(["action.rejected"]) as sub:
        r = await d.api.post("/v1/builds/apply", json={"champion_id": 103, "parts": ["runes"]})
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "policy_blocked"
        ev = await asyncio.wait_for(sub.get(), 2)
    assert isinstance(ev, ActionRejected)
    assert ev.reason_code == "policy_blocked"
    assert non_get(d) == []
    assert d.core.db is not None
    rows = await d.core.db.fetchall("SELECT kind, action, reason_code FROM audit_log")
    assert ("action.rejected", "runes", "policy_blocked") in [tuple(r) for r in rows]


async def test_ca07_hover_manda_so_champion_id(d: Running) -> None:
    await enter_champ_select(d)
    with d.core.ctx.bus.subscribe(["action.executed"]) as sub:
        r = await d.api.post(
            "/v1/actions/hover",
            json={"champion_id": 103, "action_id": 7, "champ_select_id": "cs-1"},
        )
        assert r.status_code == 200, r.text
        assert r.json() == {"status": "executed", "action_id": 7}
        ev = await asyncio.wait_for(sub.get(), 2)
    assert isinstance(ev, ActionExecuted) and ev.kind == "hover" and ev.origin == "user"
    assert non_get(d) == [
        {
            "method": "PATCH",
            "uri": "/lol-champ-select/v1/session/actions/7",
            "body": {"championId": 103},
        }
    ]


async def test_ca08_campeao_fora_do_pickable_e_vez_errada(d: Running) -> None:
    await enter_champ_select(d)
    r = await d.api.post("/v1/actions/hover", json={"champion_id": 157})
    assert r.json() == {"status": "executed", "action_id": 7}
    assert d.writes()[-1]["body"] == {"championId": 157}
    d.fake.writes.clear()
    r = await d.api.post("/v1/actions/hover", json={"champion_id": 99})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "champion_not_pickable"
    r = await d.api.post("/v1/actions/hover", json={"champion_id": 103, "action_id": 8})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "not_my_turn"
    await d.api.put("/v1/features/hover_on_click", json={"enabled": False})
    r = await d.api.post("/v1/actions/hover", json={"champion_id": 103})
    assert r.json()["error"]["code"] == "feature_disabled"
    assert non_get(d) == []


async def test_ca09_mesma_proposta_duas_vezes_uma_escrita(d: Running) -> None:
    await enter_champ_select(d)
    p = Proposal("spells", "feature", {"spells": [14, 4], "flash_on": "F"}, "cs-1:103:spells")
    first, second = await asyncio.gather(d.core.pipeline.submit(p), d.core.pipeline.submit(p))
    assert {first.status, second.status} == {"executed", "duplicate"}
    assert non_get(d) == [
        {
            "method": "PATCH",
            "uri": "/lol-champ-select/v1/session/my-selection",
            "body": {"spell1Id": 14, "spell2Id": 4},
        }
    ]


async def test_ca10_item_sets_mesclados_sem_duplicar(d: Running) -> None:
    for _ in range(2):
        r = await d.api.post("/v1/builds/apply", json={"champion_id": 103, "parts": ["items"]})
        assert r.json() == {
            "results": [{"part": "items", "status": "applied", "reason": None, "message": None}]
        }
    puts = [w for w in non_get(d) if w["uri"] == ITEM_SETS]
    assert len(puts) == 2
    for w in puts:
        sets = w["body"]["itemSets"]
        assert [s["uid"] for s in sets] == ["user-a", "user-b", "draftsage-103-middle"]
        assert sets[:2] == USER_SETS
        assert sets[2]["title"].startswith("[draftsage]")
        assert sets[2]["associatedChampions"] == [103]
        assert sets[2]["blocks"][0]["items"] == [
            {"id": "1056", "count": 1},
            {"id": "2003", "count": 1},
        ]


async def test_ca11_sem_espaco_de_runas_nao_apaga_nada(d: Running) -> None:
    d.fake.set("/lol-perks/v1/inventory", {"canAddCustomPage": False, "ownedPageCount": 10})
    with d.core.ctx.bus.subscribe(["action.rejected"]) as sub:
        r = await d.api.post("/v1/builds/apply", json={"champion_id": 103, "parts": ["runes"]})
        assert r.status_code == 200
        assert r.json()["results"][0]["reason"] == "no_rune_page_slot"
        ev = await asyncio.wait_for(sub.get(), 2)
    assert isinstance(ev, ActionRejected) and ev.reason_code == "no_rune_page_slot"
    assert non_get(d) == []


async def test_runas_cria_pagina_e_depois_reaproveita_a_propria(d: Running) -> None:
    r = await d.api.post("/v1/builds/apply", json={"champion_id": 103, "parts": ["runes"]})
    assert r.json()["results"][0]["status"] == "applied"
    post, current = non_get(d)
    assert post["method"] == "POST" and post["uri"] == "/lol-perks/v1/pages"
    assert post["body"]["name"].startswith("[draftsage]")
    assert post["body"]["selectedPerkIds"][:2] == [8112, 8139]
    assert current == {"method": "PUT", "uri": "/lol-perks/v1/currentpage", "body": 900}

    d.fake.set(
        "/lol-perks/v1/pages",
        [
            {"id": 1, "name": "Pagina do usuario", "isEditable": True},
            {"id": 900, "name": "[draftsage] 103 middle", "isEditable": True},
        ],
    )
    d.fake.writes.clear()
    await d.api.post("/v1/builds/apply", json={"champion_id": 103, "parts": ["runes"]})
    put, current = non_get(d)
    assert (put["method"], put["uri"], put["body"]["id"]) == ("PUT", "/lol-perks/v1/pages/900", 900)
    assert current["body"] == 900

    # Nota historica: pagina "[lol-agent]" do nome antigo e reutilizada e renomeada.
    d.fake.set(
        "/lol-perks/v1/pages",
        [
            {"id": 1, "name": "Pagina do usuario", "isEditable": True},
            {"id": 901, "name": "[lol-agent] 103 middle", "isEditable": True},
        ],
    )
    d.fake.writes.clear()
    await d.api.post("/v1/builds/apply", json={"champion_id": 103, "parts": ["runes"]})
    put, current = non_get(d)
    assert (put["uri"], put["body"]["id"]) == ("/lol-perks/v1/pages/901", 901)
    assert put["body"]["name"].startswith("[draftsage]")
    assert current["body"] == 901


async def test_sem_client_apply_responde_409(tmp_path: Path) -> None:
    async with running_daemon(tmp_path, FakeLcu(), connect=False) as d:
        r = await d.api.post("/v1/builds/apply", json={"champion_id": 103})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "lcu_disconnected"
        with pytest.raises(ActionRejectedError) as e:
            await d.core.pipeline.submit(Proposal("hover", "user", {"champion_id": 1}))
        assert e.value.code == "lcu_disconnected"


async def test_get_builds_e_spells_com_flash_em_d(d: Running) -> None:
    r = await d.api.get("/v1/builds", params={"champion_id": 103, "position": "middle"})
    assert r.status_code == 200
    assert r.json()["champion_id"] == 103
    assert r.json()["source"] == "opgg_mcp"
    await enter_champ_select(d)
    r = await d.api.post("/v1/builds/apply", json={"champion_id": 103, "parts": ["spells"]})
    assert r.json()["results"][0]["status"] == "applied"
    assert non_get(d)[-1]["body"] == {"spell1Id": 4, "spell2Id": 14}


class FakeRanker:
    def __init__(self) -> None:
        self.calls: list[tuple[str, list[int]]] = []

    async def suggest(
        self,
        champ_select: dict[str, Any],
        action_type: str,
        candidates: Sequence[int],
        *,
        limit: int = 3,
    ) -> list[Suggestion]:
        self.calls.append((action_type, list(candidates)))
        return [
            Suggestion(champion_id=99, score=0.9, reason="fora do pool"),
            Suggestion(champion_id=103, score=0.8, reason="counter"),
        ]


async def test_ranker_injetado_preenche_sugestoes(tmp_path: Path) -> None:
    ranker = FakeRanker()
    async with serve(FakeLcu()) as fake:
        seed(fake)
        async with running_daemon(tmp_path, fake, ranker=ranker) as d:
            with d.core.ctx.bus.subscribe(["suggestion.updated"]) as sub:
                await enter_champ_select(d)
                ev = await asyncio.wait_for(sub.get(), 2)
            assert isinstance(ev, SuggestionUpdated)
            assert ev.suggestions is not None
            assert [i["champion_id"] for i in ev.suggestions["items"]] == [103]
            assert ev.suggestions["action_type"] == "pick"
            assert ev.suggestions["champ_select_id"] == "cs-1"
            assert ranker.calls[0] == ("pick", [1, 103, 157, 238])
            r = await d.api.post("/v1/suggestions/refresh")
            assert r.json()["suggestions"]["for_action_id"] == 7
            assert d.writes() == []


async def test_gateway_item_sets_com_query_ainda_confere_o_merge(d: Running) -> None:
    with pytest.raises(PolicyBlocked):
        await d.core.gateway.write("PUT", f"{ITEM_SETS}?x=1", {"itemSets": []}, kind="item_sets")
    assert non_get(d) == []


async def test_gateway_nao_sobrescreve_pagina_de_runas_do_usuario(d: Running) -> None:
    body = {"id": 1, "name": "[draftsage] x", "current": True}
    with pytest.raises(PolicyBlocked):
        await d.core.gateway.write("PUT", "/lol-perks/v1/pages/1", body, kind="runes")
    assert non_get(d) == []


@pytest.mark.parametrize(("queue", "mode"), [(1750, "rift"), (1750, "aram"), (2400, "rift")])
async def test_revisao_import_manual_de_outro_modo_na_champ_select(
    d: Running, queue: int, mode: str
) -> None:
    """Build de Rift (ou de ARAM) pedida com `mode` explicito na champ select da Arena ou do ARAM:
    nada de runas, feiticos ou item set do modo errado."""
    await d.fake.emit(PHASE, "Update", "ChampSelect")
    await d.fake.emit(SESSION, "Update", session() | {"queueId": queue})
    await until(lambda: (d.core.ctx.state.snapshot.champ_select or {}).get("queue_id") == queue)
    r = await d.api.post("/v1/builds/apply", json={"champion_id": 103, "mode": mode})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "unsupported_mode"
    assert non_get(d) == []
