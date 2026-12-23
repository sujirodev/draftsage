// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { act, cleanup, fireEvent, render, screen } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
// @ts-expect-error modulo JS de dev sem tipos
import { MATCHUP } from '../../dev/mock-daemon.mjs'
import type { ItemPick } from '../../src/bridge/schema'
import { applyEvent, daemon, gameData, invalidCount, matchup, status } from '../../src/state/store'
import { buyOrder, MatchupCard } from '../../src/ui/matchup/MatchupCard'
import { env } from '../helpers/fake-ws'
import { resetStore } from '../helpers/reset'

const ITEMS = { 3153: 'Lamina do Rei Destruido', 3006: 'Grevas do Berserker', 6673: 'Arco-escudo Imortal', 3031: 'Gume do Infinito', 6333: 'Danca da Morte', 3026: 'Anjo Guardiao', 1086: 'Lamina de Doran', 2003: 'Pocao de Vida', 3036: 'Lembrancas do Lorde Dominik' }

function setMatchup(m: Record<string, unknown>) {
  daemon.value = { rev: 1, champ_select: { id: 'mock-cs-1' }, matchup: m }
}

beforeEach(() => {
  resetStore()
  gameData.value = {
    champions: { 157: 'Yasuo', 82: 'Mordekaiser', 64: 'Lee Sin', 103: 'Ahri' },
    spells: {},
    perks: { 8008: 'Ritmo Letal', 8000: 'Precisao', 8400: 'Determinacao', 9101: 'Absorver Vida' },
    items: ITEMS,
  }
  setMatchup(structuredClone(MATCHUP))
})
afterEach(cleanup)

function api(res: unknown = { results: [{ part: 'runes', status: 'applied' }] }) {
  return { request: vi.fn(async () => res) }
}

