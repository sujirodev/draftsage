// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyEvent, daemon, features, setNotifier, status } from '../../src/state/store'
import { InvitesSection, lastInviteText } from '../../src/ui/settings/InvitesSection'
import { SettingsSection } from '../../src/ui/settings/SettingsSection'
import { resetStore } from '../helpers/reset'

const FRIENDS = [
  { puuid: 'puuid-b', name: 'Bruno#BR1', availability: 'chat', auto_accept: true },
  { puuid: 'puuid-a', name: 'Ana#BR1', availability: 'offline', auto_accept: false },
]

beforeEach(() => {
  resetStore()
  daemon.value = { rev: 1 }
})
afterEach(cleanup)

describe('InvitesSection (AJ-26)', () => {
  it('lista amigos com status e marca por puuid', async () => {
    const api = { request: vi.fn(async (m: string) => (m === 'GET' ? FRIENDS : {})) }
    render(<InvitesSection api={api} disabled={false} />)
    await waitFor(() => expect(screen.getByLabelText('Ana#BR1')).toBeTruthy())
    expect((screen.getByLabelText('Bruno#BR1') as HTMLInputElement).checked).toBe(true)
    expect(screen.getByText('online')).toBeTruthy()
    expect(screen.getByText(/Marque so amigos de confianca/)).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Ana#BR1'))
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/invites/friends/puuid-a', { auto_accept: true })
    await waitFor(() => expect((screen.getByLabelText('Ana#BR1') as HTMLInputElement).checked).toBe(true))
  })

  it('falha ao ler amigos mostra aviso', async () => {
    const api = { request: vi.fn(async () => Promise.reject(new Error('409'))) }
    render(<InvitesSection api={api} disabled={false} />)
    await waitFor(() => expect(screen.getByText(/Nao foi possivel ler a lista de amigos/)).toBeTruthy())
  })

  it('mostra a ultima decisao com o motivo', () => {
    expect(lastInviteText({ outcome: 'accepted', from_name: 'Ana#BR1' })).toBe('Ultimo convite: Ana#BR1, aceito automaticamente')
    expect(lastInviteText({ outcome: 'waiting', reason: 'phase', phase: 'ChampSelect' })).toBe(
      'Ultimo convite: um amigo, aguardando (fora do lobby, fase ChampSelect)',
    )
    expect(lastInviteText(null)).toBeNull()
  })

  it('automacao de convites abre o aviso de risco e mostra a secao', async () => {
    status.value = 'online'
    features.value = [{ id: 'auto_accept_invites', enabled: false, risk: 'automation' }]
    const api = { request: vi.fn(async (m: string) => (m === 'GET' ? [] : { id: 'auto_accept_invites', enabled: true })) }
    render(<SettingsSection api={api} />)
    expect(screen.getByText('Convites')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Aceitar convites de amigos marcados'))
    expect(screen.getByRole('alertdialog')).toBeTruthy()
  })

  it('aceite do convite nao gera toast generico (o daemon manda o toast com o nome)', () => {
    const notify = vi.fn()
    setNotifier(notify)
    applyEvent({ type: 'action.executed', rev: 2, data: { kind: 'invite_accept' } } as never)
    expect(notify).not.toHaveBeenCalled()
    applyEvent({ type: 'toast', rev: 2, data: { level: 'info', message: 'Convite de Ana#BR1 aceito automaticamente.' } } as never)
    expect(notify).toHaveBeenCalledWith('info', 'Convite de Ana#BR1 aceito automaticamente.')
  })
})
