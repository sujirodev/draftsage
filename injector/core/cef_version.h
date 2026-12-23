// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - gate de versao do CEF no runtime (RF-12).
#pragma once

namespace draftsage::core {

// Le cef_version_info/cef_api_hash do libcef.dll ja carregado, compara com o
// major e o api_hash embutidos dos headers e preenche o status (cef_version,
// cef_major, cef_supported). Sem dialogo. Retorna cef_supported.
bool check_cef_gate();

}  // namespace draftsage::core
