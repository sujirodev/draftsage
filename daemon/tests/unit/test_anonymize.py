# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Anonimizador dos cenarios reais e varredura de vazamento contra a gravacao bruta."""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path
from typing import Any

import pytest

from tests.fake_lcu.anonymize import (
    REAL_DIR,
    RECORDING_IDS,
    Anonymizer,
    find_leaks,
    real_values,
    slim,
)
from tests.fake_lcu.replay import load_dir, read_recording

PUUID = "11111111-2222-4333-8444-555555555555"
OTHER = "66666666-7777-4888-9999-aaaaaaaaaaaa"


def lobby() -> dict[str, Any]:
    return {
        "partyId": "0a0a0a0a-1b1b-4c2c-8d3d-4e4e4e4e4e4e",
        "multiUserChatPassword": "eyJhbGciOi.segredo",
        "mucJwtDto": {"jwt": "eyJ.x.y", "channelClaim": "0a0a0a0a-1b1b-4c2c-8d3d-4e4e4e4e4e4e"},
        "localMember": {
            "puuid": PUUID,
            "summonerId": 1234567,
            "firstPositionPreference": "UTILITY",
            "secondPositionPreference": "TOP",
        },
        "members": [
            {"puuid": PUUID, "summonerId": 1234567, "summonerName": "", "teamId": 0},
            {"puuid": OTHER, "summonerId": 7654321, "summonerName": "", "teamId": 0},
        ],
    }


def anonymized(*docs: Any, live: bool = False) -> tuple[Anonymizer, list[Any]]:
    a = Anonymizer()
    for d in docs:
        a.collect(d, live=live)
    return a, [a.apply(d) for d in docs]


def test_mesmo_real_vira_mesmo_falso_e_estrutura_fica() -> None:
    a, (out,) = anonymized(lobby())
    me, other = out["members"]
    assert me["puuid"] == out["localMember"]["puuid"] != other["puuid"]
    assert me["summonerId"] == out["localMember"]["summonerId"] != other["summonerId"]
    assert me["summonerId"] == 9_100_001 and other["summonerId"] == 9_100_002
    assert out["localMember"]["firstPositionPreference"] == "UTILITY"
    assert out["partyId"] == out["mucJwtDto"]["channelClaim"] != lobby()["partyId"]
    assert out["multiUserChatPassword"] == out["mucJwtDto"]["jwt"] == "REDACTED"
    assert me["summonerName"] == ""  # vazio continua vazio
    assert list(out) == list(lobby())
    # deterministico: outra instancia com a mesma entrada da o mesmo resultado
    assert anonymized(lobby())[1][0] == out
    assert not find_leaks(out, a.reals())


def test_session_preserva_cell_campeao_e_posicao() -> None:
    session = {
        "id": "abcdef01-2345-4678-9abc-def012345678",
        "gameId": 1234567890,
        "localPlayerCellId": 1,
        "myTeam": [
            {
                "cellId": 1,
                "championId": 412,
                "assignedPosition": "top",
                "puuid": PUUID,
                "summonerId": 1234567,
                "obfuscatedSummonerId": 0,
                "gameName": "Nome Real",
                "tagLine": "end",
            }
        ],
        "chatDetails": {"multiUserChatId": "abcdef01-2345-4678-9abc-def012345678"},
        "timer": {"phase": "BAN_PICK", "adjustedTimeLeftInPhase": 29000},
    }
    _, (out,) = anonymized(session)
    me = out["myTeam"][0]
    assert (me["cellId"], me["championId"], me["assignedPosition"]) == (1, 412, "top")
    assert me["obfuscatedSummonerId"] == 0
    assert (me["gameName"], me["tagLine"]) == ("Jogador1", "TAG1")
    assert out["gameId"] == 9_900_000_001
    assert out["id"] == out["chatDetails"]["multiUserChatId"]
    assert out["timer"] == session["timer"]


