// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - hook de CreateProcessW para injetar nos renderers (RF-11).
#pragma once

namespace draftsage::core {

// Instala o hook de CreateProcessW via MinHook (ADR-002). Preenche o status.
void hook_create_process();

}  // namespace draftsage::core
