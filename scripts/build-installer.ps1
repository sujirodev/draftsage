# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - empacota o daemon (PyInstaller onedir), monta o payload e compila o setup
# com o Inno Setup 7.1.1 (spec 04 4.6). Pre-requisitos: build do injetor
# (scripts/build-injector.ps1 -Config Release), build do painel (npm run build) e
# `uv sync --frozen` no daemon.
#
# Uso (PowerShell 7):
#   pwsh scripts/build-installer.ps1 [-SkipDaemon] [-Iscc <caminho do ISCC.exe>]
# Saida: build\installer\draftsage-<versao>-setup.exe (tempo de start do daemon no console).
param(
  [switch]$SkipDaemon,
  [string]$Iscc
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$version = (Get-Content -Raw (Join-Path $repo 'injector\VERSION')).Trim()
$dist = Join-Path $repo 'daemon\dist\draftsage'

# 1. Daemon. --no-sync: o venv pode estar em uso pelo daemon de dev.
if (-not $SkipDaemon) {
  Push-Location (Join-Path $repo 'daemon')
  try {
    uv run --frozen --no-sync pyinstaller --noconfirm draftsage.spec
    if ($LASTEXITCODE) { throw "PyInstaller falhou ($LASTEXITCODE)" }
  } finally { Pop-Location }
}
$sw = [Diagnostics.Stopwatch]::StartNew()
& (Join-Path $dist 'draftsage-cli.exe') self-test
if ($LASTEXITCODE) { throw 'self-test do executavel falhou' }
Write-Host ("self-test em {0:N1} s; onedir com {1:N1} MB" -f $sw.Elapsed.TotalSeconds,
  ((Get-ChildItem $dist -Recurse -File | Measure-Object Length -Sum).Sum / 1MB))

# 2. Payload.
$payload = Join-Path $repo 'build\payload'
$injector = Join-Path $repo 'injector\build\windows-x64-release'
$panel = Join-Path $repo 'painel\dist'
foreach ($f in "$injector\draftsage-boot.dll", "$injector\draftsage-core.dll", "$panel\index.js", "$panel\manifest.json") {
  if (-not (Test-Path $f)) { throw "Arquivo de build ausente: $f" }
}
if (Test-Path $payload) { Remove-Item -Recurse -Force $payload }
New-Item -ItemType Directory -Force "$payload\panel", "$payload\licenses" | Out-Null
Copy-Item $dist "$payload\daemon" -Recurse
Copy-Item "$injector\draftsage-boot.dll", "$injector\draftsage-core.dll" $payload
Copy-Item "$panel\index.js", "$panel\manifest.json" "$payload\panel"
Copy-Item (Join-Path $repo 'daemon\config.default.toml') $payload
foreach ($f in 'LICENSE', 'THIRD_PARTY_NOTICES.md', 'PRIVACY.md', 'CODE_SIGNING_POLICY.md') {
  Copy-Item (Join-Path $repo $f) "$payload\licenses"
}
Copy-Item (Join-Path $repo 'injector\THIRD_PARTY_NOTICES.md') "$payload\licenses\THIRD_PARTY_NOTICES-injetor.md"

# 3. Setup.
if (-not $Iscc) {
  $Iscc = @("$env:ProgramFiles\Inno Setup 7\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 7\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Iscc) { throw 'ISCC.exe (Inno Setup 7.1.1) nao encontrado; use -Iscc' }
$out = Join-Path $repo 'build\installer'
& $Iscc "/DPayloadDir=$payload" "/DOutputDirectory=$out" "/DMyAppVersion=$version" (Join-Path $repo 'installer\setup.iss')
if ($LASTEXITCODE) { throw "ISCC falhou ($LASTEXITCODE)" }
$setup = Join-Path $out "draftsage-$version-setup.exe"
Write-Host ("Setup: {0} ({1:N1} MB)" -f $setup, ((Get-Item $setup).Length / 1MB))
