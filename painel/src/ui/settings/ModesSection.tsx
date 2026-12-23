// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Toggles por modo de jogo (AJ-25): PATCH /v1/config {modes: {<modo>: {<funcao>: bool}}}.
import { useState } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'
import { log } from '../../log'
import { type Api, features, loadFeatures, notifyUser, status } from '../../state/store'

const MODES = ['rift', 'aram', 'arena', 'outro']

export function ModesSection({ api }: { api: Api }) {
  const [busy, setBusy] = useState<string | null>(null)
  const online = status.value === 'online'
  const rows = features.value.filter((f) => f.modes)
  if (rows.length === 0) return null

  async function set(feature: string, mode: string, enabled: boolean) {
    const key = `${feature}.${mode}`
    setBusy(key)
    try {
      await api.request('PATCH', '/v1/config', { modes: { [mode]: { [feature]: enabled } } })
      await loadFeatures(api)
    } catch (e) {
      log.warn('toggle de modo recusado', feature, mode, e)
      notifyUser('error', t.modes.failed)
    } finally {
      setBusy(null)
    }
  }

  return (
    <section aria-label={t.modes.title}>
      <h3>{t.modes.title}</h3>
      <p class="note">{t.modes.help}</p>
      <table class="modes">
        <thead>
          <tr>
            <th />
            {MODES.map((m) => (
              <th key={m}>{t.modes.names[m]}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((f) => (
            <tr key={f.id}>
              <td>{t.features[f.id] ?? f.id}</td>
              {MODES.map((m) => {
                const cell = f.modes?.[m]
                const supported = cell?.supported ?? true
                return (
                  <td key={m}>
                    <input
                      type="checkbox"
                      aria-label={`${t.features[f.id] ?? f.id}: ${t.modes.names[m]}`}
                      checked={supported && (cell?.enabled ?? true)}
                      disabled={!online || !supported || busy === `${f.id}.${m}`}
                      onChange={(e) => void set(f.id, m, (e.currentTarget as HTMLInputElement).checked)}
                    />
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
