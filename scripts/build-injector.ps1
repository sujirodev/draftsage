# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - build do injetor (etapa 3).
# Importa o ambiente do MSVC (vcvars64), configura com CMake + Ninja e compila.
# Uso:
#   pwsh scripts/build-injector.ps1 [-Config Release|Debug] [-NoTest]
param(
  [ValidateSet('Release', 'Debug')]
  [string]$Config = 'Release',
  [switch]$NoTest
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$injector = Join-Path $repo 'injector'

$preset = if ($Config -eq 'Debug') { 'windows-x64-debug' } else { 'windows-x64-release' }

# Localiza o vcvars64.bat (BuildTools ou instalacoes completas).
$vcvarsCandidates = @(
  'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat',
  'C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat',
  'C:\Program Files\Microsoft Visual Studio\2026\BuildTools\VC\Auxiliary\Build\vcvars64.bat'
)
$vcvars = $vcvarsCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
# Runners do GitHub (VS Enterprise) e outras edicoes: pergunta ao vswhere.
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not $vcvars -and (Test-Path $vswhere)) {
  $vcvars = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
    -find 'VC\Auxiliary\Build\vcvars64.bat' | Select-Object -First 1
}
if (-not $vcvars) {
  throw "vcvars64.bat nao encontrado. Edite o script com o caminho do seu MSVC."
}

Write-Host "Importando ambiente MSVC de: $vcvars"
# Roda vcvars64 e captura as variaveis de ambiente resultantes.
$envDump = cmd /c "`"$vcvars`" >nul 2>&1 && set"
foreach ($line in $envDump) {
  if ($line -match '^([^=]+)=(.*)$') {
    Set-Item -Path "Env:$($matches[1])" -Value $matches[2]
  }
}

Push-Location $injector
try {
  Write-Host "Configurando ($preset)..."
  cmake --preset $preset
  if ($LASTEXITCODE -ne 0) { throw "cmake configure falhou ($LASTEXITCODE)" }

  Write-Host "Compilando..."
  cmake --build --preset $preset
  if ($LASTEXITCODE -ne 0) { throw "cmake build falhou ($LASTEXITCODE)" }

  if (-not $NoTest) {
    Write-Host "Rodando testes (ctest)..."
    ctest --preset $preset
    if ($LASTEXITCODE -ne 0) { throw "ctest falhou ($LASTEXITCODE)" }
  }

  $out = Join-Path $injector "build/$preset"
  Write-Host "`nBinarios em: $out"
  Get-ChildItem -Path $out -Filter '*.dll' -Recurse -ErrorAction SilentlyContinue |
    ForEach-Object { Write-Host "  $($_.FullName)" }
}
finally {
  Pop-Location
}
