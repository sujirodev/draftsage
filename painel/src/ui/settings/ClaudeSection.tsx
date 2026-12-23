// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useEffect, useRef, useState } from 'preact/hooks'
import { t } from '../../i18n/pt-BR'
import { type Api, daemon, features, status, toggleFeature } from '../../state/store'

const TEST_TIMEOUT_MS = 35000
const BACKENDS = ['auto', 'claude_cli', 'api'] as const
const CLI_MODELS = ['haiku', 'sonnet', 'opus'] as const

function errorText(e: unknown): string {
  return e instanceof Error && e.message ? e.message : t.claude.failed
}

// Advisor Claude: liga/desliga, backend (CLI do Claude Code ou chave de API), modelo do CLI,
// chave (so escrita; depois de salva o painel so mostra "configurada") e botao Testar.
export function ClaudeSection({ api }: { api: Api }) {
  const [keyInput, setKeyInput] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null)
  const resultRef = useRef<HTMLParagraphElement>(null)
  const online = status.value === 'online'
  const adv = daemon.value?.advisor
  const feature = features.value.find((f) => f.id === 'advisor')

  async function run(fn: () => Promise<string>) {
    setBusy(true)
    setMsg(null)
    try {
      setMsg(await fn())
    } catch (e) {
      setMsg(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const patch = (body: Record<string, string>) =>
    run(async () => {
      await api.request('PATCH', '/v1/config', { advisor: body })
      return t.claude.saved
    })

  const saveKey = () =>
    run(async () => {
      await api.request('PUT', '/v1/secrets/anthropic', { api_key: keyInput.trim() })
      setKeyInput('')
      return t.claude.keySaved
    })

  const removeKey = () =>
    run(async () => {
      await api.request('DELETE', '/v1/secrets/anthropic')
      return t.claude.keyRemoved
    })

  // AJ-13: o resultado fica logo abaixo do botao (o painel tem rolagem e a secao e a ultima).
  useEffect(() => {
    if (result || testing) resultRef.current?.scrollIntoView?.({ block: 'nearest' })
  }, [result, testing])

  async function test() {
    setTesting(true)
    setResult(null)
    try {
      const r = await api.request('POST', '/v1/advisor/test', undefined, TEST_TIMEOUT_MS)
      const text = t.claude.testOk
        .replace('{backend}', t.claude.backends[r?.backend] ?? String(r?.backend ?? t.claude.none))
        .replace('{model}', String(r?.model ?? '?'))
        .replace('{ms}', String(r?.latency_ms ?? '?'))
      setResult(r?.ok ? { ok: true, text } : { ok: false, text: `${t.claude.testInvalid} ${text}` })
    } catch (e) {
      setResult({ ok: false, text: `${t.claude.testFailed} ${errorText(e)}` })
    } finally {
      setTesting(false)
    }
  }

  const effective = adv?.backend ? (t.claude.backends[adv.backend] ?? adv.backend) : t.claude.none
  return (
    <section aria-label={t.claude.title}>
      <h3>{t.claude.title}</h3>
      {feature && (
        <div class="row">
          <label>
            <input
              type="checkbox"
              checked={feature.enabled}
              disabled={!online || (!!feature.blocked_reason && !feature.enabled)}
              onChange={(e) => void toggleFeature(api, 'advisor', (e.currentTarget as HTMLInputElement).checked)}
            />
            {t.features.advisor}
          </label>
        </div>
      )}
      <div class="row">
        <label>
          {t.claude.backend}{' '}
          <select
            aria-label={t.claude.backend}
            value={adv?.backend_setting ?? 'auto'}
            disabled={!online || busy}
            onChange={(e) => void patch({ backend: (e.currentTarget as HTMLSelectElement).value })}
          >
            {BACKENDS.map((b) => (
              <option value={b} key={b}>
                {t.claude.backendOptions[b]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div class="row">
        <label>
          {t.claude.cliModel}{' '}
          <select
            aria-label={t.claude.cliModel}
            value={adv?.cli_model ?? 'haiku'}
            disabled={!online || busy}
            onChange={(e) => void patch({ cli_model: (e.currentTarget as HTMLSelectElement).value })}
          >
            {CLI_MODELS.map((m) => (
              <option value={m} key={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p class="note">
        {t.claude.status}: {effective} | {adv?.cli_available ? t.claude.cliFound : t.claude.cliMissing} |{' '}
        {adv?.key === 'configured' ? t.claude.keyConfigured : t.claude.keyMissing}
      </p>
      <div class="row">
        <input
          type="password"
          aria-label={t.claude.keyLabel}
          placeholder={t.claude.keyPlaceholder}
          autocomplete="off"
          value={keyInput}
          disabled={!online || busy}
          onInput={(e) => setKeyInput((e.currentTarget as HTMLInputElement).value)}
        />
        <button type="button" class="btn" disabled={!online || busy || keyInput.trim().length < 10} onClick={() => void saveKey()}>
          {t.claude.save}
        </button>
        {adv?.key === 'configured' && (
          <button type="button" class="btn" disabled={!online || busy} onClick={() => void removeKey()}>
            {t.claude.remove}
          </button>
        )}
      </div>
      <div class="row">
        <button type="button" class="btn primary" disabled={!online || busy || testing} aria-busy={testing ? 'true' : undefined} onClick={() => void test()}>
          {testing ? t.claude.testing : t.claude.test}
        </button>
      </div>
      {(testing || result) && (
        <p ref={resultRef} class={result && !result.ok ? 'risk' : 'note'} role="status" aria-live="polite">
          {testing ? t.claude.testWaiting : result?.text}
        </p>
      )}
      {msg && (
        <p class="note" role="status">
          {msg}
        </p>
      )}
    </section>
  )
}
