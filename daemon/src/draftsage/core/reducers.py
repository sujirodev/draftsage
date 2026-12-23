# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Reducers puros `(snapshot) -> {fatia: valor}` para StateStore.apply (spec 01 4.4)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from draftsage.core.state import ConnectionSlice, GameflowSlice, Reducer, StateSnapshot


def connection(
    state: Literal["waiting_client", "connecting", "connected"],
    since: datetime,
    region: str | None = None,
    patch: str | None = None,
) -> Reducer:
    def reduce(snap: StateSnapshot) -> dict[str, Any]:
        cur = snap.connection
        keep = state == "connected"
        value = ConnectionSlice(
            state=state,
            since=cur.since if cur.state == state else since,
            region=region if region is not None else (cur.region if keep else None),
            patch=patch if patch is not None else (cur.patch if keep else None),
        )
        out: dict[str, Any] = {"connection": value}
        if state != "connected":
            # Sem client: fase e champ select deixam de valer.
            out["gameflow"] = GameflowSlice()
            out["champ_select"] = None
        return out

    return reduce


def gameflow_phase(phase: str) -> Reducer:
    def reduce(snap: StateSnapshot) -> dict[str, Any]:
        out: dict[str, Any] = {"gameflow": GameflowSlice(phase=phase)}
        if phase != "ChampSelect":
            out["champ_select"] = None
        return out

    return reduce


def gameflow_session(info: dict[str, Any]) -> Reducer:
    """Modo, fila, gameMode e mapa da sessao do gameflow (AJ-25); a fase nao muda."""

    def reduce(snap: StateSnapshot) -> dict[str, Any]:
        return {"mode": dict(info)}

    return reduce


def champ_select(value: dict[str, Any] | None) -> Reducer:
    def reduce(snap: StateSnapshot) -> dict[str, Any]:
        return {"champ_select": value}

    return reduce
