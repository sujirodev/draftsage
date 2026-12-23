# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - replay visual no client real (AJ-05). Para o daemon de dev atual, sobe
# `draftsage run --replay` (FakeLcu tocando o cenario; nada chega a LCU real) e recarrega a UX
# do client para o painel conectar ao daemon em replay. Volta ao normal: replay-voltar.ps1.
# Uso (PowerShell 7):
#   pwsh scripts/replay-visual.ps1 [-Cenario 01] [-Velocidade 1] [-PausaMaxMs 2500]
#        [-PausarEm 05:30] [-PortaFake 0] [-SemRecarregar]
# -Cenario: prefixo de pasta em daemon/tests/scenarios/real (01, 02, 03) ou caminho.
param(
  [string]$Cenario = '01',
  [double]$Velocidade = 1,
  [int]$PausaMaxMs = 2500,
  [string]$PausarEm = '',
  [int]$PortaFake = 0,
  [switch]$SemRecarregar
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'replay-common.ps1')

$path = $Cenario
if (-not (Test-Path $path)) {
  $real = Join-Path $DaemonDir 'tests\scenarios\real'
  $found = @(Get-ChildItem -Directory $real | Where-Object { $_.Name -like "$Cenario*" })
  if ($found.Count -ne 1) { throw "cenario '$Cenario' nao encontrado (ou ambiguo) em $real" }
  $path = $found[0].FullName
}
$path = (Resolve-Path $path).Path

$runArgs = @('--replay', $path, '--velocidade', "$Velocidade", '--pausa-max-ms', "$PausaMaxMs",
  '--porta-fake', "$PortaFake")
if ($PausarEm) { $runArgs += @('--pausar-em', $PausarEm) }

Stop-DevDaemon
Start-DevDaemon $runArgs
$health = Wait-DaemonMode 'replay'
Write-Host "REPLAY $($health.replay.scenario); escritas em $($health.replay.writes_file)"
if (-not $SemRecarregar) { Restart-LeagueUx | Out-Null }
