// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useEffect, useState } from 'preact/hooks'
import type { Plugin } from '../../bridge/schema'
import { nativeFetch } from '../../host/native'
import { t } from '../../i18n/pt-BR'
import { loadPlugins, pluginList, togglePlugin } from '../../state/plugins'
import { type Api, status } from '../../state/store'
import { RiskDialog } from './RiskDialog'

// Plugins da comunidade do Pengu no injetor (spec 06): todos desligados por padrao,
// aviso fixo e confirmacao extra para os que automatizam acoes no client.
export function PluginsSection({ api, restartUx }: { api: Api; restartUx?: () => void }) {
  const [pending, setPending] = useState<Plugin | null>(null)
  const online = status.value === 'online'
  const list = pluginList.value

  useEffect(() => {
    if (online) void loadPlugins(api)
  }, [online])

  function onChange(p: Plugin, enabled: boolean) {
    if (enabled && p.automation.length > 0) return setPending(p)
    void togglePlugin(api, p.id, enabled)
  }

  function restart() {
    if (restartUx) return restartUx()
    void nativeFetch('/riotclient/kill-and-restart-ux', { method: 'POST' })
  }

  return (
    <section aria-label={t.plugins.title}>
      <h3>{t.plugins.title}</h3>
      <p class="note">{t.plugins.warning}</p>
      {list && (
        <p class="note">
          {t.plugins.folder}: {list.plugins_dir}
        </p>
      )}
      {list && !list.dir_exists && <p class="note">{t.plugins.noDir}</p>}
      {list && list.dir_exists && list.plugins.length === 0 && <p class="note">{t.plugins.empty}</p>}
      {list?.plugins.map((p) => (
        <div class="row" key={p.id}>
          <label title={p.description ?? p.id}>
            <input
              type="checkbox"
              checked={p.enabled}
              disabled={!online}
              onChange={(e) => onChange(p, (e.currentTarget as HTMLInputElement).checked)}
            />
            {p.name}
          </label>
          <span>
            {p.automation.length > 0 && <span class="risk">{t.plugins.automation}</span>}
            {p.remote_code && <span class="risk"> {t.plugins.remote}</span>}
            {p.enabled && p.loaded && <span class="note"> {t.plugins.loaded}</span>}
            {p.enabled && p.error && <span class="risk"> {t.plugins.failed}</span>}
          </span>
        </div>
      ))}
      {list?.restart_required && (
        <div class="row">
          <span class="note">{t.plugins.restartNeeded}</span>
          <button type="button" class="btn" onClick={restart}>
            {t.plugins.restart}
          </button>
        </div>
      )}
      {pending && (
        <RiskDialog
          label={pending.name}
          title={t.plugins.riskTitle}
          text={t.plugins.riskText.replace('{acoes}', pending.automation.join(', '))}
          onCancel={() => setPending(null)}
          onConfirm={() => {
            const p = pending
            setPending(null)
            void togglePlugin(api, p.id, true, true)
          }}
        />
      )}
    </section>
  )
}
