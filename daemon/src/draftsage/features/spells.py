# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Import de feiticos (RF-13): PATCH my-selection com Flash na tecla configurada."""

from __future__ import annotations

from typing import Any

from draftsage.features.actions import Proposal
from draftsage.lcu.gateway import LcuGateway

FLASH = 4


def order_spells(spells: list[int], flash_on: str) -> tuple[int, int]:
    a, b = spells[0], spells[1]
    if FLASH in (a, b):
        other = b if a == FLASH else a
        return (FLASH, other) if flash_on == "D" else (other, FLASH)
    return a, b


async def apply_spells(p: Proposal, gw: LcuGateway) -> dict[str, Any]:
    s1, s2 = order_spells(p.params["spells"], p.params.get("flash_on", "D"))
    await gw.write(
        "PATCH",
        "/lol-champ-select/v1/session/my-selection",
        {"spell1Id": s1, "spell2Id": s2},
        kind="spells",
    )
    return {"spell1_id": s1, "spell2_id": s2}
