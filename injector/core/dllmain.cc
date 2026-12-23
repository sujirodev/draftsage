// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - core.dll: entrada e despacho por processo (RF-08, RF-09).
//
// Derivado de PenguLoader (MIT), core/src/dllmain.cc (deteccao de processo).
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
//
// DllMain minimo (ADR-004): so DisableThreadLibraryCalls e guarda o HMODULE.
// Toda a inicializacao roda em DraftsageInit, chamado pelo boot (ou pelo proprio
// core, no caso dos renderers) por uma segunda thread remota, fora do loader
// lock.
#include <windows.h>

#include <string>

#include "bridge_config.h"
#include "browser.h"
#include "cef_version.h"
#include "context.h"
#include "process.h"
#include "renderer.h"

#ifndef DRAFTSAGE_VERSION
#define DRAFTSAGE_VERSION "0.0.0"
#endif

namespace {

HMODULE g_self = nullptr;

bool iequals(const std::wstring& a, const wchar_t* b) {
    return _wcsicmp(a.c_str(), b) == 0;
}

std::wstring exe_basename() {
    wchar_t buf[MAX_PATH * 2]{};
    GetModuleFileNameW(nullptr, buf, _countof(buf));
    std::wstring p(buf);
    const auto slash = p.find_last_of(L"\\/");
    return slash == std::wstring::npos ? p : p.substr(slash + 1);
}

}  // namespace

// Init fora do loader lock. Retorno != 0 = sucesso (vira exit code da thread).
extern "C" __declspec(dllexport) int DraftsageInit() {
    using namespace draftsage::core;
    try {
        init_context(g_self);
        auto& c = ctx();
        c.status.core_version = DRAFTSAGE_VERSION;
        c.status.pid = static_cast<int>(GetCurrentProcessId());

        const std::wstring exe = exe_basename();

        // Processo browser: LeagueClientUx.exe (match exato, RF-09).
        if (iequals(exe, L"LeagueClientUx.exe")) {
            c.app_port = draftsage::app_port_from_cmdline(GetCommandLineW());
            if (check_cef_gate()) {
                hook_browser_process();
                hook_create_process();
            }
            // O processo browser e o escritor unico do injector-status.json na v1.
            flush_status();
            return 1;
        }

        // Processo renderer: LeagueClientUxRender.exe --type=renderer (RF-09).
        if (iequals(exe, L"LeagueClientUxRender.exe")) {
            if (wcsstr(GetCommandLineW(), L"--type=renderer") != nullptr) {
                if (check_cef_gate())
                    hook_renderer_process();
            }
            return 1;
        }

        // Qualquer outro processo (gpu/utility/crashpad, LeagueClient.exe,
        // League of Legends.exe): nao faz nada (RF-09, 4.7).
        return 1;
    } catch (...) {
        return 0;
    }
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_self = module;
        DisableThreadLibraryCalls(module);
    }
    return TRUE;
}
