// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Logica do hook de CreateProcessW derivada de PenguLoader (MIT),
// core/src/dllmain.cc (Hooked_CreateProcessW). Copyright (c) 2024 Pengu Loader.
// Diferenca: usa MinHook com trampolim (ADR-002) em vez do hook inline do Pengu.
#include "process.h"

#include <windows.h>

#include <cwctype>

#include "MinHook.h"
#include "context.h"
#include "remote_inject.h"

namespace draftsage::core {

namespace {

using CreateProcessWFn = decltype(&CreateProcessW);
CreateProcessWFn g_orig = nullptr;

// Busca sem distincao de caixa (a cmdline do renderer pode variar de caixa).
bool contains_i(const wchar_t* hay, const wchar_t* needle) {
    if (!hay || !needle)
        return false;
    const size_t hl = wcslen(hay), nl = wcslen(needle);
    if (nl > hl)
        return false;
    for (size_t i = 0; i + nl <= hl; ++i) {
        size_t j = 0;
        for (; j < nl; ++j)
            if (towlower(hay[i + j]) != towlower(needle[j]))
                break;
        if (j == nl)
            return true;
    }
    return false;
}

BOOL WINAPI hooked_create_process(LPCWSTR app_name, LPWSTR cmd_line,
                                  LPSECURITY_ATTRIBUTES proc_attrs, LPSECURITY_ATTRIBUTES thr_attrs,
                                  BOOL inherit, DWORD flags, LPVOID env, LPCWSTR cwd,
                                  LPSTARTUPINFOW si, LPPROCESS_INFORMATION pi) {
    const bool is_renderer = contains_i(cmd_line, L"LeagueClientUxRender.exe") &&
                             contains_i(cmd_line, L"--type=renderer");
    // So retomamos a thread se fomos nos que suspendemos; se o chamador ja pediu
    // CREATE_SUSPENDED, ele mesmo retoma depois de configurar o processo.
    const bool we_suspend = is_renderer && (flags & CREATE_SUSPENDED) == 0;
    if (is_renderer)
        flags |= CREATE_SUSPENDED;

    const BOOL ok = g_orig(app_name, cmd_line, proc_attrs, thr_attrs, inherit, flags, env, cwd, si, pi);

    if (ok && is_renderer && pi) {
        // Mesmo caminho do boot: carrega o core e chama o init fora do loader lock.
        if (remote::inject(pi->hProcess, ctx().self_path))
            remote::call_init(pi->hProcess, ctx().self_path, "DraftsageInit");
        if (we_suspend)
            ResumeThread(pi->hThread);
    }
    return ok;
}

}  // namespace

void hook_create_process() {
    if (MH_Initialize() != MH_OK && MH_Initialize() != MH_ERROR_ALREADY_INITIALIZED)
        return;

    void* orig = nullptr;
    if (MH_CreateHook(reinterpret_cast<void*>(&CreateProcessW),
                      reinterpret_cast<void*>(&hooked_create_process), &orig) != MH_OK)
        return;
    g_orig = reinterpret_cast<CreateProcessWFn>(orig);

    if (MH_EnableHook(reinterpret_cast<void*>(&CreateProcessW)) != MH_OK)
        return;
    ctx().status.create_process = true;
}

}  // namespace draftsage::core
