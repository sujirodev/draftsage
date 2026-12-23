// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - boot.dll: alvo do IFEO via rundll32 (RF-01..RF-07).
//
// Derivado de PenguLoader (MIT), core/src/dllmain.cc (_BootstrapEntry).
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
//
// O Windows, ao ver o IFEO Debugger de LeagueClientUx.exe, executa
//   rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000 <cmdline original>
// e entrega a #6000 somente os argumentos apos o ponto de entrada, ou seja, a
// propria command line do client. Resolvemos o runtime e injetamos o core; se
// algo falhar, o client abre normal, sem injecao (RNF-01).
#include <windows.h>

#include "bootstrap.h"
#include "log.h"
#include "runtime.h"

// Exportada como ordinal #6000 (ver boot.def).
extern "C" __declspec(dllexport) int APIENTRY DraftsageBootstrap(HWND, HINSTANCE, LPWSTR command_line, int) {
    try {
        const auto decision = draftsage::runtime::resolve();
        return draftsage::bootstrap::launch(command_line, decision.inject ? decision.core_dll
                                                                         : std::filesystem::path());
    } catch (...) {
        // Falha segura absoluta: tenta abrir o client sem injecao.
        draftsage::boot_log::write("excecao inesperada no bootstrap; tentando passthrough");
        try {
            return draftsage::bootstrap::launch(command_line, std::filesystem::path());
        } catch (...) {
            return 1;
        }
    }
}

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH)
        DisableThreadLibraryCalls(module);
    return TRUE;
}
