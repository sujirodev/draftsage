# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Import de runas (RF-12, ajustado ao V-05).

Usa so pagina propria (`[draftsage]`, ou `[lol-agent]` do nome antigo, renomeada no PUT):
regrava com PUT se existir, cria com POST se houver espaco; sem espaco e sem pagina propria,
recusa com `no_rune_page_slot`. Nunca apaga nem sobrescreve pagina do usuario.
Depois marca a pagina como atual.
"""

from __future__ import annotations

from typing import Any

from draftsage.features.actions import ActionRejectedError, Proposal
from draftsage.lcu.gateway import LcuGateway
from draftsage.lcu.policy import RUNE_PAGE_PREFIX, is_owned_name

PAGES = "/lol-perks/v1/pages"


def page_name(title: str) -> str:
    # O client corta nomes longos; 25 caracteres cabem na lista de paginas.
    return f"{RUNE_PAGE_PREFIX} {title}"[:25]


async def apply_runes(p: Proposal, gw: LcuGateway) -> dict[str, Any]:
    runes = p.params["runes"]
    pages = await gw.get(PAGES)
    if not pages.ok or not isinstance(pages.body, list):
        raise ActionRejectedError("internal", "Nao foi possivel ler as paginas de runas.")
    own = next(
        (
            pg
            for pg in pages.body
            if isinstance(pg, dict) and is_owned_name(pg.get("name")) and pg.get("isEditable", True)
        ),
        None,
    )
    body: dict[str, Any] = {
        "name": page_name(p.params.get("title", "")),
        "primaryStyleId": runes["primary_style_id"],
        "subStyleId": runes["sub_style_id"],
        "selectedPerkIds": runes["perk_ids"],
        "current": True,
    }
    if own is not None:
        page_id = int(own["id"])
        await gw.write("PUT", f"{PAGES}/{page_id}", {"id": page_id, **body}, kind="runes")
        mode = "updated"
    else:
        inv = await gw.get("/lol-perks/v1/inventory")
        can_add = inv.ok and isinstance(inv.body, dict) and inv.body.get("canAddCustomPage")
        if not can_add:
            raise ActionRejectedError(
                "no_rune_page_slot",
                "Sem espaco para pagina de runas e sem pagina [draftsage]; nenhuma foi apagada.",
            )
        created = await gw.write("POST", PAGES, body, kind="runes")
        if not isinstance(created.body, dict) or not isinstance(created.body.get("id"), int):
            raise ActionRejectedError("internal", "A LCU nao devolveu o id da pagina criada.")
        page_id = created.body["id"]
        mode = "created"
    await gw.write("PUT", "/lol-perks/v1/currentpage", page_id, kind="runes")
    return {"page_id": page_id, "mode": mode}
