# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Payload cru da LCU -> fatias do estado (spec 01 4.4). Nunca le nomes nem ids de conta."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from draftsage.core.modes import effective, mode_of

QUEUE_KINDS = {
    420: "ranked_solo_duo",
    440: "ranked_flex",
    400: "normal_draft",
    490: "quickplay",
    430: "normal_blind",
    450: "aram",
}


def queue_kind(session: dict[str, Any]) -> str | None:
    """Tipo de fila a partir da sessao de champ select (`queueId`, `isCustomGame`)."""
    if session.get("isCustomGame"):
        return "custom"
    qid = session.get("queueId")
    if not isinstance(qid, int) or isinstance(qid, bool) or qid < 0:
        return None
    return QUEUE_KINDS.get(qid, "other")


def patch_from_version(version: Any) -> str | None:
    """`16.24.8469498+branch...` -> `16.24`."""
    if not isinstance(version, str):
        return None
    parts = version.split(".")
    if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None
    return f"{parts[0]}.{parts[1]}"


def region_from_locale(body: Any) -> str | None:
    """`/riotclient/region-locale` -> `BR`, `KR`... (V-05)."""
    if isinstance(body, dict) and isinstance(body.get("region"), str):
        return str(body["region"]).upper()
    return None


def _actions(session: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for group in session.get("actions") or [] for a in group if isinstance(a, dict)]


def _position(value: Any) -> str | None:
    return value.lower() if isinstance(value, str) and value else None


def _cid(value: Any) -> int:
    """Id de campeao; <= 0 (o -3 da Arena, AJ-25) e "sem campeao definido" (0)."""
    try:
        cid = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return cid if cid > 0 else 0


def champ_select_mode(session: dict[str, Any], gameflow: dict[str, Any] | None) -> str | None:
    """Modo pela fila da champ select; `gameMode`/mapa do gameflow se for a mesma fila."""
    gf = gameflow or {}
    qid = session.get("queueId")
    same = gf.get("queue_id") is None or gf.get("queue_id") == qid
    if same and gf.get("mode") is not None:
        return str(gf["mode"])
    return mode_of(qid, None, gf.get("map_id") if same else None)


def project_champ_select(
    session: Any,
    *,
    received_at: datetime,
    pickable_ids_count: int | None = None,
    gameflow: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(session, dict) or "localPlayerCellId" not in session:
        return None
    me = session["localPlayerCellId"]
    mode = champ_select_mode(session, gameflow)
    my_team = [p for p in session.get("myTeam") or [] if isinstance(p, dict)]
    partners: list[dict[str, Any]] = []
    if effective(mode) == "arena":
        # Arena (AJ-25): as 18 cells vem em myTeam; o trio sao as VISIBLE (as outras 15 vem
        # HIDDEN, sem campeao nem intent). Sem campo de subtime na sessao.
        my_team = [
            p for p in my_team if p.get("cellId") == me or p.get("nameVisibilityType") == "VISIBLE"
        ]
        partners = [
            {
                "cell_id": p.get("cellId"),
                "champion_id": _cid(p.get("championId")),
                "pick_intent_id": _cid(p.get("championPickIntent")),
            }
            for p in my_team
            if p.get("cellId") != me
        ]
    their_team = [p for p in session.get("theirTeam") or [] if isinstance(p, dict)]
    me_row = next((p for p in my_team if p.get("cellId") == me), {})
    actions = _actions(session)
    mine = [a for a in actions if a.get("actorCellId") == me]
    current = next((a for a in mine if a.get("isInProgress")), None)
    if current is None:
        current = next((a for a in mine if not a.get("completed")), None)
    my_pick = next((a for a in mine if a.get("type") == "pick"), None)

    bans: list[int] = []
    raw_bans = session.get("bans") or {}
    for key in ("myTeamBans", "theirTeamBans"):
        bans.extend(_cid(c) for c in raw_bans.get(key) or [] if _cid(c))
    if not bans:
        bans = [
            _cid(a["championId"])
            for a in actions
            if a.get("type") == "ban" and a.get("completed") and _cid(a.get("championId"))
        ]

    timer = session.get("timer") or {}
    return {
        "id": str(session.get("id") or session.get("gameId") or ""),
        "queue_kind": queue_kind(session),
        "queue_id": session.get("queueId") if isinstance(session.get("queueId"), int) else None,
        "mode": mode,
        "local_cell_id": me,
        "my_position": _position(me_row.get("assignedPosition")),
        "my_action": (
            {
                "id": current.get("id"),
                "type": current.get("type"),
                "is_in_progress": bool(current.get("isInProgress")),
                "champion_id": _cid(current.get("championId")),
            }
            if current
            else None
        ),
        "timer": {
            "phase": timer.get("phase"),
            "adjusted_time_left_ms": int(timer.get("adjustedTimeLeftInPhase") or 0),
            "received_at": received_at.isoformat().replace("+00:00", "Z"),
        },
        "my_champion_id": _cid(me_row.get("championId")),
        "ally_champion_ids": [_cid(p.get("championId")) for p in my_team if p.get("cellId") != me],
        # Intent declarado pelos aliados (championPickIntent): nao sugerir banir nem escolher.
        "ally_pick_intent_ids": [
            _cid(p.get("championPickIntent"))
            for p in my_team
            if p.get("cellId") != me and _cid(p.get("championPickIntent"))
        ],
        "enemy_champion_ids": [_cid(p.get("championId")) for p in their_team],
        # spec 05 4.1: hover e feiticos do inimigo dependem de V-M1; 0 = desconhecido.
        "enemies": [
            {
                "cell_id": p.get("cellId"),
                "champion_id": _cid(p.get("championId")),
                "pick_intent_id": _cid(p.get("championPickIntent")),
                "spell_ids": [int(p.get("spell1Id") or 0), int(p.get("spell2Id") or 0)],
            }
            for p in their_team
        ],
        "banned_champion_ids": bans,
        # Arena: os parceiros do trio (cell, campeao travado, intent); vazio nos outros modos.
        "partners": partners,
        "pickable_ids_count": pickable_ids_count,
        "locked": bool(my_pick and my_pick.get("completed")),
    }
