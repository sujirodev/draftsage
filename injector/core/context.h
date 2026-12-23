// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - estado compartilhado do core dentro do client.
#pragma once

#include <windows.h>

#include <filesystem>
#include <string>

#include "status_json.h"

namespace draftsage::core {

struct Context {
    HMODULE self_module = nullptr;
    std::filesystem::path self_path;      // ...\versions\x.y.z\draftsage-core.dll
    std::filesystem::path version_dir;    // ...\versions\x.y.z
    std::filesystem::path panel_root;     // version_dir\panel
    std::filesystem::path local_appdata;  // %LOCALAPPDATA%\draftsage
    int app_port = 0;                     // --app-port da UX: unica origem do scheme
    std::string nonce;                    // nonce de sessao exigido por _bridge/config (spec 06)
    InjectorStatus status;
};

Context& ctx();

// Preenche os caminhos a partir do HMODULE do proprio core.
void init_context(HMODULE self);

// Grava runtime\injector-status.json (RF-21) e, quando os hooks subiram no
// processo browser, zera o circuit breaker (RF-07).
void flush_status();

}  // namespace draftsage::core
