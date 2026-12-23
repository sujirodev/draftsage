// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  applyEvent,
  applyWelcome,
  build,
  daemon,
  features,
  invalidCount,
  lcuPhase,
  phase,
  setNotifier,
  suggestions,
  toggleFeature,
} from '../../src/state/store'
import { env, welcome } from '../helpers/fake-ws'
import { resetStore } from '../helpers/reset'

beforeEach(resetStore)

const sugg = { for_action_id: 1, action_type: 'pick', champ_select_id: 'cs-1', items: [{ champion_id: 103, reason: 'x', source: 'ranker' }] }

describe('store', () => {
  it('welcome aplica snapshot e features', () => {
    applyWelcome(welcome(5) as never)
    expect(daemon.value?.rev).toBe(5)
    expect(features.value).toEqual([{ id: 'runes', enabled: true }])
    expect(phase.value).toBe('None')
  })

  it('fase da LCU tem prioridade sobre a do daemon', () => {
    applyWelcome(welcome(1) as never)
    lcuPhase.value = 'ChampSelect'
    expect(phase.value).toBe('ChampSelect')
  })

  it('state.patch troca a fatia e mescla features', () => {
    applyWelcome(welcome(1) as never)
    applyEvent(env('state.patch', 1, 2, { slice: 'gameflow', value: { phase: 'Lobby' } }) as never)
    expect(phase.value).toBe('Lobby')
    applyEvent(
      env('state.patch', 2, 3, {
        slice: 'features',
        value: [
          { id: 'runes', enabled: false },
          { id: 'auto_accept', enabled: false, risk: 'automation' },
        ],
      }) as never,
    )
    expect(features.value.map((f) => [f.id, f.enabled])).toEqual([
      ['runes', false],
      ['auto_accept', false],
    ])
  })

  it('sugestoes de outra sessao ficam escondidas', () => {
    applyWelcome(welcome(1, { champ_select: { id: 'cs-1' }, suggestions: sugg }) as never)
    expect(suggestions.value?.items).toHaveLength(1)
    applyEvent(env('state.patch', 1, 2, { slice: 'champ_select', value: { id: 'cs-2' } }) as never)
    expect(suggestions.value).toBeNull()
  })

  it('suggestion.updated e builds', () => {
    applyWelcome(welcome(1) as never)
    applyEvent(env('suggestion.updated', 1, 2, sugg) as never)
    expect(suggestions.value?.items[0]?.champion_id).toBe(103)
    applyEvent(env('state.patch', 2, 3, { slice: 'builds', value: { current: { champion_id: 103 }, status: 'ready' } }) as never)
    expect(build.value?.champion_id).toBe(103)
  })

  it('patch invalido e contado', () => {
    applyWelcome(welcome(1) as never)
    applyEvent(env('suggestion.updated', 1, 2, { items: 'x' }) as never)
    expect(invalidCount.value).toBe(1)
  })

  it('toast vira notificacao; action.rejected nao duplica (o daemon manda toast)', () => {
    const n = vi.fn()
    setNotifier(n)
    applyEvent(env('toast', 1, 1, { level: 'error', message: 'falhou' }) as never)
    applyEvent(env('toast', 2, 1, { level: 'warn', message: 'atencao' }) as never)
    applyEvent(env('toast', 3, 1, { level: 'info', message: 'voltou' }) as never)
    applyEvent(env('action.rejected', 4, 1, { message: 'nao e sua vez' }) as never)
    expect(n.mock.calls).toEqual([
      ['error', 'falhou'],
      ['warn', 'atencao'],
      ['info', 'voltou'],
    ])
  })

  it('toggle otimista envia PUT e aplica resposta', async () => {
    features.value = [{ id: 'runes', enabled: true }]
    const api = { request: vi.fn(async () => ({ id: 'runes', enabled: false })) }
    const p = toggleFeature(api, 'runes', false)
    expect(features.value[0]?.enabled).toBe(false)
    expect(await p).toBe(true)
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/features/runes', { enabled: false }, 5000)
  })

  it('automacao envia ack_risk e ack_text_version', async () => {
    features.value = [{ id: 'auto_accept', enabled: false }]
    const api = { request: vi.fn(async () => ({ id: 'auto_accept', enabled: true })) }
    await toggleFeature(api, 'auto_accept', true, true)
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/features/auto_accept', { enabled: true, ack_risk: true, ack_text_version: 1 }, 5000)
  })

  it('toggle recusado reverte e notifica erro (CA-10)', async () => {
    const n = vi.fn()
    setNotifier(n)
    features.value = [{ id: 'auto_ban', enabled: false, blocked_reason: null }]
    const api = { request: vi.fn(async () => Promise.reject(new Error('bloqueado'))) }
    expect(await toggleFeature(api, 'auto_ban', true, true)).toBe(false)
    expect(features.value[0]?.enabled).toBe(false)
    expect(n).toHaveBeenCalledWith('error', expect.stringContaining('bloqueado'))
  })
})
