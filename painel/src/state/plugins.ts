// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { signal } from '@preact/signals'
import { parse, PluginListSchema, PluginSchema, type PluginList } from '../bridge/schema'
import { t } from '../i18n/pt-BR'
import { log } from '../log'
import { type Api, notifyUser as notify, TOGGLE_TIMEOUT_MS } from './store'

export const pluginList = signal<PluginList | null>(null)

export async function loadPlugins(api: Api): Promise<void> {
  try {
    const parsed = parse(PluginListSchema, await api.request('GET', '/v1/plugins'))
    if (parsed) pluginList.value = parsed
  } catch (e) {
    notify('error', t.plugins.loadFailed)
    log.warn('GET /v1/plugins', e)
  }
}

export async function togglePlugin(api: Api, id: string, enabled: boolean, ackRisk = false): Promise<boolean> {
  const prev = pluginList.value
  if (!prev) return false
  const set = (on: boolean, restart: boolean) => {
    const cur = pluginList.value ?? prev
    pluginList.value = {
      ...cur,
      restart_required: restart,
      plugins: cur.plugins.map((p) => (p.id === id ? { ...p, enabled: on } : p)),
    }
  }
  // Otimista, como os toggles de funcoes; volta se o daemon recusar.
  set(enabled, prev.restart_required)
  const body: Record<string, unknown> = { enabled }
  if (ackRisk) body.ack_risk = true
  try {
    const res = parse(PluginSchema, await api.request('PUT', `/v1/plugins/${encodeURIComponent(id)}`, body, TOGGLE_TIMEOUT_MS))
    set(res?.enabled ?? enabled, true)
    return true
  } catch (e) {
    set(!enabled, prev.restart_required)
    notify('error', `${t.plugins.toggleFailed} ${e instanceof Error ? e.message : ''}`.trim())
    log.warn('toggle de plugin recusado', id, e)
    return false
  }
}