def test_ids_dentro_de_textos_e_uri() -> None:
    a, (out,) = anonymized(
        {
            "summonerId": 1234567,
            "gameId": 1234567890,
            "puuid": PUUID,
            "multiUserChatId": "1234567890-eog",
            "pid": f"{PUUID}@br1.pvp.net",
            "email": "alguem@exemplo.com.br",
        }
    )
    assert out["multiUserChatId"] == "9900000001-eog"
    assert out["pid"] == f"{out['puuid']}@br1.pvp.net"
    assert out["email"].endswith("@example.invalid")
    assert a.text("/lol-item-sets/v1/item-sets/1234567/sets") == (
        f"/lol-item-sets/v1/item-sets/{out['summonerId']}/sets"
    )


def test_nome_e_tag_so_trocam_inteiros() -> None:
    # tag real "end" nao pode estragar "pending"; riotId completo troca dentro de textos
    a, (out,) = anonymized(
        {"gameName": "Fulano", "tagLine": "end", "riotId": "Fulano#end", "state": "pending"}
    )
    assert (out["gameName"], out["tagLine"], out["riotId"]) == ("Jogador1", "TAG1", "Jogador1#TAG1")
    assert out["state"] == "pending"
    assert a.text("morto por Fulano#end") == "morto por Jogador1#TAG1"


def test_live_troca_jogadores_e_mantem_itens() -> None:
    live = {
        "activePlayer": {"riotId": "Beltrano#abc", "riotIdGameName": "Beltrano"},
        "allPlayers": [
            {
                "riotIdGameName": "Ciclano",
                "riotIdTagLine": "xyz1",
                "summonerName": "Ciclano#xyz1",
                "items": [{"displayName": "Lamina de Doran", "itemID": 1055}],
                "championName": "Jax",
            }
        ],
        "events": {"Events": [{"KillerName": "Ciclano", "Assisters": ["Beltrano"]}]},
    }
    a, (out,) = anonymized(live, live=True)
    p = out["allPlayers"][0]
    assert p["summonerName"] == f"{p['riotIdGameName']}#{p['riotIdTagLine']}"
    assert p["items"][0] == {"displayName": "Lamina de Doran", "itemID": 1055}
    ev = out["events"]["Events"][0]
    assert ev["KillerName"] == p["riotIdGameName"]
    assert ev["Assisters"] == [out["activePlayer"]["riotIdGameName"]]
    assert not find_leaks(out, a.reals())


def test_find_leaks_acha_valor_real() -> None:
    a = Anonymizer()
    a.collect(lobby())
    reals = a.reals()
    assert find_leaks({"x": [{"y": PUUID}]}, reals) == ["$.x[0].y"]
    assert find_leaks({"n": 1234567}, reals) == ["$.n"]
    assert find_leaks({"uri": "/lol-item-sets/v1/item-sets/1234567/sets"}, reals) == ["$.uri"]
    assert find_leaks({"n": 412, "s": "top"}, reals) == []


def test_real_values_ignora_valores_falsos_do_log_do_replay(tmp_path: Path) -> None:
    """Validacao do lote 1: o daemon.jsonl da gravacao pega o log do daemon em replay, com os
    valores falsos dos cenarios; eles nao podem contar como reais."""
    (tmp_path / "lcu.jsonl").write_text("", encoding="utf-8")
    (tmp_path / "live.jsonl").write_text("", encoding="utf-8")
    fake = {"puuid": "00000000-0000-4000-a000-000000000002", "summonerId": 9100003}
    real = {"puuid": PUUID, "summonerId": 1234567}
    lines = [json.dumps({"msg": {"data": [fake, real]}})]
    (tmp_path / "daemon.jsonl").write_text("\n".join(lines), encoding="utf-8")
    reals = real_values(tmp_path)
    assert PUUID in reals.exact and 1234567 in reals.ids
    assert fake["puuid"] not in reals.exact and 9100003 not in reals.ids


