// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { t } from '../../i18n/pt-BR'
import { invalidCount, status } from '../../state/store'

export function StatusPill({ expanded, onToggle, debug }: { expanded: boolean; onToggle(): void; debug: boolean }) {
  const s = status.value
  return (
    <button
      type="button"
      class="pill"
      aria-expanded={expanded}
      aria-label={expanded ? t.hide : t.show}
      onClick={onToggle}
      data-status={s}
    >
      <span class={`dot ${s}`} />
      <span>
        {t.title}: {t.status[s]}
      </span>
      {debug && invalidCount.value > 0 && <span class="note">({invalidCount.value} invalidas)</span>}
    </button>
  )
}
