# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""Os contratos versionados batem com o codigo (diff falha: rode scripts/export-contracts.ps1)."""

from __future__ import annotations

from draftsage.api.contracts import DEFAULT_DIR, events_schema, openapi, render


def test_openapi_versionado_atualizado() -> None:
    committed = (DEFAULT_DIR / "openapi.json").read_text(encoding="utf-8")
    assert committed == render(openapi())


def test_events_schema_versionado_atualizado() -> None:
    committed = (DEFAULT_DIR / "events.schema.json").read_text(encoding="utf-8")
    assert committed == render(events_schema())
