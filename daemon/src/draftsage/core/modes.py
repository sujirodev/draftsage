# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Modo de jogo (AJ-25): rift, aram, arena ou outro, e a matriz de funcoes por modo.

O modo vem da fila e da sessao do gameflow (`gameData.queue.id`, `gameMode`, `mapId`) ou da
champ select (`queueId`). Valores vistos nas gravacoes de 2026-12-22: Arena 1750 / CHERRY /
mapa 30; ARAM: Desordem 2400 / KIWI / mapa 12; Rift 420, 440 e 400 / CLASSIC / mapa 11; no
lobby a sessao traz `id` -1 e `gameMode` vazio (sem modo ainda).

Sem `gameMode` conhecido e com fila fora da tabela (sala custom, Practice Tool) o modo fica
`None` e vale o comportamento de Summoner's Rift (`effective`). `gameMode` de outro modo
(URF, Um por Todos...) vira `outro`: so o que e seguro (auto-accept).
"""

from __future__ import annotations

from typing import Any, Literal

Mode = Literal["rift", "aram", "arena", "outro"]
MODES: tuple[Mode, ...] = ("rift", "aram", "arena", "outro")

GAME_MODES: dict[str, Mode] = {
    "CLASSIC": "rift",
    "PRACTICETOOL": "rift",
    "ARAM": "aram",
    "KIWI": "aram",  # ARAM: Desordem
    "CHERRY": "arena",
}
QUEUES: dict[int, Mode] = {
    400: "rift",
    420: "rift",
    430: "rift",
    440: "rift",
    490: "rift",
    450: "aram",
    2400: "aram",
    1750: "arena",
}
MAPS: dict[int, Mode] = {11: "rift", 12: "aram", 30: "arena"}

# Funcoes que fazem sentido em cada modo (spec 00 secao 4b). Fora da matriz a funcao fica
# inativa naquele modo, qualquer que seja o toggle.
ALL_FEATURES = frozenset(
    {
        "runes",
        "spells",
        "item_sets",
        "auto_import",
        "pick_ban_suggest",
        "hover_on_click",
        "matchup",
        "advisor",
        "auto_accept",
        "auto_ban",
        "auto_lock",
    }
)
SUPPORTED: dict[Mode, frozenset[str]] = {
    "rift": ALL_FEATURES,
    # Sem rota, sem matchup de rota, sem ban e sem lock normais (campeao atribuido).
    "aram": frozenset(
        {
            "runes",
            "spells",
            "item_sets",
            "auto_import",
            "pick_ban_suggest",
            "hover_on_click",
            "advisor",
            "auto_accept",
        }
    ),
    # Sem runas nem feiticos do Rift (augments e feiticos proprios); item set da Arena.
    "arena": frozenset(
        {
            "item_sets",
            "auto_import",
            "pick_ban_suggest",
            "hover_on_click",
            "advisor",
            "auto_accept",
            "auto_ban",
            "auto_lock",
        }
    ),
    "outro": frozenset({"auto_accept"}),
}


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def mode_of(queue_id: Any = None, game_mode: Any = None, map_id: Any = None) -> Mode | None:
    """`gameMode` conhecido vence; depois a fila; o mapa so sem `gameMode`."""
    if isinstance(game_mode, str) and game_mode:
        return GAME_MODES.get(game_mode.upper(), "outro")
    qid = _int(queue_id)
    if qid is not None and qid in QUEUES:
        return QUEUES[qid]
    mid = _int(map_id)
    if mid is not None and mid in MAPS:
        return MAPS[mid]
    return None  # fila desconhecida sem gameMode (custom, Practice Tool): comportamento do Rift


def effective(mode: Any) -> Mode:
    """Modo usado pelas funcoes: sem modo conhecido, Summoner's Rift (comportamento antigo)."""
    return mode if mode in MODES else "rift"


def supported(feature: str, mode: Any) -> bool:
    """Funcoes fora da matriz (ex.: convites, que valem no lobby) nao dependem do modo."""
    return feature not in ALL_FEATURES or feature in SUPPORTED[effective(mode)]


def gameflow_info(session: Any) -> dict[str, Any]:
    """`/lol-gameflow/v1/session` -> {mode, queue_id, game_mode, map_id} (sem dados de conta)."""
    if not isinstance(session, dict):
        return {"mode": None, "queue_id": None, "game_mode": None, "map_id": None}
    queue = (session.get("gameData") or {}).get("queue") or {}
    qid = _int(queue.get("id"))
    game_mode = queue.get("gameMode") or None
    map_id = _int(queue.get("mapId")) or _int((session.get("map") or {}).get("id")) or None
    qid = qid if qid is not None and qid > 0 else None
    return {
        "mode": mode_of(qid, game_mode, map_id),
        "queue_id": qid,
        "game_mode": game_mode if isinstance(game_mode, str) else None,
        "map_id": map_id,
    }
