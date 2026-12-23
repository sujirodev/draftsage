# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - sai do replay visual (AJ-05): para o daemon em replay, sobe o daemon de dev
# normal (LCU real) e recarrega a UX do client.
# Uso (PowerShell 7):
#   pwsh scripts/replay-voltar.ps1 [-SemRecarregar]
param(
  [switch]$SemRecarregar
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'replay-common.ps1')

Stop-DevDaemon
Start-DevDaemon @()
Wait-DaemonMode 'normal' | Out-Null
if (-not $SemRecarregar) { Restart-LeagueUx | Out-Null }
