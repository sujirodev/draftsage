// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { t } from '../../i18n/pt-BR'
import { log } from '../../log'
import { type Api, type Notify, nameOf, status, suggestions } from '../../state/store'

export function SuggestionsPanel({ api, notify }: { api: Api; notify: Notify }) {
  const s = suggestions.value
  const online = status.value === 'online'
  const title = s?.action_type === 'ban' ? t.champSelect.suggestionsBan : t.champSelect.suggestionsPick

  async function hover(championId: number) {
    try {
      await api.request('POST', '/v1/actions/hover', {
        champion_id: championId,
        action_id: s?.for_action_id ?? undefined,
        champ_select_id: s?.champ_select_id ?? undefined,
      })
      notify('success', `${t.champSelect.hoverSent}: ${nameOf('champions', championId)}`)
    } catch (e) {
      log.warn('hover recusado', e)
      notify('error', e instanceof Error ? e.message : String(e))
    }
  }

  return (
    <section aria-label={title}>
      <h3>{title}</h3>
      {s?.stale && s.items.length > 0 && (
        <p class="note" role="status">
          {t.champSelect.stale}
        </p>
      )}
      {!s || s.items.length === 0 ? (
        <p class="note">{t.champSelect.noSuggestions}</p>
      ) : (
        <ul class={s.stale ? 'list stale' : 'list'} aria-busy={s.stale ? 'true' : undefined}>
          {s.items.map((it) => (
            <li key={it.champion_id}>
              <button type="button" class="sugg" disabled={!online} onClick={() => void hover(it.champion_id)}>
                <strong>{nameOf('champions', it.champion_id)}</strong>
                {it.source && <span class="note"> ({t.champSelect.origin[it.source] ?? it.source})</span>}
                {it.reason && <div class="note">{it.reason}</div>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
