# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
# Progresso das suites de teste (AJ-31): le daemon/.test-progress.json e painel/.test-progress.json
# e mostra uma linha por suite. -Watch atualiza a cada 2 s ate todas terminarem.
#
#   pwsh scripts/test-progress.ps1
#   pwsh scripts/test-progress.ps1 -Watch
param(
    [switch]$Watch,
    [int]$IntervalSeconds = 2
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$suites = [ordered]@{
    daemon = Join-Path $root 'daemon/.test-progress.json'
    painel = Join-Path $root 'painel/.test-progress.json'
}

function Format-Duration([double]$Seconds) {
    $s = [int][math]::Round($Seconds)
    if ($s -ge 60) {
        $rest = $s % 60
        if ($rest -eq 0) { return "$([int][math]::Floor($s / 60))min" }
        return "$([int][math]::Floor($s / 60))min$($rest)s"
    }
    return "$($s)s"
}

function Read-Progress([string]$Path) {
    # O arquivo e trocado de uma vez pelo escritor; se pegar no meio da troca, tenta de novo.
    for ($i = 0; $i -lt 3; $i++) {
        try {
            return Get-Content -LiteralPath $Path -Raw -ErrorAction Stop | ConvertFrom-Json
        } catch {
            Start-Sleep -Milliseconds 50
        }
    }
    return $null
}

function Show-Suites {
    $script:allDone = $true
    foreach ($name in $suites.Keys) {
        $path = $suites[$name]
        if (-not (Test-Path -LiteralPath $path)) {
            Write-Output "$name sem execucao registrada"
            continue
        }
        $p = Read-Progress $path
        if ($null -eq $p) {
            Write-Output "$name progresso ilegivel"
            $script:allDone = $false
            continue
        }
        $pct = if ($p.total -gt 0) { [int][math]::Floor(100 * $p.done / $p.total) } else { 0 }
        $falhas = if ($p.failed -eq 1) { '1 falha' } else { "$($p.failed) falhas" }
        if ($p.finished) {
            $line = "$name terminado: $($p.done)/$($p.total), $falhas, em $(Format-Duration $p.elapsed_s)"
            $line += " (iniciado $(([datetime]$p.started_at).ToLocalTime().ToString('dd/MM HH:mm:ss')))"
        } else {
            $script:allDone = $false
            $eta = if ($null -eq $p.eta_s) { 'sem previsao' } else { "faltam ~$(Format-Duration $p.eta_s)" }
            $line = "$name $($p.done)/$($p.total) ($pct%), $falhas, $eta"
            if ($p.current) { $line += ", rodando $($p.current)" }
        }
        Write-Output $line
    }
}

if (-not $Watch) {
    Show-Suites
    exit 0
}

while ($true) {
    $lines = @(Show-Suites)
    Write-Output ('[{0:HH:mm:ss}]' -f (Get-Date))
    $lines | ForEach-Object { Write-Output "  $_" }
    if ($script:allDone) { break }
    Start-Sleep -Seconds $IntervalSeconds
}
