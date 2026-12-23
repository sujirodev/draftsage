// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { cleanup, fireEvent, render, screen } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { applyEvent, pushToast, setNotifier, TOAST_MS, toasts } from '../../src/state/store'
import { ToastStack } from '../../src/ui/toast/ToastStack'
import { env } from '../helpers/fake-ws'
import { resetStore } from '../helpers/reset'

beforeEach(() => {
  resetStore()
  vi.useFakeTimers()
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

describe('ToastStack', () => {
  it('info some sozinho; erro fica ate fechar', async () => {
    render(<ToastStack />)
    pushToast('info', 'Conexao com o client restabelecida.')
    pushToast('error', 'Partida pendente: o client esta em Reconectar.')
    await vi.advanceTimersByTimeAsync(0)
    expect(screen.getByText('Conexao com o client restabelecida.')).toBeTruthy()
    expect(screen.getByRole('alert').textContent).toContain('Partida pendente')

    await vi.advanceTimersByTimeAsync(TOAST_MS + 10)
    expect(screen.queryByText('Conexao com o client restabelecida.')).toBeNull()
    expect(screen.getByText('Partida pendente: o client esta em Reconectar.')).toBeTruthy()

    fireEvent.click(screen.getByLabelText('Fechar aviso'))
    await vi.advanceTimersByTimeAsync(0)
    expect(screen.queryByText(/Partida pendente/)).toBeNull()
    expect(toasts.value).toEqual([])
  })

  it('envelope toast do daemon vira item na pilha, sem duplicar mensagem igual', async () => {
    setNotifier(pushToast)
    render(<ToastStack />)
    const data = { level: 'error', message: 'Runas: Sem espaco para pagina de runas.' }
    applyEvent(env('toast', 1, 1, data) as never)
    applyEvent(env('toast', 2, 1, data) as never)
    await vi.advanceTimersByTimeAsync(0)
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    expect(toasts.value[0]?.level).toBe('error')
  })
})
