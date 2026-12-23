// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useEffect, useState } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'
import { type Api, daemon } from '../../state/store'

// Amigos para o aceite automatico de convites (AJ-26). Marcacao guardada pelo puuid no daemon.
export type Friend = { puuid: string; name: string; availability: string; auto_accept: boolean }
type Last = { outcome?: string; reason?: string | null; from_name?: string; phase?: string }

export function lastInviteText(last: Last | null | undefined): string | null {
  if (!last?.outcome) return null
  const c = t.invites
  const who = last.from_name || c.someone
  const reason = c.reasons[last.reason ?? ''] ?? last.reason ?? ''
  const why = reason.replace('{phase}', last.phase ?? '?')
  const outcome = c.outcomes[last.outcome] ?? last.outcome
  return `${c.last}: ${who}, ${outcome}${why ? ` (${why})` : ''}`
}

export function InvitesSection({ api, disabled }: { api: Api; disabled: boolean }) {
  const [list, setList] = useState<Friend[] | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)

  async function load() {
    setMsg(null)
    try {
      const r = await api.request('GET', '/v1/invites/friends')
      setList(Array.isArray(r) ? (r as Friend[]) : [])
    } catch {
      setMsg(t.invites.loadFailed)
    }
  }

  useEffect(() => {
    if (!disabled) void load()
  }, [api, disabled])

  async function mark(f: Friend, on: boolean) {
    setBusy(f.puuid)
    setMsg(null)
    try {
      await api.request('PUT', `/v1/invites/friends/${encodeURIComponent(f.puuid)}`, { auto_accept: on })
      setList((cur) => (cur ?? []).map((x) => (x.puuid === f.puuid ? { ...x, auto_accept: on } : x)))
    } catch {
      setMsg(t.invites.saveFailed)
    } finally {
      setBusy(null)
    }
  }

  const last = lastInviteText((daemon.value as { invites?: { last?: Last | null } } | null)?.invites?.last)

  return (
    <section class="sub" aria-label={t.invites.title}>
      <h4>{t.invites.title}</h4>
      <p class="note risk">{t.invites.warning}</p>
      {last && (
        <p class="note" role="status">
          {last}
        </p>
      )}
      {list === null && !msg && <p class="note">{disabled ? t.errors.offline : '...'}</p>}
      {list && list.length === 0 && <p class="note">{t.invites.empty}</p>}
      {list?.map((f) => (
        <div class="row sub" key={f.puuid}>
          <label>
            <input
              type="checkbox"
              checked={f.auto_accept}
              disabled={disabled || busy === f.puuid}
              onChange={(e) => void mark(f, (e.currentTarget as HTMLInputElement).checked)}
            />
            {f.name || `${t.invites.unknown} (${f.puuid.slice(0, 8)})`}
          </label>
          {f.availability && <span class="note">{t.invites.availability[f.availability] ?? f.availability}</span>}
        </div>
      ))}
      <div class="row sub">
        <button type="button" class="btn" disabled={disabled} onClick={() => void load()}>
          {t.invites.reload}
        </button>
        {msg && (
          <span class="note" role="status">
            {msg}
          </span>
        )}
      </div>
    </section>
  )
}
