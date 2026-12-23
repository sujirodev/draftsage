# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# draftsage - funcoes comuns da ativacao do injetor (dev, ate existir a etapa 4).
# Carregado por injector-activate.ps1 e injector-deactivate.ps1 (dot-source).
# Contratos: docs/specs/00-visao-geral.md C-02, C-04 e C-05.

$IfeoSubKey = 'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe'
$AppDir = Join-Path $env:ProgramFiles 'draftsage'
$BootDir = Join-Path $env:ProgramData 'draftsage'
$BootDll = Join-Path $BootDir 'draftsage-boot.dll'
$OurDebugger = "rundll32 `"$BootDll`", #6000"
$DataDir = Join-Path $env:LOCALAPPDATA 'draftsage'
$RuntimeDir = Join-Path $DataDir 'runtime'
$RepoDir = Split-Path -Parent $PSScriptRoot
$BackupFile = Join-Path $RepoDir 'injector\backup-ifeo-pengu.txt'
$Utf8NoBom = New-Object System.Text.UTF8Encoding $false

function Assert-Admin {
  $p = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Rode este script num PowerShell elevado (admin): o IFEO fica em HKLM.'
  }
}

# C:\ProgramData herda para subpastas "criar arquivos/pastas" para Users, entao
# qualquer usuario comum poderia plantar DLLs ao lado do boot (o rundll32 procura
# dependencias na pasta da DLL) ou criar a pasta antes de nos e ficar dono dela.
# Aqui a pasta passa a ter dono Administradores e DACL protegida (SYSTEM e
# Administradores: total; Users: leitura), e tudo que nao e o boot e apagado.
function Protect-BootDir {
  New-Item -ItemType Directory -Force -Path $BootDir | Out-Null
  & icacls $BootDir /setowner '*S-1-5-32-544' /T /C /Q | Out-Null
  & icacls $BootDir /reset /Q | Out-Null
  & icacls $BootDir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' /Q | Out-Null
  if ($LASTEXITCODE -ne 0) { throw "icacls falhou ao proteger $BootDir" }
  Get-ChildItem -Force $BootDir | Where-Object { $_.Name -notlike 'draftsage-boot.dll*' } |
    ForEach-Object { Write-Warning "Removendo arquivo estranho na pasta do boot: $($_.FullName)"; Remove-Item -Recurse -Force $_.FullName }
  if (Get-ChildItem -Force $BootDir) { & icacls "$BootDir\*" /reset /T /C /Q | Out-Null }
}

function Open-IfeoKey([bool]$Writable) {
  $hklm = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
  if ($Writable) { return $hklm.CreateSubKey($IfeoSubKey) }
  return $hklm.OpenSubKey($IfeoSubKey)
}

function Get-IfeoDebugger {
  $k = Open-IfeoKey $false
  if (-not $k) { return $null }
  try { return $k.GetValue('Debugger') } finally { $k.Close() }
}

function Set-IfeoDebugger([string]$Value) {
  $k = Open-IfeoKey $true
  try { $k.SetValue('Debugger', $Value, [Microsoft.Win32.RegistryValueKind]::String) } finally { $k.Close() }
}

# Remove so o valor Debugger e, se a chave ficar vazia, a chave (C-04).
function Remove-IfeoDebugger {
  $k = Open-IfeoKey $true
  try {
    $k.DeleteValue('Debugger', $false)
    $empty = ($k.ValueCount -eq 0 -and $k.SubKeyCount -eq 0)
  } finally { $k.Close() }
  if ($empty) {
    $hklm = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
    $hklm.DeleteSubKey($IfeoSubKey, $false)
  }
}

function Test-OurDebugger([string]$Value) {
  return $Value -and $Value.Trim() -ieq $OurDebugger
}

function Get-LeagueDir {
  $proc = Get-Process -Name LeagueClient -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($proc -and $proc.Path) { return Split-Path -Parent $proc.Path }
  return 'C:\Riot Games\League of Legends'
}

# Chamada a LCU com as credenciais do lockfile. Retorna $null se o client nao estiver aberto.
function Invoke-Lcu([string]$Method, [string]$Path) {
  $lock = Join-Path (Get-LeagueDir) 'lockfile'
  if (-not (Test-Path $lock)) { return $null }
  $parts = (Get-Content -Raw $lock).Trim() -split ':'
  $auth = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("riot:$($parts[3])"))
  $uri = "https://127.0.0.1:$($parts[2])$Path"
  return Invoke-RestMethod -Method $Method -Uri $uri -SkipCertificateCheck -TimeoutSec 10 `
    -Headers @{ Authorization = "Basic $auth" }
}

# Reinicia so a UX (LeagueClientUx). O LeagueClient.exe relanca a UX e o IFEO dispara.
function Restart-LeagueUx {
  if (-not (Get-Process -Name LeagueClient -ErrorAction SilentlyContinue)) {
    Write-Host 'LeagueClient.exe nao esta aberto; nada a reiniciar.'
    return $false
  }
  $old = @(Get-Process -Name LeagueClientUx -ErrorAction SilentlyContinue | ForEach-Object Id)
  Write-Host 'POST /riotclient/kill-and-restart-ux'
  Invoke-Lcu POST '/riotclient/kill-and-restart-ux' | Out-Null
  # Espera a UX nova (pid diferente) aparecer.
  $deadline = (Get-Date).AddSeconds(60)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 2
    $new = @(Get-Process -Name LeagueClientUx -ErrorAction SilentlyContinue | Where-Object { $old -notcontains $_.Id })
    if ($new.Count -gt 0) { break }
  }
  # Depois do restart a UX pode ficar em "Quit" sem janela; ux-show carrega o frontend.
  # Repete o ux-show (a cada ~10 s) ate a UX ficar visivel (ShowMain).
  $lastShow = [DateTime]::MinValue
  $deadline = (Get-Date).AddSeconds(60)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 3
    try { $state = Invoke-Lcu GET '/riotclient/ux-state' } catch { continue }
    if ($state -eq 'ShowMain') { Write-Host 'ux-state = ShowMain'; return $true }
    if ($state -eq 'Quit' -and ((Get-Date) - $lastShow).TotalSeconds -ge 10) {
      Write-Host 'ux-state = Quit; POST /riotclient/ux-show'
      try { Invoke-Lcu POST '/riotclient/ux-show' | Out-Null } catch {}
      $lastShow = Get-Date
    }
  }
  Write-Warning "UX nao chegou a ShowMain (ultimo ux-state: $state)."
  return $true
}
