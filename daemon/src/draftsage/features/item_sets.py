# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Import de item sets (RF-14): GET do documento, troca o set proprio pelo uid e PUT inteiro.

O PUT sobrescreve todos os sets (V-05); o gateway confere que nenhum set do usuario sumiu.
"""

from __future__ import annotations

from typing import Any

from draftsage.features.actions import ActionRejectedError, Proposal
from draftsage.lcu.gateway import LcuGateway
from draftsage.lcu.policy import ITEM_SET_PREFIX

SUMMONERS_RIFT = 11
HOWLING_ABYSS = 12  # ARAM e ARAM: Desordem (AJ-25)
ARENA_MAP = 30  # Arena (CHERRY), visto na sessao do gameflow em 2026-12-22


def item_set_uid(champion_id: int, position: str | None) -> str:
    return f"draftsage-{champion_id}-{position or 'any'}"


def build_item_set(
    champion_id: int,
    position: str | None,
    title: str,
    items: dict[str, list[int]],
    map_id: int = SUMMONERS_RIFT,
) -> dict[str, Any]:
    labels = (("start", "Inicio"), ("core", "Principais"), ("situational", "Situacionais"))
    blocks = [
        {"type": label, "items": [{"id": str(i), "count": 1} for i in items.get(key, [])]}
        for key, label in labels
        if items.get(key)
    ]
    return {
        "title": f"{ITEM_SET_PREFIX} {title}",
        "type": "custom",
        "map": "any",
        "mode": "any",
        "associatedChampions": [champion_id],
        "associatedMaps": [map_id],
        "uid": item_set_uid(champion_id, position),
        "sortrank": 0,
        "startedFrom": "blank",
        "preferredItemSlots": [],
        "blocks": blocks,
    }


def matchup_item_set_uid(champion_id: int, position: str, vs_champion_id: int) -> str:
    return f"draftsage-{champion_id}-{position}-vs-{vs_champion_id}"


def _wr(win_rate: float | None) -> str:
    return "" if win_rate is None else f" {win_rate * 100:.1f}%".replace(".", ",")


def build_matchup_item_set(
    champion_id: int, position: str, vs_champion_id: int, title: str, arsenal: dict[str, Any]
) -> dict[str, Any]:
    """Item set do confronto (spec 05 4.4): blocos Inicio, Botas, Ordem (core em ordem de
    compra) e Situacionais, com o WR no rotulo do bloco (o client mostra so o `type`)."""
    blocks: list[dict[str, Any]] = []

    def block(label: str, ids: list[int]) -> None:
        if ids:
            blocks.append({"type": label, "items": [{"id": str(i), "count": 1} for i in ids]})

    start, boots = arsenal.get("start"), arsenal.get("boots")
    core = arsenal.get("core_order") or []
    if start:
        block(f"Inicio{_wr(start.get('win_rate'))}", start["item_ids"])
    if boots:
        block(f"Botas{_wr(boots.get('win_rate'))}", [boots["item_id"]])
    order = " ".join(f"{c['slot']}){_wr(c.get('win_rate'))}" for c in core)
    block(f"Ordem: {order}" if core else "Ordem", [c["item_id"] for c in core])
    block("Situacionais", [x["item_id"] for x in arsenal.get("situational") or []])
    return {
        "title": f"{ITEM_SET_PREFIX} {title}",
        "type": "custom",
        "map": "any",
        "mode": "any",
        "associatedChampions": [champion_id],
        "associatedMaps": [SUMMONERS_RIFT],
        "uid": matchup_item_set_uid(champion_id, position, vs_champion_id),
        "sortrank": 0,
        "startedFrom": "blank",
        "preferredItemSlots": [],
        "blocks": blocks,
    }


def _legacy_uid(uid: str) -> str:
    # Nota historica: uid do nome antigo do projeto (lol-agent), trocado pelo novo ao reutilizar.
    return "lol-agent-" + uid.removeprefix("draftsage-")


def merge_item_sets(doc: dict[str, Any], new_set: dict[str, Any]) -> dict[str, Any]:
    """Mantem todos os sets, trocando so o que tem o mesmo uid do novo (ou o uid antigo)."""
    uids = {new_set["uid"], _legacy_uid(new_set["uid"])}
    sets = [s for s in doc.get("itemSets") or [] if s.get("uid") not in uids]
    return {**doc, "itemSets": [*sets, new_set]}


async def apply_item_sets(p: Proposal, gw: LcuGateway) -> dict[str, Any]:
    sid = gw.summoner_id
    if sid is None:
        raise ActionRejectedError("lcu_disconnected", "Invocador atual desconhecido.")
    path = f"/lol-item-sets/v1/item-sets/{sid}/sets"
    current = await gw.get(path)
    if not current.ok or not isinstance(current.body, dict):
        raise ActionRejectedError("internal", "Nao foi possivel ler os item sets.")
    new_set = p.params.get("item_set") or build_item_set(
        p.params["champion_id"],
        p.params.get("position"),
        p.params["title"],
        p.params["items"],
        p.params.get("map_id", SUMMONERS_RIFT),
    )
    merged = merge_item_sets(current.body, new_set)
    await gw.write("PUT", path, merged, kind="item_sets")
    return {"uid": new_set["uid"], "sets": len(merged["itemSets"])}
