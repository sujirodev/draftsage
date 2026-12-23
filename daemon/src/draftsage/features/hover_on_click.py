# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Hover (RF-17) e escrita de action de champ select usada tambem por auto_ban/auto_lock.

Hover manda exatamente `{"championId": N}`; so ban/lock automaticos mandam `completed: true`
(nunca `POST .../complete`).
"""

from __future__ import annotations

from typing import Any

from draftsage.features.actions import Proposal
from draftsage.lcu.gateway import LcuGateway


async def apply_champion_action(p: Proposal, gw: LcuGateway) -> dict[str, Any]:
    action_id = int(p.params["action_id"])
    body: dict[str, Any] = {"championId": int(p.params["champion_id"])}
    if p.kind in ("ban", "lock"):
        body["completed"] = True
    await gw.write("PATCH", f"/lol-champ-select/v1/session/actions/{action_id}", body, kind=p.kind)
    return {"action_id": action_id, "champion_id": body["championId"]}
