# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - teste ao vivo: setup que falha depois de afastar as DLLs em uso nao pode
# deixar o IFEO apontando para um boot apagado (o client nao abriria).
# Compila uma copia do installer\setup.iss com uma falha simulada logo apos o
# MoveAsideBinaries, roda em silencio e confere que o boot e o core continuam no lugar.
# Pre-requisitos: draftsage instalado pelo setup, build\payload montado
# (scripts/build-installer.ps1) e shell elevado. Para o daemon; suba de novo depois
# (ou reinstale com o setup normal).
param([string]$Iscc = "$env:ProgramFiles\Inno Setup 7\ISCC.exe")

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$version = (Get-Content -Raw (Join-Path $repo 'injector\VERSION')).Trim()
$work = Join-Path $repo 'build\test-rollback'
New-Item -ItemType Directory -Force $work | Out-Null

$iss = Get-Content -Raw (Join-Path $repo 'installer\setup.iss')
$marker = "    ProtectBootDir;`r`n    MoveAsideBinaries;"
if (-not $iss.Contains($marker)) { $marker = $marker -replace "`r", '' }
if (-not $iss.Contains($marker)) { throw 'Trecho do CurStepChanged nao encontrado no setup.iss' }
$iss = $iss.Replace($marker, "$marker`r`n    RaiseException('teste: falha simulada depois do MoveAside');")
# Caminhos relativos do .iss continuam valendo a partir de installer\.
$testIss = Join-Path $repo 'installer\setup-test-rollback.iss'
Set-Content -LiteralPath $testIss -Value $iss -Encoding utf8
try {
  & $Iscc /Q "/DPayloadDir=$(Join-Path $repo 'build\payload')" "/DOutputDirectory=$work" "/DMyAppVersion=$version" $testIss
  if ($LASTEXITCODE) { throw "ISCC falhou ($LASTEXITCODE)" }
} finally {
  Remove-Item -LiteralPath $testIss -Force
}

$setup = Join-Path $work "draftsage-$version-setup.exe"
$log = Join-Path $work 'setup.log'
$p = Start-Process $setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/LOG=`"$log`"" -Wait -PassThru
Write-Host "setup com falha simulada saiu com $($p.ExitCode) (esperado diferente de 0)"

$ifeo = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe' -Name Debugger -ErrorAction SilentlyContinue).Debugger
$fail = 0
if ($ifeo -match '"([^"]+)"') {
  $ok = Test-Path -LiteralPath $Matches[1]
  Write-Host ("IFEO aponta para {0}: {1}" -f $Matches[1], ($(if ($ok) { 'existe' } else { 'AUSENTE' })))
  if (-not $ok) { $fail++ }
}
$core = Join-Path $env:ProgramFiles "draftsage\versions\$version\draftsage-core.dll"
$ok = Test-Path -LiteralPath $core
Write-Host ("{0}: {1}" -f $core, ($(if ($ok) { 'existe' } else { 'AUSENTE' })))
if (-not $ok) { $fail++ }
if ($fail) { Write-Host 'FALHOU'; exit 1 }
Write-Host 'OK'
