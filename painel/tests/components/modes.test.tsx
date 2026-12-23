// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// AJ-25: modo de jogo no painel, cards por modo, card da Arena e toggles por modo.
import { cleanup, fireEvent, render, screen } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { arena, daemon, features, gameData, gameMode, lcuPhase } from '../../src/state/store'
import { ArenaCard } from '../../src/ui/champ-select/ArenaCard'
import { ModesSection } from '../../src/ui/settings/ModesSection'
import { FloatingPanel } from '../../src/ui/status/FloatingPanel'
import { resetStore } from '../helpers/reset'

const host = { storage: { get: () => undefined, set: () => {}, remove: () => {} }, lcuFetch: async () => null }
const ARENA = {
  status: 'ready',
  champ_select_id: 'cs-a',
  my_champion_id: 111,
  partners: [
    { cell_id: 4, champion_id: 51, state: 'picked' },
    { cell_id: 5, champion_id: 901, state: 'hover' },
  ],
  partner_champion_id: 51,
  duos_for_me: [],
  duos_for_partner: [{ champion_id: 81, win_rate: 0.5793, games: 164 }],
  augments: [{ augment_id: 18, slot: 1, win_rate: 0.5816, games: 3064 }],
  items: { start: [223111], core: [223084], prismatic: [], situational: [] },
  source: 'lolalytics',
}

beforeEach(() => {
  resetStore()
  gameData.value = {
    champions: { 111: 'Nautilus', 51: 'Caitlyn', 901: 'Smolder', 81: 'Ezreal', 25: 'Morgana' },
    spells: {},
    perks: {},
    items: { 223111: 'Botas de Mercurio', 223084: 'Coracao de Aco' },
  }
  lcuPhase.value = 'ChampSelect'
})
afterEach(cleanup)

describe('modo de jogo (AJ-25)', () => {
  it('modo vem da champ select e, fora dela, da fatia mode', () => {
    daemon.value = { rev: 1, mode: { mode: 'aram' } }
    expect(gameMode.value).toBe('aram')
    daemon.value = { rev: 2, mode: { mode: 'aram' }, champ_select: { id: 'x', mode: 'arena' } }
    expect(gameMode.value).toBe('arena')
    daemon.value = { rev: 3, mode: { mode: null } }
    expect(gameMode.value).toBeNull()
  })

  it('na champ select sem modo (custom) vale o Rift, nao o modo antigo do gameflow', () => {
    // Revisao do lote 1: o daemon trata champ_select.mode null como Summoner's Rift.
    daemon.value = { rev: 1, mode: { mode: 'arena' }, champ_select: { id: 'c', mode: null } }
    expect(gameMode.value).toBeNull()
  })

  it('Arena: mostra o card da Arena e esconde matchup e build', () => {
    daemon.value = {
      rev: 1,
      gameflow: { phase: 'ChampSelect' },
      champ_select: { id: 'cs-a', mode: 'arena' },
      matchup: { status: 'unsupported_queue', champ_select_id: 'cs-a' },
      arena: ARENA,
    }
    render(<FloatingPanel api={{ request: vi.fn() }} host={host} notify={vi.fn()} />)
    expect(screen.getByText(/Arena \(trios, sem rotas\)/)).toBeTruthy()
    expect(screen.getByLabelText('Arena')).toBeTruthy()
    expect(screen.queryByLabelText('Matchup')).toBeNull()
    expect(screen.queryByLabelText('Build')).toBeNull()
  })

  it('ARAM: build de ARAM sem matchup; import manda o modo', async () => {
    const api = { request: vi.fn(async () => ({ results: [] })) }
    daemon.value = {
      rev: 1,
      gameflow: { phase: 'ChampSelect' },
      champ_select: { id: 'cs-r', mode: 'aram' },
      builds: { current: { champion_id: 25, position: null, mode: 'aram', spells: [4, 32] }, status: 'ready' },
    }
    render(<FloatingPanel api={api} host={host} notify={vi.fn()} />)
    expect(screen.getByText('Build de ARAM: Morgana')).toBeTruthy()
    expect(screen.queryByLabelText('Matchup')).toBeNull()
    fireEvent.click(screen.getByText('Importar'))
    await vi.waitFor(() => expect(api.request).toHaveBeenCalled())
    const body = (api.request.mock.calls[0] as unknown[])[2] as Record<string, unknown>
    expect(body.mode).toBe('aram')
  })

  it('card da Arena: trio, duplas, augments e itens', () => {
    daemon.value = { rev: 1, champ_select: { id: 'cs-a', mode: 'arena' }, arena: ARENA }
    expect(arena.value).not.toBeNull()
    render(<ArenaCard />)
    expect(screen.getByText('Caitlyn (travado), Smolder (hover)')).toBeTruthy()
    expect(screen.getByText('Ezreal')).toBeTruthy()
    expect(screen.getByText(/57,9% de top 3/)).toBeTruthy()
    expect(screen.getByText('Botas de Mercurio')).toBeTruthy()
  })

  it('toggles por modo: caixa desabilitada fora da matriz e PATCH no modo', async () => {
    const api = { request: vi.fn(async () => []) }
    features.value = [
      {
        id: 'runes',
        enabled: true,
        modes: {
          rift: { supported: true, enabled: true },
          aram: { supported: true, enabled: true },
          arena: { supported: false, enabled: false },
          outro: { supported: false, enabled: false },
        },
      },
      { id: 'auto_accept_invites', enabled: false, modes: null },
    ]
    render(<ModesSection api={api} />)
    const arenaBox = screen.getByLabelText('Importar runas: Arena') as HTMLInputElement
    expect(arenaBox.disabled).toBe(true)
    expect(screen.queryByText(/convite/i)).toBeNull()
    fireEvent.click(screen.getByLabelText('Importar runas: ARAM'))
    await vi.waitFor(() =>
      expect(api.request).toHaveBeenCalledWith('PATCH', '/v1/config', { modes: { aram: { runes: false } } }),
    )
  })
})
