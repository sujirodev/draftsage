// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { computed, signal } from '@preact/signals'
import type { DaemonStatus } from '../bridge/client'
import {
  ArenaSchema,
  FeatureListSchema,
  MatchupSchema,
  parse,
  ReplaySchema,
  SuggestionsSchema,
  type DaemonState,
  type Envelope,
  type Feature,
  type Welcome,
} from '../bridge/schema'
import { RISK_TEXT_VERSION, t } from '../i18n/pt-BR'
import { log } from '../log'

export type Api = { request(method: string, path: string, body?: unknown, timeoutMs?: number): Promise<any> }
export type ToastLevel = 'success' | 'error' | 'info' | 'warn'
export type Notify = (level: ToastLevel, message: string) => void
export type ToastItem = { id: number; level: ToastLevel; message: string }

export const AUTOMATION_IDS = ['auto_accept', 'auto_ban', 'auto_lock', 'auto_accept_invites']
export const TOGGLE_TIMEOUT_MS = 5000
export const TOAST_MS = 6000
export const TOAST_MAX = 5

export const status = signal<DaemonStatus>('connecting')
export const daemon = signal<DaemonState | null>(null)
export const features = signal<Feature[]>([])
export const lcuPhase = signal<string | null>(null)
export const invalidCount = signal(0)
export const toasts = signal<ToastItem[]>([])

// Modo replay (AJ-05): fatia `replay` do daemon; null fora dele ou fora do contrato.
export const replay = computed(() => parse(ReplaySchema, daemon.value?.replay))

// Em replay a fase vem so do daemon: a LCU real nao esta no cenario tocado.
export const phase = computed(() =>
  replay.value ? (daemon.value?.gameflow?.phase ?? 'None') : (lcuPhase.value ?? daemon.value?.gameflow?.phase ?? 'None'),
)

export const suggestions = computed(() => {
  const st = daemon.value
  const s = st?.suggestions
  if (!s) return null
  const csId = (st?.champ_select as { id?: string } | null | undefined)?.id
  if (s.champ_select_id && csId && s.champ_select_id !== csId) return null
  return s
})

export const build = computed(() => daemon.value?.builds?.current ?? null)

// Modo de jogo (AJ-25): o da champ select; fora dela, o da sessao do gameflow (fatia `mode`).
export type GameMode = 'rift' | 'aram' | 'arena' | 'outro'
const MODES: GameMode[] = ['rift', 'aram', 'arena', 'outro']
export const gameMode = computed<GameMode | null>(() => {
  const st = daemon.value
  const cs = st?.champ_select as { mode?: unknown } | null | undefined
  const gf = (st?.mode as { mode?: unknown } | null | undefined)?.mode
  // Na champ select vale so o modo dela (null = Rift, como no daemon); fora dela, o do gameflow.
  const m = cs ? cs.mode : gf
  return MODES.includes(m as GameMode) ? (m as GameMode) : null
})

export const arena = computed(() => {
  const st = daemon.value
  const a = parse(ArenaSchema, st?.arena)
  if (!a) return null
  const csId = (st?.champ_select as { id?: string } | null | undefined)?.id
  if (a.champ_select_id && csId && a.champ_select_id !== csId) return null
  return a
})

// Fatia de outra champ select (id diferente) ou fora do contrato nao aparece.
export const matchup = computed(() => {
  const st = daemon.value
  const m = parse(MatchupSchema, st?.matchup)
  if (!m || m.status === 'idle') return null
  const csId = (st?.champ_select as { id?: string } | null | undefined)?.id
  if (m.champ_select_id && csId && m.champ_select_id !== csId) return null
  return m
})

let notify: Notify = () => {}
export function setNotifier(fn: Notify): void {
  notify = fn
}

export function notifyUser(level: ToastLevel, message: string): void {
  notify(level, message)
}

let toastSeq = 0

// Erro fica ate o usuario fechar; o resto some sozinho depois de TOAST_MS.
export function pushToast(level: ToastLevel, message: string): void {
  const id = ++toastSeq
  if (toasts.value.some((x) => x.level === level && x.message === message)) return
  toasts.value = [...toasts.value, { id, level, message }].slice(-TOAST_MAX)
  if (level !== 'error') setTimeout(() => dismissToast(id), TOAST_MS)
}

export function dismissToast(id: number): void {
  toasts.value = toasts.value.filter((x) => x.id !== id)
}

export function isAutomation(f: Pick<Feature, 'id' | 'risk'>): boolean {
  return f.risk === 'automation' || AUTOMATION_IDS.includes(f.id)
}

function mergeFeatures(incoming: Feature[]): void {
  const byId = new Map(features.value.map((f) => [f.id, f]))
  for (const f of incoming) byId.set(f.id, { ...byId.get(f.id), ...f })
  features.value = [...byId.values()]
}

