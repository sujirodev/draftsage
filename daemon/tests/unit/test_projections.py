# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from draftsage.core import reducers
from draftsage.core.state import StateStore
from draftsage.lcu.projections import (
    patch_from_version,
    project_champ_select,
    queue_kind,
    region_from_locale,
)
from draftsage.lcu.wamp import parse_message, topic_for
from tests.fake_lcu import scenario

NOW = datetime(2026, 12, 22, 4, 0, tzinfo=UTC)


def _last_session() -> dict[str, Any]:
    items = scenario.load("practice_tool_champ_select.jsonl")
    sessions = [
        it["data"]
        for it in items
        if it["uri"] == "/lol-champ-select/v1/session" and it.get("eventType") == "Update"
    ]
    return sessions[-1]  # type: ignore[no-any-return]


def test_projecao_da_sessao_real_de_practice_tool() -> None:
    cs = project_champ_select(_last_session(), received_at=NOW, pickable_ids_count=173)
    assert cs is not None
    assert cs["queue_kind"] == "custom"
    assert cs["local_cell_id"] == 0
    assert cs["my_action"] == {"id": 0, "type": "pick", "is_in_progress": True, "champion_id": 2}
    assert cs["timer"]["phase"] == "BAN_PICK"
    assert cs["timer"]["received_at"] == "2026-12-22T04:00:00Z"
    assert cs["my_position"] is None
    assert cs["ally_champion_ids"] == []
    assert cs["locked"] is False
    assert cs["pickable_ids_count"] == 173
    assert len(cs["id"]) == 36


def test_projecao_ranked_sem_nomes_com_bans_e_lock() -> None:
    session = {
        "id": "abc",
        "queueId": 420,
        "isCustomGame": False,
        "localPlayerCellId": 2,
        "myTeam": [
            {"cellId": 2, "championId": 103, "assignedPosition": "MIDDLE", "gameName": "Alguem"},
            {"cellId": 1, "championId": 157, "puuid": "p-1"},
        ],
        "theirTeam": [
            {"cellId": 5, "championId": 238, "spell1Id": 4, "spell2Id": 11, "puuid": "p-9"},
            {"cellId": 6, "championId": 0, "championPickIntent": 82, "gameName": "Outro"},
        ],
        "actions": [
            [{"id": 1, "actorCellId": 2, "type": "ban", "completed": True, "championId": 555}],
            [{"id": 7, "actorCellId": 2, "type": "pick", "completed": True, "championId": 103}],
        ],
        "bans": {"myTeamBans": [555], "theirTeamBans": [39, 0]},
        "timer": {"phase": "FINALIZATION", "adjustedTimeLeftInPhase": 23000},
    }
    cs = project_champ_select(session, received_at=NOW)
    assert cs is not None
    assert cs["queue_kind"] == "ranked_solo_duo"
    assert cs["my_position"] == "middle"
    assert cs["my_champion_id"] == 103
    assert cs["ally_champion_ids"] == [157]
    assert cs["enemy_champion_ids"] == [238, 0]
    assert cs["enemies"] == [
        {"cell_id": 5, "champion_id": 238, "pick_intent_id": 0, "spell_ids": [4, 11]},
        {"cell_id": 6, "champion_id": 0, "pick_intent_id": 82, "spell_ids": [0, 0]},
    ]
    assert cs["banned_champion_ids"] == [555, 39]
    assert cs["locked"] is True
    assert cs["my_action"] is None
    dumped = repr(cs)
    assert "Alguem" not in dumped and "p-1" not in dumped
    assert "p-9" not in dumped and "Outro" not in dumped


def test_bans_por_actions_quando_lista_vazia() -> None:
    session = {
        "localPlayerCellId": 0,
        "actions": [
            [{"id": 3, "actorCellId": 4, "type": "ban", "completed": True, "championId": 9}]
        ],
    }
    cs = project_champ_select(session, received_at=NOW)
    assert cs is not None
    assert cs["banned_champion_ids"] == [9]
    assert project_champ_select(None, received_at=NOW) is None
    assert project_champ_select({"x": 1}, received_at=NOW) is None


@pytest.mark.parametrize(
    ("session", "expected"),
    [
        ({"queueId": 420}, "ranked_solo_duo"),
        ({"queueId": 440}, "ranked_flex"),
        ({"queueId": 3140, "isCustomGame": True}, "custom"),
        ({"queueId": 999}, "other"),
        ({"queueId": -1}, None),
        ({}, None),
    ],
)
def test_queue_kind(session: dict[str, Any], expected: str | None) -> None:
    assert queue_kind(session) == expected


def test_patch_e_regiao() -> None:
    assert patch_from_version("16.24.8469498+branch.releases-16-24.code") == "16.24"
    assert patch_from_version("x") is None
    assert patch_from_version(None) is None
    assert region_from_locale({"region": "kr", "locale": "ko_KR"}) == "KR"
    assert region_from_locale("x") is None


def test_wamp_parse_e_topico() -> None:
    assert topic_for("/lol-gameflow/v1/gameflow-phase") == (
        "OnJsonApiEvent_lol-gameflow_v1_gameflow-phase"
    )
    raw = '[8,"OnJsonApiEvent",{"data":"Lobby","eventType":"Update","uri":"/x"}]'
    ev = parse_message(raw)
    assert ev is not None
    assert (ev.uri, ev.event_type, ev.data, ev.size) == ("/x", "Update", "Lobby", len(raw))
    assert parse_message("") is None
    assert parse_message("nao json") is None
    assert parse_message("[0, 1, 2]") is None


@pytest.mark.asyncio
async def test_reducers_no_store() -> None:
    store = StateStore()
    await store.apply(reducers.connection("connecting", NOW))
    await store.apply(reducers.connection("connected", NOW, region="BR", patch="16.24"))
    await store.apply(reducers.gameflow_phase("ChampSelect"))
    cs = project_champ_select(_last_session(), received_at=NOW)
    patches = await store.apply(reducers.champ_select(cs))
    assert [p.slice for p in patches] == ["champ_select"]
    snap = store.snapshot
    assert snap.connection.state == "connected" and snap.connection.region == "BR"
    assert snap.gameflow.phase == "ChampSelect"
    assert snap.champ_select is not None

    # Sair do champ select limpa a fatia; cair a conexao limpa fase, regiao e patch.
    await store.apply(reducers.gameflow_phase("Lobby"))
    assert store.snapshot.champ_select is None
    rev = store.rev
    await store.apply(reducers.connection("waiting_client", NOW))
    snap = store.snapshot
    assert snap.rev == rev + 1
    assert snap.gameflow.phase == "None"
    assert snap.connection.region is None and snap.connection.patch is None

    # Mesmo valor nao gera rev novo.
    assert await store.apply(reducers.connection("waiting_client", NOW)) == []
