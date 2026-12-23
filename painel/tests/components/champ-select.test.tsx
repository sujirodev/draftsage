// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { cleanup, fireEvent, render, screen } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { daemon, gameData } from '../../src/state/store'
import { BuildPanel } from '../../src/ui/champ-select/BuildPanel'
import { SuggestionsPanel } from '../../src/ui/champ-select/SuggestionsPanel'
import { resetStore } from '../helpers/reset'

beforeEach(() => {
  resetStore()
  gameData.value = { champions: { 103: 'Ahri', 7: 'LeBlanc' }, spells: { 4: 'Flash', 14: 'Incendiar' }, perks: {}, items: {} }
  daemon.value = {
    rev: 1,
    champ_select: { id: 'cs-1' },
    suggestions: {
      for_action_id: 7,
      action_type: 'pick',
      champ_select_id: 'cs-1',
      items: [
        { champion_id: 103, reason: 'counter', source: 'ranker' },
        { champion_id: 7, reason: 'meta', source: 'advisor' },
      ],
    },
    builds: {
      current: { champion_id: 103, position: 'middle', spells: [4, 14], source: 'opgg_mcp', patch: '16.24', stats: { games: 4210, win_rate: 0.531 } },
      status: 'ready',
    },
  }
})
afterEach(cleanup)

describe('SuggestionsPanel', () => {
  it('lista desatualizada do advisor fica na tela marcada (AJ-04)', () => {
    const cur = daemon.value!
    daemon.value = { ...cur, suggestions: { ...cur.suggestions!, stale: true } }
    const { container } = render(<SuggestionsPanel api={{ request: vi.fn() }} notify={vi.fn()} />)
    expect(screen.getByText(/podem estar desatualizadas/)).toBeTruthy()
    expect(container.querySelector('ul.list.stale')).toBeTruthy()
    expect([...container.querySelectorAll('strong')].map((e) => e.textContent)).toEqual(['Ahri', 'LeBlanc'])
  })

  it('lista atual nao mostra o selo de desatualizada (AJ-04)', () => {
    const { container } = render(<SuggestionsPanel api={{ request: vi.fn() }} notify={vi.fn()} />)
    expect(screen.queryByText(/podem estar desatualizadas/)).toBeNull()
    expect(container.querySelector('ul.stale')).toBeNull()
  })

  it('clique faz hover com champion_id e action_id, nunca lock (CA-07)', async () => {
    const api = { request: vi.fn(async () => ({ status: 'hovered' })) }
    const notify = vi.fn()
    render(<SuggestionsPanel api={api} notify={notify} />)
    expect(screen.getByText('(ia)')).toBeTruthy()
    fireEvent.click(screen.getByText('Ahri'))
    expect(api.request).toHaveBeenCalledWith('POST', '/v1/actions/hover', { champion_id: 103, action_id: 7, champ_select_id: 'cs-1' })
    const body = (api.request.mock.calls[0] as unknown[])[2] as Record<string, unknown>
    expect(body).not.toHaveProperty('completed')
    await vi.waitFor(() => expect(notify).toHaveBeenCalledWith('success', 'Hover enviado: Ahri'))
  })
})

describe('BuildPanel', () => {
  it('mostra a build e Importar envia POST /v1/builds/apply (CA-08)', async () => {
    const api = { request: vi.fn(async () => ({ results: [{ part: 'runes', status: 'applied' }] })) }
    const notify = vi.fn()
    render(<BuildPanel api={api} notify={notify} />)
    expect(screen.getByText('Flash + Incendiar')).toBeTruthy()
    fireEvent.click(screen.getByText('Importar'))
    expect(api.request).toHaveBeenCalledWith('POST', '/v1/builds/apply', { champion_id: 103, position: 'middle', parts: ['runes', 'spells', 'items'] })
    await vi.waitFor(() => expect(notify).toHaveBeenCalledWith('success', 'Build importada (runes: applied)'))
  })
})
