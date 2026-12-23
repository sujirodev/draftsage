// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - scheme handler https://draftsage/ (RF-15, RF-16, RF-17).
#pragma once

#include "include/capi/cef_request_context_capi.h"

namespace draftsage::core {

// Registra o factory de https://draftsage/ no request context (ADR-005).
void register_scheme(cef_request_context_t* ctx);

}  // namespace draftsage::core
