# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Regenera daemon/contracts/openapi.json e events.schema.json (spec 01 T-13).
$ErrorActionPreference = "Stop"
Push-Location (Join-Path $PSScriptRoot "..\daemon")
try { uv run python -m draftsage.api.contracts } finally { Pop-Location }
