// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import type { HostAdapter } from '../host/adapter'
import { nativeFetch } from '../host/native'
import { apiMajor, HealthSchema, parse, SUPPORTED_API_MAJOR, type Health } from './schema'

export const PORT_FIRST = 48410
export const PORT_LAST = 48419

export type Discovery =
  | { kind: 'ok'; baseUrl: string; token: string; health: Health }
  | { kind: 'unpaired'; baseUrl: string; health: Health }
  | { kind: 'incompatible'; baseUrl: string; health: Health }
  | { kind: 'offline' }

export async function fetchHealth(baseUrl: string, f: typeof fetch = nativeFetch, timeoutMs = 1500): Promise<Health | null> {
  const ac = new AbortController()
  const timer = setTimeout(() => ac.abort(), timeoutMs)
  try {
    const r = await f(`${baseUrl}/v1/health`, { signal: ac.signal, cache: 'no-store' })
    if (!r.ok) return null
    const h = parse(HealthSchema, await r.json())
    return h && h.name === 'draftsage' ? h : null
  } catch {
    return null
  } finally {
    clearTimeout(timer)
  }
}

export async function discover(host: Pick<HostAdapter, 'getBridgeConfig'>, f: typeof fetch = nativeFetch): Promise<Discovery> {
  const cfg = await host.getBridgeConfig()
  if (cfg) {
    const health = await fetchHealth(cfg.baseUrl, f)
    if (health && (cfg.pid === undefined || cfg.pid === health.pid)) {
      if (apiMajor(health.api_version) !== SUPPORTED_API_MAJOR) return { kind: 'incompatible', baseUrl: cfg.baseUrl, health }
      return { kind: 'ok', baseUrl: cfg.baseUrl, token: cfg.token, health }
    }
  }
  for (let port = PORT_FIRST; port <= PORT_LAST; port++) {
    const baseUrl = `http://127.0.0.1:${port}`
    const health = await fetchHealth(baseUrl, f, 800)
    if (!health) continue
    if (apiMajor(health.api_version) !== SUPPORTED_API_MAJOR) return { kind: 'incompatible', baseUrl, health }
    return { kind: 'unpaired', baseUrl, health }
  }
  return { kind: 'offline' }
}