def test_slim_resume_fim_de_jogo_e_sessao_do_gameflow() -> None:
    eog = {
        "gameId": 1,
        "gameLength": 1889,
        "mucJwtDto": {"jwt": "x"},
        "localPlayer": {"championId": 412, "level": 781, "stats": {"NUM_DEATHS": 3, "PERK0": 1}},
        "teams": [{"isWinningTeam": True, "players": [{"championId": 412, "wins": 9}]}],
    }
    out = slim("/lol-end-of-game/v1/eog-stats-block", eog)
    assert out["localPlayer"] == {"championId": 412, "stats": {"NUM_DEATHS": 3}}
    assert out["teams"] == [{"isWinningTeam": True, "players": [{"championId": 412, "stats": {}}]}]
    assert "mucJwtDto" not in out
    gf = {"phase": "InProgress", "map": {"id": 11, "assets": {}}, "gameData": {"gameId": 1}}
    out = slim("/lol-gameflow/v1/session", gf)
    assert out["map"] == {"id": 11} and out["gameData"]["gameId"] == 1


# Cenarios versionados ---------------------------------------------------------------------

SCENARIO_DIRS = sorted(p for p in REAL_DIR.iterdir() if p.is_dir())


def _docs(path: Path) -> list[Any]:
    if ".jsonl" in path.name:
        return list(read_recording(path))
    return [json.loads(path.read_text(encoding="utf-8"))]


@pytest.mark.parametrize("scenario", SCENARIO_DIRS, ids=lambda p: p.name)
def test_cenario_tem_formato_esperado(scenario: Path) -> None:
    names = {p.name for p in scenario.iterdir()}
    assert {"lcu.jsonl", "snapshot.json", "live.jsonl.gz", "expected.json", "README.md"} <= names
    assert sum(p.stat().st_size for p in scenario.iterdir()) < 3_000_000
    rest, items = load_dir(scenario)
    ts = [it["t"] for it in items]
    assert ts == sorted(ts) and ts[0] >= 0
    phases = [it["data"] for it in items if it["uri"] == "/lol-gameflow/v1/gameflow-phase"]
    exp = json.loads((scenario / "expected.json").read_text(encoding="utf-8"))
    partida = exp.get("modo", "rift") != "lobby"  # 06: so convite, sem partida
    assert not partida or {"ChampSelect", "GameStart", "InProgress"} <= set(phases)
    me = rest["/lol-summoner/v1/current-summoner"]
    assert me["gameName"] == "Jogador1" and me["puuid"].startswith("00000000-0000-4000-a000-")
    assert f"/lol-item-sets/v1/item-sets/{me['summonerId']}/sets" in rest
    live = [
        json.loads(x)
        for x in gzip.decompress((scenario / "live.jsonl.gz").read_bytes()).splitlines()
    ]
    assert bool(live) == partida and all("allPlayers" in x["data"] for x in live)


RECORDINGS = Path(os.environ.get("LOCALAPPDATA", "")) / "draftsage" / "recordings"


@pytest.mark.parametrize("recording_id", RECORDING_IDS)
@pytest.mark.timeout(120)
def test_cenarios_nao_tem_valores_reais_da_gravacao(recording_id: str) -> None:
    """Le os valores reais da gravacao em tempo de execucao (nada real fica no repo).

    Todos os cenarios contra cada gravacao: o usuario e os amigos se repetem entre elas.
    """
    recording = RECORDINGS / recording_id
    if not (recording / "lcu.jsonl").exists():
        pytest.skip("gravacao bruta ausente")
    reals = real_values(recording)
    assert len(reals.exact) > 50 and reals.ids
    leaks = [
        f"{p.parent.name}/{p.name}:{leak}"
        for d in SCENARIO_DIRS
        for p in sorted(d.iterdir())
        if p.suffix != ".md"
        for doc in _docs(p)
        for leak in find_leaks(doc, reals)
    ]
    texts = [p.read_text(encoding="utf-8") for d in SCENARIO_DIRS for p in d.glob("*.md")]
    leaks += [
        s
        for s in reals.embedded | {x for x in reals.exact if len(x) >= 5}
        if any(s in t for t in texts)
    ]
    assert leaks == []
