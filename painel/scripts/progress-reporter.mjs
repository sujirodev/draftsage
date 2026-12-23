// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Progresso da suite do painel em .test-progress.json, no mesmo formato do daemon (AJ-31).
// O vitest so conhece os testes de um arquivo depois de coleta-lo: ate todos os arquivos
// serem coletados, o total e o da rodada anterior (se maior). O ETA usa a fracao de arquivos
// concluidos (rodam em paralelo); antes do primeiro, o tempo total da rodada anterior.
import { readFileSync, renameSync, unlinkSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

export function writeAtomic(path, data) {
  const tmp = `${path}.${process.pid}.tmp`
  try {
    writeFileSync(tmp, JSON.stringify(data), 'utf8')
    renameSync(tmp, path)
    return true
  } catch {
    try {
      unlinkSync(tmp)
    } catch {}
    return false
  }
}

function readPrevious(path) {
  try {
    const prev = JSON.parse(readFileSync(path, 'utf8'))
    return prev && prev.finished ? prev : null
  } catch {
    return null
  }
}

export function estimateEta({ elapsed, filesDone, filesTotal, previousElapsed }) {
  if (filesTotal > 0 && filesDone >= filesTotal) return 0
  if (filesDone > 0) return (elapsed * (filesTotal - filesDone)) / filesDone
  if (previousElapsed != null) return Math.max(0, previousElapsed - elapsed)
  return null
}

export default class ProgressReporter {
  constructor(file = resolve(process.cwd(), '.test-progress.json')) {
    this.file = file
  }

  onTestRunStart(specifications) {
    this.previous = readPrevious(this.file)
    this.t0 = performance.now()
    this.startedAt = new Date().toISOString().replace(/\.\d+Z$/, '+00:00')
    this.filesTotal = specifications.length
    this.filesCollected = 0
    this.filesDone = 0
    this.collected = 0
    this.done = 0
    this.failed = 0
    this.current = null
    this.write(false)
  }

  onTestModuleCollected(module) {
    this.filesCollected += 1
    for (const _ of module.children.allTests()) this.collected += 1
    this.write(false)
  }

  onTestModuleStart(module) {
    this.current = module.relativeModuleId ?? module.moduleId
  }

  onTestCaseResult(testCase) {
    this.done += 1
    if (testCase.result().state === 'failed') this.failed += 1
    this.write(false)
  }

  onTestModuleEnd() {
    this.filesDone += 1
    this.write(false)
  }

  onTestRunEnd() {
    this.current = null
    this.write(true)
  }

  write(finished) {
    const elapsed = (performance.now() - this.t0) / 1000
    const allCollected = this.filesCollected >= this.filesTotal
    const total = finished || allCollected ? this.collected : Math.max(this.collected, this.previous?.total ?? 0)
    const eta = finished
      ? 0
      : estimateEta({
          elapsed,
          filesDone: this.filesDone,
          filesTotal: this.filesTotal,
          previousElapsed: this.previous?.elapsed_s ?? null,
        })
    writeAtomic(this.file, {
      done: this.done,
      total: finished ? this.done : total,
      failed: this.failed,
      current: this.current,
      elapsed_s: Math.round(elapsed * 100) / 100,
      eta_s: eta == null ? null : Math.round(eta * 10) / 10,
      started_at: this.startedAt,
      finished,
    })
  }
}
