# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - desativa o injetor e volta o IFEO exatamente para o valor salvo
# (Debugger do Pengu em injector\backup-ifeo-pengu.txt). Sem backup, remove o
# nosso valor (e a chave, se vazia). Nunca mexe num Debugger que nao e o nosso.
# Nao apaga os arquivos instalados nem os do Pengu.
# Uso (PowerShell 7 elevado):
#   pwsh scripts/injector-deactivate.ps1 [-Restart]
param(
  [switch]$Restart
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'injector-common.ps1')
Assert-Admin

$current = Get-IfeoDebugger
if (-not (Test-OurDebugger $current)) {
  Write-Host "Debugger atual nao e o do draftsage; nada alterado: [$current]"
} elseif (Test-Path $BackupFile) {
  $value = [IO.File]::ReadAllText($BackupFile)
  Set-IfeoDebugger $value
  Write-Host "IFEO restaurado do backup: [$value]"
} else {
  Remove-IfeoDebugger
  Write-Host 'IFEO: valor do draftsage removido (sem backup de terceiro).'
}

if ($Restart) { Restart-LeagueUx | Out-Null }
