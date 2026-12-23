// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import type { HostAdapter, PluginContext } from './adapter'
import { lcuFetchJson, observeVia } from './adapter'

type DraftsageHost = {
  storage: HostAdapter['storage']
  toast?: { success(m: string): void; error(m: string): void }
}

// O token vem so da capacidade entregue no init (context.draftsageHost), nunca do
// window.__draftsageHost, que plugins da comunidade tambem enxergam (spec 06).
export function createDraftsageHost(h: DraftsageHost, ctx: PluginContext): HostAdapter {
  const bridge = ctx.draftsageHost
  return {
    kind: 'draftsage',
    async getBridgeConfig() {
      if (!bridge) return null
      try {
        return await bridge.getBridgeConfig()
      } catch {
        return null
      }
    },
    observeLcu: (uri, cb) => observeVia(ctx, uri, cb),
    lcuFetch: lcuFetchJson,
    storage: h.storage,
    toast(level, message) {
      if (level === 'error') h.toast?.error(message)
      else h.toast?.success(message)
    },
  }
}