describe('MatchupCard (CA-M14)', () => {
  it('mostra oponente, resumo, runas com basis e arsenal com a bota na posicao 2', () => {
    const { container } = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(screen.getByText('Sua rota')).toBeTruthy()
    expect((screen.getByLabelText('Escolha sua rota') as HTMLSelectElement).value).toBe('top')
    const primary = container.querySelector('.mu-primary')!
    expect(primary.textContent).toContain('Mordekaiser')
    expect(primary.textContent).toContain('97,8%')
    expect((primary.querySelector('.mu-fill') as HTMLElement).style.width).toBe('98%')
    expect(container.textContent).toContain('Yasuo vs Mordekaiser: 49,5% em 1.464 partidas')
    expect(container.textContent).toContain('Fonte: Lolalytics, Esmeralda+, 16.24')

    const cards = [...container.querySelectorAll('.mu-card')]
    expect(cards.map((c) => c.getAttribute('data-option'))).toEqual(['lolalytics:pick', 'lolalytics:win', 'opgg_mcp:0', 'opgg_mcp:1'])
    expect(cards[0]!.querySelector('.tag')!.textContent).toBe('keystone')
    expect(cards[0]!.querySelector('.tag')!.getAttribute('title')).toBe('WR da keystone neste confronto')
    expect(cards[2]!.querySelector('.tag')!.textContent).toBe('pagina')
    expect(cards[2]!.textContent).toContain('43,2% em 241 partidas')
    expect(cards[0]!.getAttribute('title')).toContain('Absorver Vida: 47,4% em 910 partidas')

    const items = [...container.querySelectorAll('.mu-items > li')]
    expect(items.map((li) => Number(li.getAttribute('data-item')))).toEqual([3153, 3006, 6673, 3031, 6333, 3026])
    expect(items[1]!.textContent).toContain('botas')
    expect(items[1]!.textContent).toContain('49,6% em 1.345 partidas')
    expect(items[5]!.className).toBe('dim')
    expect(container.querySelector('.mu-start')!.textContent).toContain('Lamina de Doran, Pocao de Vida, Pocao de Vida')
  })

  it('Aplicar runas envia o corpo da spec 4.3', async () => {
    const a = api()
    const notify = vi.fn()
    const { container } = render(<MatchupCard api={a} notify={notify} />)
    const card = container.querySelector('[data-option="opgg_mcp:0"]')!
    fireEvent.click(card.querySelector('button')!)
    expect(a.request).toHaveBeenCalledWith('POST', '/v1/matchup/apply', {
      champion_id: 157,
      vs: 82,
      position: 'top',
      parts: ['runes'],
      rune_option_id: 'opgg_mcp:0',
    })
    await vi.waitFor(() => expect(notify).toHaveBeenCalledWith('success', 'Matchup aplicado (runes: applied)'))
  })

  it('Aplicar como item set envia parts items e avisa recusa', async () => {
    const a = api({ results: [{ part: 'items', status: 'rejected', reason: 'feature_disabled' }] })
    const notify = vi.fn()
    render(<MatchupCard api={a} notify={notify} />)
    fireEvent.click(screen.getByText('Aplicar como item set'))
    expect(a.request).toHaveBeenCalledWith('POST', '/v1/matchup/apply', { champion_id: 157, vs: 82, position: 'top', parts: ['items'] })
    await vi.waitFor(() => expect(notify).toHaveBeenCalledWith('warn', 'Matchup aplicado (items: feature_disabled)'))
  })

  it('clique no oponente fixa e clique no fixado solta', () => {
    const a = api()
    render(<MatchupCard api={a} notify={vi.fn()} />)
    fireEvent.click(screen.getByText('Lee Sin'))
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: 64 })
    cleanup()
    setMatchup({ ...structuredClone(MATCHUP), primary_opponent: { champion_id: 64, p_lane: 0, pinned: true }, pin: { champion_id: 64 } })
    render(<MatchupCard api={a} notify={vi.fn()} />)
    expect(screen.getByText('fixado')).toBeTruthy()
    fireEvent.click(screen.getByText('Lee Sin'))
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: null })
  })

  it('sem rota: seletor de rota, pin com position e apply com a rota escolhida', async () => {
    const a = api()
    setMatchup({
      status: 'no_position',
      champ_select_id: 'mock-cs-1',
      my_position: null,
      my_champion_id: 157,
      opponents: [{ champion_id: 82, state: 'picked', p_lane: null }],
      primary_opponent: null,
      pin: null,
    })
    const { container } = render(<MatchupCard api={a} notify={vi.fn()} />)
    expect(container.textContent).toContain('Sem rota definida')
    expect(container.querySelector('.mu-bar')).toBeNull()
    expect(screen.queryByText('Aplicar como item set')).toBeNull()
    fireEvent.change(screen.getByLabelText('Escolha sua rota'), { target: { value: 'middle' } })
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: null, position: 'middle' })
    fireEvent.click(screen.getByText('Mordekaiser'))
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: 82, position: 'middle' })

    cleanup()
    setMatchup({ ...structuredClone(MATCHUP), status: 'ready', my_position: null, pin: { champion_id: 82, position: 'middle' }, primary_opponent: { champion_id: 82, p_lane: null, pinned: true } })
    render(<MatchupCard api={a} notify={vi.fn()} />)
    fireEvent.click(screen.getByText('Aplicar como item set'))
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/apply', { champion_id: 157, vs: 82, position: 'middle', parts: ['items'] })
  })

  it('rota inferida pelo daemon: seletor com a rota atual, troca manda position e o pin atual', () => {
    const a = api()
    setMatchup({ ...structuredClone(MATCHUP), my_position: 'middle', position_source: 'inferred', pin: { champion_id: 82, position: null } })
    const { container } = render(<MatchupCard api={a} notify={vi.fn()} />)
    expect(container.textContent).toContain('Rota estimada pelo seu campeao')
    const select = screen.getByLabelText('Escolha sua rota') as HTMLSelectElement
    expect(select.value).toBe('middle')
    fireEvent.change(select, { target: { value: 'top' } })
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: 82, position: 'top' })
    fireEvent.click(screen.getByText('Lee Sin'))
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: 64, position: 'top' })
  })

  it('rota da LCU tambem pode ser trocada no seletor (sala custom)', () => {
    const a = api()
    render(<MatchupCard api={a} notify={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Escolha sua rota'), { target: { value: 'middle' } })
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: null, position: 'middle' })
  })

  it('origem da rota: fila, manual e manual ignorada em fila com rota atribuida (AJ-08)', () => {
    setMatchup({ ...structuredClone(MATCHUP), my_position: 'top', position_source: 'assigned' })
    const first = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(first.container.textContent).toContain('Rota da fila')
    first.unmount()
    setMatchup({ ...structuredClone(MATCHUP), my_position: 'middle', position_source: 'manual' })
    const second = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(second.container.textContent).toContain('Rota escolhida por voce')
    second.unmount()
    setMatchup({ ...structuredClone(MATCHUP), my_position: 'top', position_source: 'assigned', manual_ignored: true })
    const { container } = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(container.textContent).toContain('A rota escolhida no seletor foi ignorada')
    expect(container.textContent).not.toContain('Rota da fila')
  })

  it('waiting_champion pede para escolher o campeao', () => {
    setMatchup({ ...structuredClone(MATCHUP), status: 'waiting_champion', my_champion_id: null, runes_options: [], arsenal: null })
    const { container } = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(container.textContent).toContain('Escolha seu campeao para ver o confronto.')
  })

  it('incerto mostra a chance de o oponente nao ter aparecido e nao mostra runas', () => {
    setMatchup({
      status: 'uncertain',
      champ_select_id: 'mock-cs-1',
      my_position: 'top',
      my_champion_id: 157,
      opponents: [
        { champion_id: 157, state: 'picked', p_lane: 0.223 },
        { champion_id: 64, state: 'picked', p_lane: 0.008 },
      ],
      p_unknown: 0.769,
      primary_opponent: null,
    })
    const { container } = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(container.textContent).toContain('Oponente ainda nao apareceu (76,9%)')
    expect(container.textContent).toContain('22,3%')
    expect(container.querySelector('.mu-card')).toBeNull()
  })

  it('build geral, fonte reserva e amostra pequena', () => {
    setMatchup({ ...structuredClone(MATCHUP), scope: 'general', source: 'opgg_mcp', low_sample: true })
    const { container } = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(container.textContent).toContain('Sem dados do confronto; mostrando build geral.')
    expect(container.textContent).toContain('Amostra pequena')
    cleanup()
    setMatchup({ ...structuredClone(MATCHUP), source: 'opgg_mcp' })
    const r = render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect(r.container.textContent).toContain('Fonte: OP.GG, Esmeralda+, 16.24 (fonte reserva)')
  })

  it('offline desabilita os botoes', () => {
    status.value = 'offline'
    render(<MatchupCard api={api()} notify={vi.fn()} />)
    expect((screen.getByText('Aplicar como item set') as HTMLButtonElement).disabled).toBe(true)
  })
})

