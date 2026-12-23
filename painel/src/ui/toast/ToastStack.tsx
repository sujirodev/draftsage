// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { t } from '../../i18n/pt-BR'
import { dismissToast, toasts } from '../../state/store'

export function ToastStack() {
  const list = toasts.value
  if (list.length === 0) return null
  return (
    <div class="toasts" role="status" aria-live="polite">
      {list.map((x) => (
        <div key={x.id} class={`toast ${x.level}`} role={x.level === 'error' ? 'alert' : undefined}>
          <span class="toast-msg">{x.message}</span>
          <button type="button" class="toast-close" aria-label={t.closeToast} onClick={() => dismissToast(x.id)}>
            x
          </button>
        </div>
      ))}
    </div>
  )
}
