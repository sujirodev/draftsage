// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useEffect, useState } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'
import type { Api } from '../../state/store'

// Atraso do aceite automatico: sorteado entre min e max (segundos no painel, ms no daemon).
export const MAX_DELAY_S = 10

type Opts = { min_delay_ms: number; max_delay_ms: number }

function toText(ms: number): string {
  return String(Math.round(ms / 100) / 10)
}

export function validateDelays(minText: string, maxText: string): string | null {
  const min = Number(minText.replace(',', '.'))
  const max = Number(maxText.replace(',', '.'))
  if (minText.trim() === '' || maxText.trim() === '' || !Number.isFinite(min) || !Number.isFinite(max)) {
    return t.acceptDelay.invalid
  }
  if (min < 0 || max > MAX_DELAY_S) return t.acceptDelay.range.replace('{max}', String(MAX_DELAY_S))
  if (max < min) return t.acceptDelay.order
  return null
}

export function AcceptDelay({ api, disabled }: { api: Api; disabled: boolean }) {
  const [minText, setMin] = useState('')
  const [maxText, setMax] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let alive = true
    Promise.resolve(api.request('GET', '/v1/config'))
      .then((cfg) => {
        const o: Opts | undefined = cfg?.features?.auto_accept_opts
        if (alive && o) {
          setMin(toText(o.min_delay_ms))
          setMax(toText(o.max_delay_ms))
        }
      })
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [api])

  const error = minText === '' && maxText === '' ? null : validateDelays(minText, maxText)

  async function save() {
    if (validateDelays(minText, maxText)) return
    const min_delay_ms = Math.round(Number(minText.replace(',', '.')) * 1000)
    const max_delay_ms = Math.round(Number(maxText.replace(',', '.')) * 1000)
    setBusy(true)
    setMsg(null)
    try {
      await api.request('PATCH', '/v1/config', { features: { auto_accept_opts: { min_delay_ms, max_delay_ms } } })
      setMsg(t.acceptDelay.saved)
    } catch {
      setMsg(t.acceptDelay.failed)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div class="row sub">
      <label>
        {t.acceptDelay.min}{' '}
        <input
          type="number"
          min="0"
          max={String(MAX_DELAY_S)}
          step="0.1"
          aria-label={t.acceptDelay.min}
          value={minText}
          disabled={disabled || busy}
          onInput={(e) => setMin((e.currentTarget as HTMLInputElement).value)}
        />
      </label>
      <label>
        {t.acceptDelay.max}{' '}
        <input
          type="number"
          min="0"
          max={String(MAX_DELAY_S)}
          step="0.1"
          aria-label={t.acceptDelay.max}
          value={maxText}
          disabled={disabled || busy}
          onInput={(e) => setMax((e.currentTarget as HTMLInputElement).value)}
        />
      </label>
      <button type="button" class="btn" disabled={disabled || busy || !!error || minText === ''} onClick={() => void save()}>
        {t.acceptDelay.save}
      </button>
      {(error ?? msg) && (
        <span class="note" role="status">
          {error ?? msg}
        </span>
      )}
    </div>
  )
}
