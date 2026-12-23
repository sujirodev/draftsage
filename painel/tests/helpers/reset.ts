// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
import { daemon, features, invalidCount, lcuPhase, setNotifier, status, toasts } from '../../src/state/store'

export function resetStore() {
  status.value = 'online'
  daemon.value = null
  features.value = []
  lcuPhase.value = null
  invalidCount.value = 0
  toasts.value = []
  setNotifier(() => {})
}
