// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - hooks do processo browser (LeagueClientUx.exe).
#pragma once

namespace draftsage::core {

// Instala os hooks de IAT do processo browser: cef_initialize (passthrough),
// cef_browser_host_create_browser (marca o browser principal) e
// cef_request_context_create_context (registra o scheme). Preenche o status.
void hook_browser_process();

}  // namespace draftsage::core
