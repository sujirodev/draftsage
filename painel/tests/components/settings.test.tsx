// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { cleanup, fireEvent, render, screen } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { daemon, features } from '../../src/state/store'
import { validateDelays } from '../../src/ui/settings/AcceptDelay'
import { SettingsSection } from '../../src/ui/settings/SettingsSection'
import { resetStore } from '../helpers/reset'

beforeEach(() => {
  resetStore()
  features.value = [
    { id: 'runes', enabled: true, risk: 'low' },
    { id: 'auto_accept', enabled: false, risk: 'automation' },
    { id: 'auto_lock', enabled: false, risk: 'automation', blocked_reason: 'region_kr' },
  ]
  daemon.value = { rev: 1, advisor: { key: 'missing' } }
})
afterEach(cleanup)

describe('SettingsSection', () => {
  it('mostra a ultima decisao do auto-accept (AJ-10)', () => {
    daemon.value = {
      rev: 1,
      auto_accept: { last: { episode: 1, outcome: 'skipped', reason: 'ready_check_over', delay_ms: 400, at: '2026-12-22T16:24:21+00:00' } },
    }
    render(<SettingsSection api={{ request: vi.fn(async () => ({})) }} />)
    expect(screen.getByText(/Ultimo ready-check: pulado: o ready-check acabou antes do atraso/)).toBeTruthy()
  })

  it('auto-accept aceito e agendado', () => {
    daemon.value = { rev: 1, auto_accept: { last: { episode: 2, outcome: 'scheduled', reason: null, delay_ms: 2500 } } }
    const { unmount } = render(<SettingsSection api={{ request: vi.fn(async () => ({})) }} />)
    expect(screen.getByText('Ultimo ready-check: aceitando em 2.5 s')).toBeTruthy()
    unmount()
    daemon.value = { rev: 1, auto_accept: { last: { episode: 2, outcome: 'accepted', reason: null, delay_ms: 2500 } } }
    render(<SettingsSection api={{ request: vi.fn(async () => ({})) }} />)
    expect(screen.getByText('Ultimo ready-check: aceito pelo draftsage')).toBeTruthy()
  })

  it('sem decisao do auto-accept nao mostra nada', () => {
    render(<SettingsSection api={{ request: vi.fn(async () => ({})) }} />)
    expect(screen.queryByText(/Ultimo ready-check/)).toBeNull()
  })

  it('toggle comum envia PUT direto', () => {
    const api = { request: vi.fn(async () => ({ id: 'runes', enabled: false })) }
    render(<SettingsSection api={api} />)
    fireEvent.click(screen.getByLabelText('Importar runas'))
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/features/runes', { enabled: false }, 5000)
  })

  it('auto_accept abre RiskDialog; Cancelar nao envia PUT (CA-09)', () => {
    const api = { request: vi.fn() }
    render(<SettingsSection api={api} />)
    fireEvent.click(screen.getByLabelText('Aceitar partida automaticamente'))
    expect(screen.getByRole('alertdialog')).toBeTruthy()
    expect(document.activeElement?.textContent).toBe('Cancelar')
    fireEvent.click(screen.getByText('Cancelar'))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(api.request).not.toHaveBeenCalledWith('PUT', expect.anything(), expect.anything(), expect.anything())
    expect(features.value.find((f) => f.id === 'auto_accept')?.enabled).toBe(false)
  })

  it('confirmar envia PUT com ack_risk e ack_text_version (CA-09)', () => {
    const api = { request: vi.fn(async () => ({ id: 'auto_accept', enabled: true })) }
    render(<SettingsSection api={api} />)
    fireEvent.click(screen.getByLabelText('Aceitar partida automaticamente'))
    fireEvent.click(screen.getByText('Entendo o risco, ligar'))
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/features/auto_accept', { enabled: true, ack_risk: true, ack_text_version: 1 }, 5000)
  })

  it('automacao bloqueada em KR fica desabilitada', () => {
    render(<SettingsSection api={{ request: vi.fn() }} />)
    expect((screen.getByLabelText('Travar campeao automaticamente') as HTMLInputElement).disabled).toBe(true)
    expect(screen.getByText('bloqueado na regiao KR')).toBeTruthy()
  })

  it('atraso do aceite carrega da config e salva em ms', async () => {
    const api = {
      request: vi.fn(async (method: string) =>
        method === 'GET' ? { features: { auto_accept_opts: { min_delay_ms: 1500, max_delay_ms: 4500 } } } : {},
      ),
    }
    render(<SettingsSection api={api} />)
    const min = (await screen.findByDisplayValue('1.5')) as HTMLInputElement
    expect((screen.getByLabelText('Atraso maximo (s)') as HTMLInputElement).value).toBe('4.5')
    fireEvent.input(min, { target: { value: '2' } })
    fireEvent.click(screen.getByText('Salvar atraso'))
    expect(api.request).toHaveBeenCalledWith('PATCH', '/v1/config', {
      features: { auto_accept_opts: { min_delay_ms: 2000, max_delay_ms: 4500 } },
    })
  })

  it('atraso invalido mostra erro e nao salva', async () => {
    const api = {
      request: vi.fn(async () => ({ features: { auto_accept_opts: { min_delay_ms: 1500, max_delay_ms: 4500 } } })),
    }
    render(<SettingsSection api={api} />)
    const min = await screen.findByDisplayValue('1.5')
    fireEvent.input(min, { target: { value: '6' } })
    expect(screen.getByText('O maximo precisa ser maior ou igual ao minimo.')).toBeTruthy()
    expect((screen.getByText('Salvar atraso') as HTMLButtonElement).disabled).toBe(true)
    expect(validateDelays('1', '11')).toBe('Os atrasos vao de 0 a 10 s.')
    expect(validateDelays('', '2')).toBe('Informe os dois atrasos em segundos.')
    expect(validateDelays('1,5', '3')).toBeNull()
  })

})
