// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - hooks do processo renderer (LeagueClientUxRender.exe).
#pragma once

namespace draftsage::core {

// Instala o hook de IAT de cef_execute_process, que encadeia o render process
// handler para expor window.__draftsageHost e rodar o preload no frame principal.
void hook_renderer_process();

}  // namespace draftsage::core
