# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - confere que a versao e a mesma em todos os lugares (usado por ci.yml e release.yml):
#   injector/VERSION, daemon/pyproject.toml, painel/package.json,
#   daemon/src/draftsage/__init__.py (__version__) e painel/src/bridge/client.ts (CLIENT_VERSION).
# Em tag (GITHUB_REF_TYPE=tag), a tag precisa ser v<versao>. Escreve version=<x.y.z> em
# GITHUB_OUTPUT quando a variavel existe.
#
# Uso: pwsh scripts/check-version.ps1 [-Root <raiz do repositorio>]
param(
  [string]$Root
)

$ErrorActionPreference = 'Stop'
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }

function Get-Match([string]$File, [string]$Pattern) {
  $path = Join-Path $Root $File
  $m = Select-String -Path $path -Pattern $Pattern | Select-Object -First 1
  if (-not $m) { throw "Versao nao encontrada em $File (padrao $Pattern)" }
  $m.Matches[0].Groups[1].Value
}

$found = [ordered]@{
  'injector/VERSION'                 = (Get-Content -Raw (Join-Path $Root 'injector/VERSION')).Trim()
  'daemon/pyproject.toml'            = Get-Match 'daemon/pyproject.toml' '^version = "([^"]+)"\s*$'
  'painel/package.json'              = (Get-Content -Raw (Join-Path $Root 'painel/package.json') | ConvertFrom-Json).version
  'daemon/src/draftsage/__init__.py' = Get-Match 'daemon/src/draftsage/__init__.py' '^__version__ = "([^"]+)"\s*$'
  'painel/src/bridge/client.ts'      = Get-Match 'painel/src/bridge/client.ts' "^export const CLIENT_VERSION = '([^']+)'"
}

$version = $found['injector/VERSION']
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw "injector/VERSION nao e X.Y.Z: '$version'" }

$bad = @($found.Keys | Where-Object { $found[$_] -ne $version })
if ($bad.Count) {
  $found.GetEnumerator() | ForEach-Object { Write-Host ('{0,-36} {1}' -f $_.Key, $_.Value) }
  throw "Versoes diferentes (referencia: injector/VERSION = $version): $($bad -join ', ')"
}

if ($env:GITHUB_REF_TYPE -eq 'tag' -and $env:GITHUB_REF_NAME -ne "v$version") {
  throw "Tag $($env:GITHUB_REF_NAME) nao bate com a versao v$version"
}

Write-Host "Versao $version consistente em $($found.Count) arquivos."
if ($env:GITHUB_OUTPUT) { "version=$version" >> $env:GITHUB_OUTPUT }
