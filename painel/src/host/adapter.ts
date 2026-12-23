// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { createDraftsageHost } from './draftsage'
import { createPenguHost } from './pengu'

export type BridgeConfig = { baseUrl: string; token: string; pid?: number }
export type LcuEvent = { data: unknown; uri: string; eventType: string }

export interface HostAdapter {
  kind: 'pengu' | 'draftsage'
  getBridgeConfig(): Promise<BridgeConfig | null>
  observeLcu(uri: string, cb: (e: LcuEvent) => void): () => void
  lcuFetch(path: string): Promise<unknown>
  storage: { get(key: string): unknown; set(key: string, v: unknown): void; remove(key: string): void }
  toast(level: 'success' | 'error' | 'info', message: string): void
}

export type PluginContext = {
  socket?: { observe(api: string, cb: (e: LcuEvent) => void): { disconnect(): void } }
  rcp?: unknown
  meta?: { name: string; version?: string }
  // So no injetor: capacidade entregue pelo preload no init do painel (spec 06).
  draftsageHost?: { getBridgeConfig(): Promise<{ baseUrl: string; token: string }> }
}

export function detectHost(ctx: PluginContext, pluginUrl: string): HostAdapter | null {
  const w = window as unknown as Record<string, any>
  if (w.__draftsageHost?.kind === 'draftsage') return createDraftsageHost(w.__draftsageHost, ctx)
  if (typeof w.Pengu === 'object' && w.Pengu) return createPenguHost(ctx, pluginUrl)
  return null
}

export async function lcuFetchJson(path: string): Promise<unknown> {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`LCU ${r.status} em ${path}`)
  return r.json()
}

export function observeVia(ctx: PluginContext, uri: string, cb: (e: LcuEvent) => void): () => void {
  if (!ctx.socket) return () => {}
  const sub = ctx.socket.observe(uri, cb)
  return () => sub.disconnect()
}
