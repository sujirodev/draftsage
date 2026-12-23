// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { parse, BridgeFileSchema } from '../bridge/schema'
import type { HostAdapter, PluginContext } from './adapter'
import { lcuFetchJson, observeVia } from './adapter'

export async function readBridgeFile(pluginUrl: string, f: typeof fetch = fetch) {
  const url = new URL(`./bridge.json?ts=${Date.now()}`, pluginUrl)
  const r = await f(url.href, { cache: 'no-store' })
  if (!r.ok) return null
  const b = parse(BridgeFileSchema, await r.json())
  return b ? { baseUrl: `http://${b.host}:${b.port}`, token: b.token, pid: b.pid } : null
}

export function createPenguHost(ctx: PluginContext, pluginUrl: string): HostAdapter {
  const w = window as unknown as Record<string, any>
  const ds = w.DataStore
  return {
    kind: 'pengu',
    async getBridgeConfig() {
      try {
        return await readBridgeFile(pluginUrl)
      } catch {
        return null
      }
    },
    observeLcu: (uri, cb) => observeVia(ctx, uri, cb),
    lcuFetch: lcuFetchJson,
    storage: {
      get: (k) => ds?.get(k),
      set: (k, v) => ds?.set(k, v),
      remove: (k) => ds?.remove?.(k),
    },
    toast(level, message) {
      const toast = w.Toast
      if (!toast) return
      if (level === 'error') toast.error?.(message)
      else toast.success?.(message)
    },
  }
}
