// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useState } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'
import { type Api, type Notify, replay } from '../../state/store'

// "mm:ss" a partir de ms (minutos sem teto: cenarios passam de uma hora).
export function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

// Selo do modo replay (AJ-05) com pausar/continuar/reiniciar; some fora do replay.
export function ReplayBadge({ api, notify }: { api: Api; notify: Notify }) {
  const r = replay.value
  const [busy, setBusy] = useState(false)
  if (!r) return null

  async function send(cmd: 'pause' | 'resume' | 'restart') {
    setBusy(true)
    try {
      await api.request('POST', `/v1/dev/replay/${cmd}`)
    } catch {
      notify('error', t.replay.failed)
    } finally {
      setBusy(false)
    }
  }

  const playing = r.status === 'playing'
  return (
    <div class="replay" role="status" data-status={r.status}>
      <strong>
        {t.replay.badge} {r.scenario} t={clock(r.t_ms)}
      </strong>
      <span class="note">{t.replay.status[r.status] ?? r.status}</span>
      {playing ? (
        <button type="button" disabled={busy} onClick={() => send('pause')}>
          {t.replay.pause}
        </button>
      ) : (
        <button type="button" disabled={busy || r.status === 'waiting' || r.status === 'finished'} onClick={() => send('resume')}>
          {t.replay.resume}
        </button>
      )}
      <button type="button" disabled={busy} onClick={() => send('restart')}>
        {t.replay.restart}
      </button>
    </div>
  )
}
