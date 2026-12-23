# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - funcoes do replay visual (AJ-05), carregadas por replay-visual.ps1 e
# replay-voltar.ps1 (dot-source). Daemon de dev = `uv run draftsage run` na pasta daemon.

. (Join-Path $PSScriptRoot 'injector-common.ps1')

$DaemonDir = Join-Path $RepoDir 'daemon'
$BridgeFile = Join-Path $DataDir 'bridge.json'
$ConsoleLog = Join-Path $DataDir 'logs\daemon-dev-console.log'

# Pede para o daemon desta sessao sair (evento nomeado) e espera.
function Stop-DevDaemon {
  Write-Host 'Parando o daemon atual (draftsage stop)'
  Push-Location $DaemonDir
  try { uv run --no-sync draftsage stop --timeout 20 } finally { Pop-Location }
  if ($LASTEXITCODE -ne 0) { throw 'O daemon atual nao saiu a tempo.' }
}

# Sobe o daemon de dev em segundo plano com os argumentos extras do `run`.
function Start-DevDaemon([string[]]$RunArgs) {
  New-Item -ItemType Directory -Force (Split-Path -Parent $ConsoleLog) | Out-Null
  $argv = @('run', '--no-sync', 'draftsage', 'run', '--no-tray') + $RunArgs
  Write-Host "uv $($argv -join ' ')"
  Start-Process -FilePath 'uv' -ArgumentList $argv -WorkingDirectory $DaemonDir -WindowStyle Hidden `
    -RedirectStandardOutput $ConsoleLog -RedirectStandardError "$ConsoleLog.err" | Out-Null
}

# Espera o /v1/health responder no modo pedido ('normal' ou 'replay').
function Wait-DaemonMode([string]$Mode, [int]$TimeoutSec = 60) {
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 500
    if (-not (Test-Path $BridgeFile)) { continue }
    try {
      $bridge = Get-Content -Raw $BridgeFile | ConvertFrom-Json
      $health = Invoke-RestMethod -Uri "http://127.0.0.1:$($bridge.port)/v1/health" -TimeoutSec 3
    } catch { continue }
    if ($health.mode -eq $Mode) {
      Write-Host "daemon no ar: porta $($bridge.port), modo $($health.mode)"
      return $health
    }
  }
  throw "daemon nao respondeu em modo $Mode (veja $ConsoleLog)"
}
