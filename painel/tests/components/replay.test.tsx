// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { daemon, lcuPhase, phase, replay } from '../../src/state/store'
import { FloatingPanel } from '../../src/ui/status/FloatingPanel'
import { clock, ReplayBadge } from '../../src/ui/status/ReplayBadge'
import { resetStore } from '../helpers/reset'

const REPLAY = { active: true, scenario: '01-solo-troca-rota-thresh', status: 'playing', t_ms: 754_900, duration_ms: 2_220_871, speed: 2 }

function host() {
  const data = new Map<string, unknown>()
  return {
    storage: {
      get: (k: string) => data.get(k),
      set: (k: string, v: unknown) => void data.set(k, v),
      remove: (k: string) => void data.delete(k),
    },
    lcuFetch: vi.fn(async () => null),
  }
}

beforeEach(resetStore)
afterEach(cleanup)

describe('modo replay (AJ-05)', () => {
  it('fase vem so do daemon em replay, mesmo com fase da LCU real', () => {
    lcuPhase.value = 'None'
    daemon.value = { rev: 1, gameflow: { phase: 'ChampSelect' } }
    expect(phase.value).toBe('None')
    daemon.value = { rev: 2, gameflow: { phase: 'ChampSelect' }, replay: REPLAY }
    expect(replay.value?.scenario).toBe('01-solo-troca-rota-thresh')
    expect(phase.value).toBe('ChampSelect')
  })

  it('fatia replay fora do contrato e ignorada', () => {
    daemon.value = { rev: 1, replay: { active: true, status: 'x' } }
    expect(replay.value).toBeNull()
  })

  it('selo mostra cenario e t=mm:ss; pausar chama a rota de dev', async () => {
    daemon.value = { rev: 1, replay: REPLAY }
    const api = { request: vi.fn(async () => ({})) }
    render(<ReplayBadge api={api} notify={vi.fn()} />)
    expect(screen.getByText('REPLAY 01-solo-troca-rota-thresh t=12:34')).toBeTruthy()
    fireEvent.click(screen.getByText('Pausar'))
    expect(api.request).toHaveBeenCalledWith('POST', '/v1/dev/replay/pause')
    await waitFor(() => expect((screen.getByText('Reiniciar') as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(screen.getByText('Reiniciar'))
    await waitFor(() => expect(api.request).toHaveBeenCalledWith('POST', '/v1/dev/replay/restart'))
  })

  it('pausado mostra Continuar; falha vira toast de erro', async () => {
    daemon.value = { rev: 1, replay: { ...REPLAY, status: 'paused' } }
    const api = { request: vi.fn(async () => Promise.reject(new Error('x'))) }
    const notify = vi.fn()
    render(<ReplayBadge api={api} notify={notify} />)
    expect(screen.queryByText('Pausar')).toBeNull()
    fireEvent.click(screen.getByText('Continuar'))
    expect(api.request).toHaveBeenCalledWith('POST', '/v1/dev/replay/resume')
    await waitFor(() => expect(notify).toHaveBeenCalledWith('error', 'Falha no controle do replay.'))
  })

  it('fora do replay o selo nao aparece', () => {
    daemon.value = { rev: 1 }
    render(<ReplayBadge api={{ request: vi.fn() }} notify={vi.fn()} />)
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('painel flutuante mostra o selo e continua visivel em partida no replay', () => {
    daemon.value = { rev: 1, gameflow: { phase: 'InProgress' }, replay: { ...REPLAY, t_ms: 61_000 } }
    render(<FloatingPanel api={{ request: vi.fn(async () => ({})) }} host={host()} notify={vi.fn()} />)
    expect(screen.getByText('REPLAY 01-solo-troca-rota-thresh t=01:01')).toBeTruthy()
  })

  it('clock formata minutos acima de uma hora', () => {
    expect(clock(0)).toBe('00:00')
    expect(clock(3_725_000)).toBe('62:05')
  })
})