export function applySnapshot(state: DaemonState): void {
  daemon.value = state
  if (state.features) mergeFeatures(state.features)
}

export function applyWelcome(w: Welcome): void {
  applySnapshot(w.state as DaemonState)
}

export function applyEvent(e: Envelope): void {
  const cur = daemon.value
  switch (e.type) {
    case 'state.patch': {
      const { slice, value } = (e.data ?? {}) as { slice?: string; value?: unknown }
      if (!slice || !cur) return
      if (slice === 'features') {
        const list = parse(FeatureListSchema, value)
        if (!list) return void invalidCount.value++
        mergeFeatures(list)
      }
      if (slice === 'suggestions' && value !== null && !parse(SuggestionsSchema, value)) return void invalidCount.value++
      if (slice === 'matchup' && value !== null && !parse(MatchupSchema, value)) return void invalidCount.value++
      daemon.value = { ...cur, rev: e.rev, [slice]: value }
      return
    }
    case 'suggestion.updated': {
      const s = parse(SuggestionsSchema, e.data)
      if (!s || !cur) return void invalidCount.value++
      daemon.value = { ...cur, rev: e.rev, suggestions: s }
      return
    }
    case 'action.executed':
      // Convite aceito: o daemon manda um `toast` com o nome do amigo (AJ-26).
      if ((e.data as { kind?: string })?.kind === 'invite_accept') return
      notify('success', describeAction(e.data))
      return
    case 'action.rejected':
      // As recusas relevantes chegam como `toast` (mensagem clara do daemon); as do usuario ja
      // voltam na resposta REST. Notificar aqui duplicaria.
      return
    case 'toast': {
      const d = e.data as { level?: string; message?: string }
      if (d?.message) notify(d.level === 'error' || d.level === 'warn' ? d.level : 'info', d.message)
      return
    }
    default:
      return
  }
}

function describeAction(data: unknown): string {
  const kind = (data as { kind?: string })?.kind
  return kind ? `draftsage: ${kind} aplicado` : 'draftsage: acao aplicada'
}

export async function loadFeatures(api: Api): Promise<void> {
  const list = parse(FeatureListSchema, await api.request('GET', '/v1/features'))
  if (list) mergeFeatures(list)
}

export async function toggleFeature(api: Api, id: string, enabled: boolean, ackRisk = false): Promise<boolean> {
  const prev = features.value.find((f) => f.id === id)
  if (!prev) return false
  features.value = features.value.map((f) => (f.id === id ? { ...f, enabled } : f))
  const body: Record<string, unknown> = { enabled }
  if (ackRisk) {
    body.ack_risk = true
    body.ack_text_version = RISK_TEXT_VERSION
  }
  try {
    const res = await api.request('PUT', `/v1/features/${encodeURIComponent(id)}`, body, TOGGLE_TIMEOUT_MS)
    const parsed = parse(FeatureListSchema, [res])
    if (parsed) mergeFeatures(parsed)
    return true
  } catch (e) {
    features.value = features.value.map((f) => (f.id === id ? prev : f))
    notify('error', `${t.errors.toggleFailed} ${e instanceof Error ? e.message : ''}`.trim())
    log.warn('toggle recusado', id, e)
    return false
  }
}

type Named = { id: number; name: string }
export type GameData = { champions: Record<number, string>; spells: Record<number, string>; perks: Record<number, string>; items: Record<number, string> }
export const gameData = signal<GameData>({ champions: {}, spells: {}, perks: {}, items: {} })
let gameDataLoading: Promise<void> | null = null

function toMap(list: unknown): Record<number, string> {
  const map: Record<number, string> = {}
  if (Array.isArray(list)) for (const x of list as Named[]) if (x && x.id > 0) map[x.id] = x.name
  return map
}

export function loadGameData(lcuFetch: (p: string) => Promise<unknown>): Promise<void> {
  if (gameDataLoading) return gameDataLoading
  const get = (p: string) => lcuFetch(`/lol-game-data/assets/v1/${p}`).catch((e) => (log.warn('game-data', p, e), null))
  gameDataLoading = Promise.all([
    get('champion-summary.json'),
    get('summoner-spells.json'),
    get('perks.json'),
    get('perkstyles.json'),
    get('items.json'),
  ]).then(([champions, spells, perks, styles, items]) => {
    const perkMap = toMap(perks)
    Object.assign(perkMap, toMap((styles as { styles?: unknown } | null)?.styles))
    gameData.value = { champions: toMap(champions), spells: toMap(spells), perks: perkMap, items: toMap(items) }
  })
  return gameDataLoading
}

export function nameOf(kind: keyof GameData, id: number): string {
  return gameData.value[kind][id] ?? `#${id}`
}