describe('store matchup', () => {
  it('ignora fatia de outra champ select, idle e fora do contrato', () => {
    expect(matchup.value?.status).toBe('ready')
    daemon.value = { rev: 1, champ_select: { id: 'outra' }, matchup: MATCHUP }
    expect(matchup.value).toBeNull()
    daemon.value = { rev: 1, champ_select: { id: 'mock-cs-1' }, matchup: { status: 'idle' } }
    expect(matchup.value).toBeNull()
    applyEvent(env('state.patch', 1, 2, { slice: 'matchup', value: { status: 'ready', opponents: 'x' } }) as never)
    expect(invalidCount.value).toBe(1)
    applyEvent(env('state.patch', 2, 3, { slice: 'matchup', value: MATCHUP }) as never)
    expect(matchup.value?.primary_opponent?.champion_id).toBe(82)
  })

  it('buyOrder poe a bota no slot e no fim sem slot', () => {
    const core = [{ item_id: 2, slot: 2 }, { item_id: 1, slot: 1 }] as ItemPick[]
    expect(buyOrder(core, { item_id: 9, slot: 1 }).map((x) => x.pick.item_id)).toEqual([9, 1, 2])
    expect(buyOrder(core, { item_id: 9 }).map((x) => x.pick.item_id)).toEqual([1, 2, 9])
    expect(buyOrder(core, null).map((x) => x.pick.item_id)).toEqual([1, 2])
  })
})

describe('MatchupCard entre champ selects', () => {
  it('rota escolhida numa champ select nao vaza para a seguinte', () => {
    const a = api()
    const noPos = (cs: string) => ({
      status: 'no_position',
      champ_select_id: cs,
      my_position: null,
      my_champion_id: 157,
      opponents: [{ champion_id: 82, state: 'picked', p_lane: null }],
      primary_opponent: null,
      pin: null,
    })
    setMatchup(noPos('mock-cs-1'))
    render(<MatchupCard api={a} notify={vi.fn()} />)
    fireEvent.change(screen.getByLabelText('Escolha sua rota'), { target: { value: 'middle' } })
    act(() => {
      daemon.value = { rev: 2, champ_select: { id: 'mock-cs-2' }, matchup: noPos('mock-cs-2') }
    })
    expect((screen.getByLabelText('Escolha sua rota') as HTMLSelectElement).value).toBe('')
    fireEvent.click(screen.getByText('Mordekaiser'))
    expect(a.request).toHaveBeenLastCalledWith('POST', '/v1/matchup/pin', { champion_id: 82 })
  })
})
