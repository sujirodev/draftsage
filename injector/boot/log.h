// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - log do boot em %LOCALAPPDATA%\draftsage\logs\boot.log (C-05).
#pragma once

namespace draftsage::boot_log {

// Anexa uma linha formatada (printf) com timestamp. Best effort, nunca lanca.
void write(const char* fmt, ...);

}  // namespace draftsage::boot_log
