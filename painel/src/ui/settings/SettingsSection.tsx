// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useState } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'
import { type Api, features, isAutomation, status, toggleFeature } from '../../state/store'
import { AcceptDelay } from './AcceptDelay'
import { AutoAcceptStatus } from './AutoAcceptStatus'
import { InvitesSection } from './InvitesSection'
import { RiskDialog } from './RiskDialog'

export function SettingsSection({ api }: { api: Api }) {
  const [pending, setPending] = useState<string | null>(null)
  const online = status.value === 'online'

  function onChange(id: string, enabled: boolean, automation: boolean) {
    if (enabled && automation) return setPending(id)
    void toggleFeature(api, id, enabled)
  }

  return (
    <section aria-label="Funcoes do draftsage">
      <h3>{t.tabs.features}</h3>
      {features.value.length === 0 && <p class="note">{online ? '...' : t.errors.offline}</p>}
      {features.value.filter((f) => f.id !== 'advisor').map((f) => {
        const automation = isAutomation(f)
        const blocked = f.blocked_reason ? (t.blocked[f.blocked_reason] ?? f.blocked_reason) : null
        const row = (
          <div class="row" key={f.id}>
            <label>
              <input
                type="checkbox"
                checked={f.enabled}
                disabled={!online || (!!blocked && !f.enabled)}
                onChange={(e) => onChange(f.id, (e.currentTarget as HTMLInputElement).checked, automation)}
              />
              {t.features[f.id] ?? f.id}
            </label>
            {blocked ? <span class="note">{blocked}</span> : automation ? <span class="risk">risco</span> : null}
          </div>
        )
        if (f.id === 'auto_accept_invites') {
          return (
            <div key={f.id}>
              {row}
              <InvitesSection api={api} disabled={!online} />
            </div>
          )
        }
        if (f.id !== 'auto_accept') return row
        return (
          <div key={f.id}>
            {row}
            <AcceptDelay api={api} disabled={!online} />
            <AutoAcceptStatus />
          </div>
        )
      })}
      {pending && (
        <RiskDialog
          label={t.features[pending] ?? pending}
          onCancel={() => setPending(null)}
          onConfirm={() => {
            const id = pending
            setPending(null)
            void toggleFeature(api, id, true, true)
          }}
        />
      )}
    </section>
  )
}
