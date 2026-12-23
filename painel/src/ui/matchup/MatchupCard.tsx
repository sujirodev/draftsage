// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { useState } from 'preact/hooks'
import type { ItemPick, Matchup, RuneOption } from '../../bridge/schema'
import { int, pct, t } from '../../i18n/pt-BR'
import { type Api, matchup, type Notify, nameOf, status } from '../../state/store'

type ApplyResult = { results?: { part: string; status: string; reason?: string; message?: string }[] }
type Props = { api: Api; notify: Notify }

const LANES = ['top', 'jungle', 'middle', 'bottom', 'utility']

const tr = (map: Record<string, string>, key: string | null | undefined) => (key ? (map[key] ?? key) : '')
const wrText = (wr: number | null | undefined, games: number | null | undefined) =>
  typeof games === 'number' ? `${pct(wr)} ${t.matchup.in} ${int(games)} ${t.matchup.games}` : pct(wr)

function errorText(e: unknown): string {
  if (typeof e === 'string') return e
  return (e as { message?: string } | null)?.message ?? ''
}

export function MatchupCard({ api, notify }: Props) {
  const m = matchup.value
  const [chosen, setChosen] = useState<{ cs: string | null; lane: string } | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  if (!m) return null
  // Rota escolhida vale so para a champ select em que foi escolhida.
  const csId = m.champ_select_id ?? null
  const lane = chosen && chosen.cs === csId ? chosen.lane : null

  const online = status.value === 'online'
  // O seletor manda a rota ao daemon. Em fila com rota atribuida a da LCU vence e o daemon marca
  // manual_ignored; em sala custom a manual vale (a LCU poe a preferencia do lobby em
  // assignedPosition).
  const position = m.my_position ?? m.pin?.position ?? lane
  const primary = m.primary_opponent ?? null
  const me = m.my_champion_id ?? null

  async function pin(championId: number | null, pos: string | null) {
    try {
      await api.request('POST', '/v1/matchup/pin', {
        champion_id: championId,
        ...(pos ? { position: pos } : {}),
      })
    } catch (e) {
      notify('error', e instanceof Error ? e.message : String(e))
    }
  }

  function chooseLane(next: string) {
    setChosen({ cs: csId, lane: next })
    void pin(m!.pin?.champion_id ?? null, next)
  }

  async function apply(part: 'runes' | 'items', runeOptionId?: string) {
    if (!primary || !me || !position) return
    setBusy(runeOptionId ?? part)
    try {
      const r: ApplyResult = await api.request('POST', '/v1/matchup/apply', {
        champion_id: me,
        vs: primary.champion_id,
        position,
        parts: [part],
        ...(runeOptionId ? { rune_option_id: runeOptionId } : {}),
      })
      const results = r?.results ?? []
      const ok = results.every((x) => x.status === 'applied')
      const parts = results.map((x) => `${x.part}: ${x.message ?? x.reason ?? x.status}`).join(', ')
      notify(ok ? 'success' : 'warn', `${t.matchup.applied}${parts ? ` (${parts})` : ''}`)
    } catch (e) {
      notify('error', e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const canApply = online && !!primary && !!me && !!position
  const statusText = t.matchup.status[m.status]
  const hasData = m.status === 'ready' || (m.runes_options?.length ?? 0) > 0 || !!m.arsenal

  return (
    <section aria-label={t.matchup.title} class="matchup">
      <h3>{t.matchup.title}</h3>
      {m.status !== 'unsupported_queue' && (
        <label class="row">
          <span>{m.my_position ? t.matchup.yourLane : t.matchup.chooseLane}</span>
          <select
            aria-label={t.matchup.chooseLane}
            value={position ?? ''}
            disabled={!online}
            onChange={(e) => chooseLane((e.currentTarget as HTMLSelectElement).value)}
          >
            <option value="" disabled>
              -
            </option>
            {LANES.map((l) => (
              <option key={l} value={l}>
                {t.matchup.lanes[l]}
              </option>
            ))}
          </select>
        </label>
      )}
      {m.position_source === 'inferred' && <p class="note">{t.matchup.inferred}</p>}
      {m.manual_ignored ? (
        <p class="risk">{t.matchup.manualIgnored}</p>
      ) : (
        m.position_source && m.position_source !== 'inferred' && <p class="note">{tr(t.matchup.sourceLabel, m.position_source)}</p>
      )}
      {statusText && <p class="note">{statusText}</p>}
      {m.status === 'error' && errorText(m.error) && <p class="note">{errorText(m.error)}</p>}
      {m.status === 'uncertain' && (
        <p class="risk">
          {t.matchup.notYet} ({pct(m.p_unknown)})
        </p>
      )}
      <OpponentList m={m} disabled={!online} onPin={(id) => void pin(id, lane)} />
      {hasData && <Summary m={m} />}
      {hasData && (
        <RuneOptions
          options={m.runes_options ?? []}
          disabled={!canApply || busy !== null}
          busy={busy}
          onApply={(id) => void apply('runes', id)}
        />
      )}
      {hasData && (
        <ArsenalList m={m} disabled={!canApply || busy !== null} busy={busy === 'items'} onApply={() => void apply('items')} />
      )}
    </section>
  )
}

function OpponentList({ m, disabled, onPin }: { m: Matchup; disabled: boolean; onPin: (id: number | null) => void }) {
  const list = m.opponents ?? []
  if (list.length === 0) return null
  const primary = m.primary_opponent
  return (
    <>
      <h3 title={t.matchup.pinHint}>{t.matchup.opponents}</h3>
      <ul class="list">
        {list.map((o) => {
          const isPrimary = primary?.champion_id === o.champion_id
          const pinned = isPrimary && !!primary?.pinned
          const p = typeof o.p_lane === 'number' ? o.p_lane : null
          return (
            <li key={o.champion_id}>
              <button
                type="button"
                class={`sugg mu-opp${isPrimary ? ' mu-primary' : ''}`}
                aria-pressed={pinned}
                title={t.matchup.pinHint}
                disabled={disabled}
                onClick={() => onPin(pinned ? null : o.champion_id)}
              >
                <span class="row">
                  <span class="mu-name">
                    <img class="mu-icon" alt="" src={`/lol-game-data/assets/v1/champion-icons/${o.champion_id}.png`} />
                    <strong>{nameOf('champions', o.champion_id)}</strong>
                    {o.state === 'hover' && <span class="tag">{t.matchup.hover}</span>}
                    {pinned && <span class="tag">{t.matchup.pinned}</span>}
                  </span>
                  {p !== null && <span>{pct(p)}</span>}
                </span>
                {p !== null && (
                  <span class="mu-bar" aria-hidden="true">
                    <span class="mu-fill" style={{ width: `${Math.round(Math.min(1, Math.max(0, p)) * 100)}%` }} />
                  </span>
                )}
              </button>
            </li>
          )
        })}
      </ul>
    </>
  )
}

function Summary({ m }: { m: Matchup }) {
  const vs = m.primary_opponent?.champion_id
  const me = m.my_champion_id
  const meta = [
    m.source ? `${t.matchup.source}: ${tr(t.sources, m.source)}` : '',
    m.tier ? tr(t.tiers, m.tier) : '',
    m.patch ?? '',
  ].filter(Boolean)
  const fallback = m.scope === 'matchup' && m.source && m.source !== 'lolalytics'
  return (
    <div class="mu-summary">
      {m.scope === 'general' && <p class="risk">{t.matchup.general}</p>}
      {me && vs && m.summary && (
        <p>
          <strong>
            {nameOf('champions', me)} vs {nameOf('champions', vs)}
          </strong>
          : {wrText(m.summary.win_rate, m.summary.games)}
        </p>
      )}
      {meta.length > 0 && (
        <p class="note">
          {meta.join(', ')}
          {fallback ? ` (${t.matchup.fallback})` : ''}
        </p>
      )}
      {m.low_sample && <p class="risk">{t.matchup.lowSample}</p>}
    </div>
  )
}

function RuneOptions(props: { options: RuneOption[]; disabled: boolean; busy: string | null; onApply: (id: string) => void }) {
  const { options, disabled, busy, onApply } = props
  return (
    <>
      <h3>{t.matchup.runes}</h3>
      {options.length === 0 && <p class="note">{t.matchup.noRunes}</p>}
      <ul class="list">
        {options.map((o) => {
          const basis = o.basis ?? 'page'
          const perkTip = (o.perks ?? []).map((p) => `${nameOf('perks', p.perk_id)}: ${wrText(p.win_rate, p.games)}`).join('\n')
          return (
            <li key={o.id} class={`mu-card${o.low_sample ? ' dim' : ''}`} title={perkTip || undefined} data-option={o.id}>
              <div class="row">
                <strong>{o.label ?? o.id}</strong>
                <span class="tag" title={t.matchup.basisHelp[basis]}>
                  {t.matchup.basis[basis]}
                </span>
              </div>
              <div>
                {nameOf('perks', o.perk_ids[0] ?? 0)}{' '}
                <span class="note">
                  ({nameOf('perks', o.primary_style_id)} / {nameOf('perks', o.sub_style_id)})
                </span>
              </div>
              <div class="note">{o.perk_ids.slice(1, 6).map((p) => nameOf('perks', p)).join(', ')}</div>
              <div class="row">
                <span>
                  {wrText(o.win_rate, o.games)}
                  {o.source ? <span class="note"> | {tr(t.sources, o.source)}</span> : null}
                </span>
                <button type="button" class="btn primary" disabled={disabled} onClick={() => onApply(o.id)}>
                  {busy === o.id ? t.matchup.applying : t.matchup.apply}
                </button>
              </div>
            </li>
          )
        })}
      </ul>
    </>
  )
}

type Slot = { pick: ItemPick; boots: boolean }

// Core em ordem de compra com a bota inserida na posicao `boots.slot` (1 = primeiro item).
export function buyOrder(core: ItemPick[], boots: ItemPick | null | undefined): Slot[] {
  const list: Slot[] = [...core]
    .map((pick, i) => ({ pick, i }))
    .sort((a, b) => (a.pick.slot ?? a.i + 1) - (b.pick.slot ?? b.i + 1))
    .map(({ pick }) => ({ pick, boots: false }))
  if (boots) {
    const at = Math.min(Math.max((boots.slot ?? list.length + 1) - 1, 0), list.length)
    list.splice(at, 0, { pick: boots, boots: true })
  }
  return list
}

function ArsenalList({ m, disabled, busy, onApply }: { m: Matchup; disabled: boolean; busy: boolean; onApply: () => void }) {
  const a = m.arsenal
  const order = a ? buyOrder(a.core_order ?? [], a.boots) : []
  const empty = !a || (order.length === 0 && !a.start)
  return (
    <>
      <h3>{t.matchup.arsenal}</h3>
      {empty && <p class="note">{t.matchup.noArsenal}</p>}
      {a?.start && (
        <div class="row mu-start">
          <span>
            <strong>{t.matchup.start}:</strong> {a.start.item_ids.map((i) => nameOf('items', i)).join(', ')}
          </span>
          <span class="note">{wrText(a.start.win_rate, a.start.games)}</span>
        </div>
      )}
      {order.length > 0 && (
        <ol class="list mu-items">
          {order.map(({ pick, boots }, i) => {
            const alts = pick.alternatives ?? []
            return (
              <li key={`${i}-${pick.item_id}`} class={pick.low_sample ? 'dim' : undefined} data-item={pick.item_id}>
                <div class="row">
                  <span>
                    <span class="mu-slot">{i + 1}.</span> {nameOf('items', pick.item_id)}
                    {boots && <span class="tag">{t.matchup.boots}</span>}
                  </span>
                  <span class="note">{wrText(pick.win_rate, pick.games)}</span>
                </div>
                {alts.length > 0 && (
                  <details>
                    <summary class="note">
                      {alts.length} {t.matchup.alternatives}
                    </summary>
                    {alts.map((x) => (
                      <div class="row note" key={x.item_id}>
                        <span>{nameOf('items', x.item_id)}</span>
                        <span>{wrText(x.win_rate, x.games)}</span>
                      </div>
                    ))}
                  </details>
                )}
              </li>
            )
          })}
        </ol>
      )}
      {a && (a.situational?.length ?? 0) > 0 && (
        <div class="note">
          {t.matchup.situational}: {a.situational!.map((x) => (typeof x.win_rate === 'number' ? `${nameOf('items', x.item_id)} (${pct(x.win_rate)})` : nameOf('items', x.item_id))).join(', ')}
        </div>
      )}
      {a?.source && (
        <p class="note">
          {t.matchup.source}: {tr(t.sources, a.source)}
        </p>
      )}
      {!empty && (
        <button type="button" class="btn primary" disabled={disabled} onClick={onApply}>
          {busy ? t.matchup.applying : t.matchup.applyItems}
        </button>
      )}
    </>
  )
}
