// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../src/bridge/client'
import { daemon, features, status } from '../../src/state/store'
import { ClaudeSection } from '../../src/ui/settings/ClaudeSection'
import { resetStore } from '../helpers/reset'

beforeEach(() => {
  resetStore()
  status.value = 'online'
  features.value = [{ id: 'advisor', enabled: false, risk: 'low' }]
  daemon.value = {
    rev: 1,
    advisor: { key: 'missing', backend: 'claude_cli', backend_setting: 'auto', cli_available: true, cli_model: 'haiku' },
  }
})
afterEach(cleanup)

describe('ClaudeSection', () => {
  it('mostra backend efetivo e status sem a chave (CA-18)', () => {
    render(<ClaudeSection api={{ request: vi.fn() }} />)
    expect(screen.getByText(/Em uso: Claude Code CLI \| CLI encontrado \| sem chave/)).toBeTruthy()
    expect(screen.queryByText('Remover')).toBeNull()
  })

  it('liga o advisor pela feature', () => {
    const api = { request: vi.fn(async () => ({ id: 'advisor', enabled: true })) }
    render(<ClaudeSection api={api} />)
    fireEvent.click(screen.getByLabelText('Advisor Claude'))
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/features/advisor', { enabled: true }, 5000)
  })

  it('troca backend e modelo via PATCH /v1/config', () => {
    const api = { request: vi.fn(async () => ({})) }
    render(<ClaudeSection api={api} />)
    fireEvent.change(screen.getByLabelText('Backend'), { target: { value: 'api' } })
    expect(api.request).toHaveBeenCalledWith('PATCH', '/v1/config', { advisor: { backend: 'api' } })
  })

  it('salva a chave e limpa o campo', async () => {
    const api = { request: vi.fn(async () => ({ stored: true })) }
    render(<ClaudeSection api={api} />)
    const input = screen.getByLabelText('Chave de API da Anthropic') as HTMLInputElement
    expect(input.type).toBe('password')
    fireEvent.input(input, { target: { value: 'sk-ant-teste-123' } })
    fireEvent.click(screen.getByText('Salvar'))
    await waitFor(() => expect(screen.getByText('Chave salva.')).toBeTruthy())
    expect(api.request).toHaveBeenCalledWith('PUT', '/v1/secrets/anthropic', { api_key: 'sk-ant-teste-123' })
    expect(input.value).toBe('')
  })

  it('Testar mostra backend, modelo e latencia (AJ-13)', async () => {
    const api = { request: vi.fn(async () => ({ ok: true, backend: 'claude_cli', model: 'haiku', latency_ms: 3600 })) }
    render(<ClaudeSection api={api} />)
    fireEvent.click(screen.getByText('Testar'))
    await waitFor(() => expect(screen.getByText('Respondeu via Claude Code CLI, modelo haiku, em 3600 ms.')).toBeTruthy())
    expect(api.request).toHaveBeenCalledWith('POST', '/v1/advisor/test', undefined, 35000)
  })

  it('Testar fica desabilitado e mostra espera enquanto a chamada corre (AJ-13)', async () => {
    let done: (v: unknown) => void = () => {}
    const api = { request: vi.fn(() => new Promise((r) => (done = r))) }
    render(<ClaudeSection api={api} />)
    fireEvent.click(screen.getByText('Testar'))
    const btn = (await screen.findByText('Testando...')) as HTMLButtonElement
    expect(btn.disabled).toBe(true)
    expect(screen.getByRole('status').textContent).toMatch(/Aguardando o Claude/)
    done({ ok: true, backend: 'api', model: 'claude-haiku', latency_ms: 900 })
    await waitFor(() => expect(screen.getByText('Respondeu via chave de API, modelo claude-haiku, em 900 ms.')).toBeTruthy())
    expect((screen.getByText('Testar') as HTMLButtonElement).disabled).toBe(false)
  })

  it('Testar mostra erro claro do daemon', async () => {
    const err = new ApiError(503, 'advisor_unavailable', 'Sem backend do Claude: sem chave e sem Claude Code CLI.')
    const api = { request: vi.fn(async () => Promise.reject(err)) }
    render(<ClaudeSection api={api} />)
    fireEvent.click(screen.getByText('Testar'))
    await waitFor(() => expect(screen.getByText('Teste falhou: Sem backend do Claude: sem chave e sem Claude Code CLI.')).toBeTruthy())
  })
})
