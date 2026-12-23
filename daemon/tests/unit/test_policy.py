# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
from __future__ import annotations

from typing import Any

import pytest

from draftsage.features.item_sets import merge_item_sets
from draftsage.lcu.policy import (
    PolicyBlocked,
    PolicyGuard,
    check_item_sets_merge,
    check_rune_page_owned,
)

ACTION = "/lol-champ-select/v1/session/actions/7"


def check(
    method: str,
    path: str,
    body: Any = None,
    *,
    kind: str,
    phase: str = "ChampSelect",
    read_only: bool = False,
    automation: frozenset[str] = frozenset(),
) -> None:
    PolicyGuard().check(
        method, path, body, kind=kind, phase=phase, read_only=read_only, automation=automation
    )


def blocked(*args: Any, code: str = "policy_blocked", **kw: Any) -> None:
    with pytest.raises(PolicyBlocked) as e:
        check(*args, **kw)
    assert e.value.code == code


def test_get_sempre_passa_mesmo_em_partida() -> None:
    check("GET", "/lol-gameflow/v1/gameflow-phase", kind="x", phase="InProgress", read_only=True)


def test_hover_so_com_champion_id() -> None:
    check("PATCH", ACTION, {"championId": 103}, kind="hover")
    blocked("PATCH", ACTION, {"championId": 103, "completed": True}, kind="hover")
    blocked("PATCH", ACTION, {"championId": 103, "completed": False}, kind="hover")
    blocked("PATCH", ACTION, {}, kind="hover")


def test_lock_e_ban_exigem_automacao_ativa() -> None:
    body = {"championId": 103, "completed": True}
    blocked("PATCH", ACTION, body, kind="lock")
    check("PATCH", ACTION, body, kind="lock", automation=frozenset({"auto_lock"}))
    blocked("PATCH", ACTION, body, kind="ban", automation=frozenset({"auto_lock"}))
    check("PATCH", ACTION, body, kind="ban", automation=frozenset({"auto_ban"}))
    blocked("PATCH", ACTION, {"championId": 1}, kind="lock", automation=frozenset({"auto_lock"}))


@pytest.mark.parametrize("phase", ["InProgress", "Reconnect", "GameStart", "WaitingForStats"])
def test_nenhuma_escrita_em_partida(phase: str) -> None:
    blocked("PUT", "/lol-perks/v1/currentpage", 5, kind="runes", phase=phase)


def test_read_only_bloqueia_tudo() -> None:
    blocked("PATCH", ACTION, {"championId": 1}, kind="hover", read_only=True, code="read_only")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/lol-matchmaking/v1/ready-check/decline"),
        ("POST", "/lol-champ-select/v1/session/actions/7/complete"),
        ("POST", "/lol-lobby/v1/lobby/custom/cancel-champ-select"),
        ("POST", "/lol-login/v1/session/invoke"),
        ("POST", "/riotclient/kill-and-restart-ux"),
        ("POST", "/process-control/v1/process/quit"),
        ("DELETE", "/lol-perks/v1/pages/5"),
        ("POST", "/lol-chat/v1/conversations"),
    ],
)
def test_lista_negra_e_fora_da_allowlist(method: str, path: str) -> None:
    blocked(method, path, {}, kind="hover", automation=frozenset({"auto_accept"}))


def test_accept_exige_auto_accept_e_fase_ready_check() -> None:
    url = "/lol-matchmaking/v1/ready-check/accept"
    blocked("POST", url, kind="accept", phase="ReadyCheck")
    blocked("POST", url, kind="accept", phase="Lobby", automation=frozenset({"auto_accept"}))
    check("POST", url, kind="accept", phase="ReadyCheck", automation=frozenset({"auto_accept"}))


def test_runas_so_em_pagina_propria_e_tipo_certo() -> None:
    check("PUT", "/lol-perks/v1/pages/9", {"name": "[draftsage] Ahri"}, kind="runes", phase="None")
    check("POST", "/lol-perks/v1/pages", {"name": "[draftsage] Ahri"}, kind="runes")
    blocked("PUT", "/lol-perks/v1/pages/9", {"name": "Minha pagina"}, kind="runes")
    blocked("PUT", "/lol-perks/v1/pages/9", {"name": "[draftsage] x"}, kind="item_sets")


def test_spells_so_no_champ_select() -> None:
    url = "/lol-champ-select/v1/session/my-selection"
    check("PATCH", url, {"spell1Id": 4, "spell2Id": 14}, kind="spells")
    blocked("PATCH", url, {"spell1Id": 4, "spell2Id": 14}, kind="spells", phase="Lobby")


def test_item_sets_merge_exige_todos_os_sets_do_usuario() -> None:
    before = {
        "itemSets": [
            {"uid": "a", "title": "Meu set"},
            {"uid": "draftsage-1-middle", "title": "[draftsage] velho"},
        ]
    }
    check_item_sets_merge(before, {"itemSets": [before["itemSets"][0], {"uid": "novo"}]})
    with pytest.raises(PolicyBlocked):
        check_item_sets_merge(before, {"itemSets": [{"uid": "novo"}]})
    with pytest.raises(PolicyBlocked):
        check_item_sets_merge(None, {"itemSets": []})
    with pytest.raises(PolicyBlocked):
        check_item_sets_merge(before, {"sets": []})


@pytest.mark.parametrize(
    "path",
    [
        "/lol-perks/v1/currentpage\n",
        "/lol-perks/v1/currentpage?x=1",
        "/lol-perks/v1/currentpage#x",
    ],
)
def test_caminho_com_sufixo_nao_passa_pela_allowlist(path: str) -> None:
    blocked("PUT", path, 5, kind="runes", phase="None")


def test_item_sets_merge_recusa_set_do_usuario_alterado() -> None:
    before = {"itemSets": [{"uid": "a", "title": "Meu set", "blocks": [{"type": "x"}]}]}
    with pytest.raises(PolicyBlocked):
        check_item_sets_merge(
            before, {"itemSets": [{"uid": "a", "title": "Meu set", "blocks": []}]}
        )


def test_prefixo_antigo_lol_agent_continua_nosso() -> None:
    # Nota historica: paginas e sets "[lol-agent]" vem do nome antigo do projeto.
    pages = [{"id": 1, "name": "[lol-agent] Ahri"}, {"id": 2, "name": "Minha"}]
    check_rune_page_owned(pages, 1)
    with pytest.raises(PolicyBlocked):
        check_rune_page_owned(pages, 2)
    blocked("PUT", "/lol-perks/v1/pages/1", {"name": "[lol-agent] x"}, kind="runes")
    old = {"uid": "lol-agent-103-middle", "title": "[lol-agent] Ahri"}
    mine = {"uid": "a", "title": "Meu set"}
    new = {"uid": "draftsage-103-middle", "title": "[draftsage] Ahri"}
    merged = merge_item_sets({"itemSets": [mine, old]}, new)
    assert merged["itemSets"] == [mine, new]
    check_item_sets_merge({"itemSets": [mine, old]}, merged)
