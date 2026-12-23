# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Cenarios JSONL (spec 01 4.10): uma linha por item, tempos relativos em ms.

{"t": 0, "kind": "rest", "method": "GET", "uri": "/lol-...", "status": 200, "body": "None"}
{"t": 412, "kind": "wamp", "topic": "...", "eventType": "Update", "uri": "/lol-...", "data": {}}
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from tests.fake_lcu.app import FakeLcu

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"

# Substrings de chave (minusculas) que somem antes de gravar uma fixture.
_SENSITIVE = (
    "puuid",
    "summonerid",
    "accountid",
    "name",
    "tagline",
    "password",
    "jwt",
    "token",
    "alias",
    "chat",
)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if any(s in k.lower() for s in _SENSITIVE):
                out[k] = 0 if isinstance(v, int) and not isinstance(v, bool) else "REDACTED"
            else:
                out[k] = redact(v)
        return out
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def load(path: Path | str) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.is_absolute():
        p = SCENARIOS / p
    lines = p.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def dump(path: Path, items: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(json.dumps(redact(it), ensure_ascii=False, separators=(",", ":")) + "\n")


async def play(fake: FakeLcu, items: Iterable[dict[str, Any]], speed: float = 0.0) -> None:
    """Aplica o cenario no FakeLcu. speed=0 toca sem esperar; 1.0 = tempo real."""
    prev = 0
    for it in items:
        if speed:
            await asyncio.sleep(max(0, it["t"] - prev) / 1000 * speed)
        prev = it["t"]
        if it["kind"] == "rest":
            fake.set(it["uri"], it.get("body"), it.get("status", 200))
        elif it["kind"] == "wamp":
            await fake.emit(it["uri"], it.get("eventType", "Update"), it.get("data"))
        await asyncio.sleep(0)
