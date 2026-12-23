# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - instala o build do injetor nos caminhos do contrato e ativa o IFEO
# (layout de dev ate existir o instalador da etapa 4). Contratos: 00-visao-geral
# C-02 (layout), C-04 (IFEO) e C-05 (runtime).
#
# 1. Salva o Debugger de terceiro (ex.: Pengu) em injector\backup-ifeo-pengu.txt.
# 2. Copia boot para C:\ProgramData\draftsage\, core e painel para
#    C:\Program Files\draftsage\versions\<versao>\.
# 3. Grava runtime\active, apaga runtime\disabled e zera o circuit breaker.
# 4. Troca o IFEO para o nosso boot e reinicia a UX.
# 5. Rollback automatico: se em -TimeoutSec o client nao subir com o painel
#    conectado ao daemon (ws.welcome no daemon.log), volta o IFEO do backup e
#    reinicia a UX.
#
# Uso (PowerShell 7 elevado, build feito com scripts/build-injector.ps1):
#   pwsh scripts/injector-activate.ps1 [-Config Release|Debug] [-NoRestart] [-TimeoutSec 90]
param(
  [ValidateSet('Release', 'Debug')]
  [string]$Config = 'Release',
  [switch]$NoRestart,
  [int]$TimeoutSec = 90
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'injector-common.ps1')
Assert-Admin

$version = (Get-Content -Raw (Join-Path $RepoDir 'injector\VERSION')).Trim()
$preset = if ($Config -eq 'Debug') { 'windows-x64-debug' } else { 'windows-x64-release' }
$buildDir = Join-Path $RepoDir "injector\build\$preset"
$panelDist = Join-Path $RepoDir 'painel\dist'
foreach ($f in @("$buildDir\draftsage-boot.dll", "$buildDir\draftsage-core.dll", "$panelDist\index.js", "$panelDist\manifest.json")) {
  if (-not (Test-Path $f)) { throw "Arquivo de build ausente: $f" }
}

# 1. Backup do Debugger de terceiro.
$current = Get-IfeoDebugger
if ($current -and -not (Test-OurDebugger $current)) {
  [IO.File]::WriteAllText($BackupFile, $current, $Utf8NoBom)
  Write-Host "Backup do IFEO atual em $BackupFile : [$current]"
}

# 2. Instalacao (C-02).
$versionDir = Join-Path $AppDir "versions\$version"
New-Item -ItemType Directory -Force -Path "$versionDir\panel" | Out-Null
Protect-BootDir
# Copia so o que mudou: o boot fica carregado pelo rundll32 enquanto o client esta aberto.
function Copy-IfChanged([string]$From, [string]$To) {
  if ((Test-Path $To) -and (Get-FileHash $From).Hash -eq (Get-FileHash $To).Hash) { return }
  Remove-Item "$To.old-*" -ErrorAction SilentlyContinue
  try { Copy-Item $From $To -Force }
  catch {
    # DLL carregada: o Windows deixa renomear o arquivo em uso; a copia nova entra no lugar.
    Move-Item $To "$To.old-$(Get-Date -Format yyyyMMddHHmmss)" -Force
    Copy-Item $From $To -Force
  }
}
Copy-IfChanged "$buildDir\draftsage-boot.dll" $BootDll
Copy-IfChanged "$buildDir\draftsage-boot.dll" (Join-Path $AppDir 'draftsage-boot.dll')
Copy-IfChanged "$buildDir\draftsage-core.dll" (Join-Path $versionDir 'draftsage-core.dll')
Copy-IfChanged "$panelDist\index.js" "$versionDir\panel\index.js"
Copy-IfChanged "$panelDist\manifest.json" "$versionDir\panel\manifest.json"
Write-Host "Instalado: $BootDll e $versionDir"

# 3. Runtime (C-05).
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null
[IO.File]::WriteAllText((Join-Path $RuntimeDir 'active'), $versionDir, $Utf8NoBom)
Remove-Item (Join-Path $RuntimeDir 'disabled'), (Join-Path $RuntimeDir 'boot-state.json') -ErrorAction SilentlyContinue

# 4. IFEO (C-04).
Set-IfeoDebugger $OurDebugger
Write-Host "IFEO ativo: [$OurDebugger]"

if ($NoRestart) { return }

# 5. Reinicia a UX e espera o painel conectar; senao (ou em qualquer erro), rollback.
$ok = $false
try {
  $t0 = [DateTime]::UtcNow
  if (-not (Restart-LeagueUx)) { return }

  $daemonLog = Join-Path $DataDir 'logs\daemon.log'
  $statusFile = Join-Path $RuntimeDir 'injector-status.json'
  $deadline = (Get-Date).AddSeconds($TimeoutSec)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 3
    $welcome = Get-Content $daemonLog -Tail 200 -ErrorAction SilentlyContinue |
      ForEach-Object { try { $_ | ConvertFrom-Json } catch { $null } } |
      Where-Object { $_ -and $_.event -eq 'ws.welcome' -and $_.client -eq 'panel' -and ([DateTime]$_.timestamp).ToUniversalTime() -gt $t0 } |
      Select-Object -Last 1
    if ($welcome -and (Get-Process -Name LeagueClientUx -ErrorAction SilentlyContinue)) {
      Write-Host "Painel conectado ao daemon (origem $($welcome.origin))."
      $ok = $true
      break
    }
  }
  if (Test-Path $statusFile) { Write-Host "injector-status.json: $(Get-Content -Raw $statusFile)" }
  if (-not $ok) { Write-Warning "O painel nao conectou em $TimeoutSec s." }
} catch {
  Write-Warning "Erro durante a verificacao: $_"
}

if (-not $ok) {
  Write-Warning 'Rollback para o Debugger anterior.'
  & (Join-Path $PSScriptRoot 'injector-deactivate.ps1') -Restart
  exit 1
}
