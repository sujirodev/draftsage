// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
// @ts-expect-error modulo JS de dev sem tipos
import { startMockDaemon } from '../../dev/mock-daemon.mjs'
import { BridgeClient, type DaemonStatus } from '../../src/bridge/client'
import { discover } from '../../src/bridge/discovery'
import { type Envelope, MatchupSchema, parse } from '../../src/bridge/schema'

const TOKEN = 'token-de-teste-CA15-xyz'
let d: Awaited<ReturnType<typeof startMockDaemon>>
let logs: string[]

beforeEach(async () => {
  d = await startMockDaemon({ port: 0, token: TOKEN, quiet: true })
  logs = []
  for (const m of ['log', 'info', 'warn', 'error', 'debug'] as const) {
    vi.spyOn(console, m).mockImplementation((...a: unknown[]) => void logs.push(a.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))).join(' ')))
  }
})
afterEach(async () => {
  vi.restoreAllMocks()
  await d.stop()
})

function client(token = TOKEN) {
  const statuses: DaemonStatus[] = []
  const events: Envelope[] = []
  let welcomed = 0
  const c = new BridgeClient({
    discover: () => discover({ getBridgeConfig: async () => ({ baseUrl: d.baseUrl, token }) }),
    handlers: {
      onStatus: (s) => statuses.push(s),
      onWelcome: () => welcomed++,
      onSnapshot: () => {},
      onEvent: (e) => events.push(e),
      onInvalid: () => {},
    },
  })
  return { c, statuses, events, welcomed: () => welcomed }
}

describe('painel x mock do daemon (contrato 00)', () => {
  it('handshake, eventos, toggles com ack e hover', async () => {
    const { c, statuses, events, welcomed } = client()
    c.start()
    await vi.waitFor(() => expect(statuses).toContain('online'))
    expect(welcomed()).toBe(1)

    const features = await c.request<{ id: string }[]>('GET', '/v1/features')
    expect(features.map((f) => f.id)).toContain('auto_accept')

    await expect(c.request('PUT', '/v1/features/auto_accept', { enabled: true })).rejects.toMatchObject({ status: 409, code: 'risk_ack_required' })
    const on = await c.request<{ enabled: boolean }>('PUT', '/v1/features/auto_accept', { enabled: true, ack_risk: true, ack_text_version: 1 })
    expect(on.enabled).toBe(true)
    await vi.waitFor(() => expect(events.some((e) => e.type === 'state.patch' && (e.data as { slice: string }).slice === 'features')).toBe(true))

    d.setPhase('ChampSelect')
    await vi.waitFor(() => expect(events.filter((e) => e.type === 'state.patch').length).toBeGreaterThanOrEqual(5))
    expect(events.map((e) => e.seq)).toEqual(events.map((_, i) => i + 1))

    const hover = await c.request<{ status: string }>('POST', '/v1/actions/hover', { champion_id: 103, action_id: 1 })
    expect(hover.status).toBe('hovered')
    c.stop()

    expect(logs.join('\n')).not.toContain(TOKEN)
  })

  it('matchup: fatia na champ select, pin, apply e consulta avulsa (C-27, C-28)', async () => {
    const { c, statuses, events } = client()
    c.start()
    await vi.waitFor(() => expect(statuses).toContain('online'))
    await expect(c.request('POST', '/v1/matchup/pin', { champion_id: 82 })).rejects.toMatchObject({ status: 409, code: 'not_in_champ_select' })

    d.setPhase('ChampSelect')
    await vi.waitFor(() => expect(events.some((e) => (e.data as { slice?: string })?.slice === 'matchup')).toBe(true))
    expect(parse(MatchupSchema, d.state.matchup)?.primary_opponent?.champion_id).toBe(82)

    const pinned = await c.request<{ primary_opponent: { champion_id: number; pinned: boolean } }>('POST', '/v1/matchup/pin', { champion_id: 64 })
    expect(pinned.primary_opponent).toMatchObject({ champion_id: 64, pinned: true })
    await expect(c.request('POST', '/v1/matchup/pin', { champion_id: 1 })).rejects.toMatchObject({ status: 422 })
    const unpinned = await c.request<{ pin: unknown; primary_opponent: { champion_id: number } }>('POST', '/v1/matchup/pin', { champion_id: null })
    expect(unpinned).toMatchObject({ pin: null, primary_opponent: { champion_id: 82 } })
    const manual = await c.request('POST', '/v1/matchup/pin', { champion_id: null, position: 'middle' })
    expect(manual).toMatchObject({ my_position: 'middle', position_source: 'manual', pin: { champion_id: null, position: 'middle' } })
    const back = await c.request('POST', '/v1/matchup/pin', { champion_id: null, position: null })
    expect(back).toMatchObject({ my_position: 'top', position_source: 'assigned', pin: null })

    const base = { champion_id: 157, vs: 82, position: 'top' }
    const ok = await c.request('POST', '/v1/matchup/apply', { ...base, parts: ['runes'], rune_option_id: 'opgg_mcp:0' })
    expect(ok).toEqual({ results: [{ part: 'runes', status: 'applied' }] })
    await expect(c.request('POST', '/v1/matchup/apply', { ...base, parts: ['runes'], rune_option_id: 'x' })).rejects.toMatchObject({ status: 404, code: 'not_found' })
    await expect(c.request('POST', '/v1/matchup/apply', { ...base, parts: ['runes'] })).rejects.toMatchObject({ status: 422 })

    const data = await c.request<Record<string, unknown>>('GET', '/v1/matchup?champion_id=157&vs=82&position=top')
    expect(data).toMatchObject({ champion_id: 157, vs_champion_id: 82, position: 'top', summary: { win_rate: 0.4945, games: 1464 } })
    await expect(c.request('GET', '/v1/matchup?champion_id=157&vs=157&position=top')).rejects.toMatchObject({ status: 422 })
    c.stop()
  })

  it('token errado no hello = unauthorized (CA-05)', async () => {
    const { c, statuses } = client('errado')
    c.start()
    await vi.waitFor(() => expect(statuses).toContain('unauthorized'))
    c.stop()
  })

  it('reconecta depois que o daemon derruba o WS', async () => {
    const { c, statuses, welcomed } = client()
    c.start()
    await vi.waitFor(() => expect(welcomed()).toBe(1))
    d.closeClients(1011)
    await vi.waitFor(() => expect(statuses).toContain('connecting'))
    await vi.waitFor(() => expect(welcomed()).toBe(2), { timeout: 3000 })
    c.stop()
  })
})
