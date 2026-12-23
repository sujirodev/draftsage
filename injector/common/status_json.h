// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - montagem de injector-status.json (C-06, RF-21).
// Logica pura (so monta a string); a gravacao fica no core/status.cc.
#pragma once

#include <optional>
#include <string>

namespace draftsage {

struct InjectorStatus {
    std::string core_version;
    std::string cef_version;
    int cef_major = 0;
    bool cef_supported = false;
    int pid = 0;
    bool iat_browser = false;
    bool iat_renderer = false;
    bool create_process = false;
    bool scheme = false;
    bool panel_loaded = false;
    std::optional<std::string> last_error;  // nullopt -> null
};

// Serializa no schema C-06. `ts_iso8601` vai em "ts".
std::string serialize_status(const InjectorStatus& s, const std::string& ts_iso8601);

}  // namespace draftsage
