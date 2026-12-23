# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Exporta `contracts/openapi.json` e `contracts/events.schema.json` (spec 01 4.1, T-13).

Uso: `uv run python -m draftsage.api.contracts [pasta]` (padrao: daemon/contracts).
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from draftsage.api.app import create_app
from draftsage.api.deps import build_core
from draftsage.api.ws import Envelope, Hello, Welcome
from draftsage.config.settings import Paths, Settings
from draftsage.core.supervisor import Context

DEFAULT_DIR = Path(__file__).resolve().parents[3] / "contracts"


def openapi() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        core = build_core(Context(settings=Settings(), paths=Paths(Path(tmp))), token="x")  # noqa: S106 - so para gerar o schema
        return create_app(core).openapi()


def events_schema() -> dict[str, Any]:
    schema = TypeAdapter(Hello | Welcome | Envelope).json_schema()
    schema["title"] = "draftsage WS /v1/events"
    return schema


def render(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def export(out_dir: Path = DEFAULT_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {"openapi.json": openapi(), "events.schema.json": events_schema()}
    written = []
    for name, data in files.items():
        path = out_dir / name
        path.write_text(render(data), encoding="utf-8", newline="\n")
        written.append(path)
    return written


if __name__ == "__main__":
    for p in export(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR):
        print(p)
