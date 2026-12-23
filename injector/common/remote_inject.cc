// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "remote_inject.h"

#include <psapi.h>

namespace draftsage::remote {

namespace {

constexpr DWORD kTimeoutMs = 10000;

// Base remota do modulo cujo caminho casa com `dll`.
uintptr_t remote_module_base(HANDLE process, const std::filesystem::path& dll) {
    HMODULE mods[1024];
    DWORD needed = 0;
    if (!EnumProcessModulesEx(process, mods, sizeof(mods), &needed, LIST_MODULES_ALL))
        return 0;
    const std::filesystem::path target = dll.lexically_normal();
    const DWORD count = needed / sizeof(HMODULE);
    for (DWORD i = 0; i < count; ++i) {
        wchar_t name[MAX_PATH * 2]{};
        if (GetModuleFileNameExW(process, mods[i], name, _countof(name)) == 0)
            continue;
        std::error_code ec;
        if (std::filesystem::equivalent(std::filesystem::path(name), target, ec) ||
            std::filesystem::path(name).lexically_normal() == target)
            return reinterpret_cast<uintptr_t>(mods[i]);
    }
    return 0;
}

// RVA local do export `name` (DLL carregada sem rodar DllMain).
uintptr_t local_export_rva(const std::filesystem::path& dll, const char* name) {
    HMODULE local = LoadLibraryExW(dll.c_str(), nullptr, DONT_RESOLVE_DLL_REFERENCES);
    if (!local)
        return 0;
    FARPROC proc = GetProcAddress(local, name);
    uintptr_t rva = proc ? (reinterpret_cast<uintptr_t>(proc) - reinterpret_cast<uintptr_t>(local)) : 0;
    FreeLibrary(local);
    return rva;
}

}  // namespace

bool inject(HANDLE process, const std::filesystem::path& dll) {
    if (dll.empty())
        return false;
    HMODULE kernel32 = GetModuleHandleW(L"kernel32");
    if (!kernel32)
        return false;
    auto load = reinterpret_cast<LPTHREAD_START_ROUTINE>(GetProcAddress(kernel32, "LoadLibraryW"));
    if (!load)
        return false;

    const std::wstring native = dll.wstring();
    const size_t bytes = (native.size() + 1) * sizeof(wchar_t);
    LPVOID remote = VirtualAllocEx(process, nullptr, bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!remote)
        return false;
    if (!WriteProcessMemory(process, remote, native.c_str(), bytes, nullptr)) {
        VirtualFreeEx(process, remote, 0, MEM_RELEASE);
        return false;
    }

    HANDLE thread = CreateRemoteThread(process, nullptr, 0, load, remote, 0, nullptr);
    if (!thread) {
        VirtualFreeEx(process, remote, 0, MEM_RELEASE);
        return false;
    }
    bool ok = WaitForSingleObject(thread, kTimeoutMs) == WAIT_OBJECT_0;
    DWORD exit_code = 0;
    if (ok)
        GetExitCodeThread(thread, &exit_code);
    CloseHandle(thread);
    // Em timeout a thread remota ainda pode ler o caminho: nao libera (vaza so
    // uma pagina no alvo, melhor que um use-after-free).
    if (ok)
        VirtualFreeEx(process, remote, 0, MEM_RELEASE);
    return ok && exit_code != 0;
}

bool call_init(HANDLE process, const std::filesystem::path& dll, const char* export_name) {
    const uintptr_t rva = local_export_rva(dll, export_name);
    if (rva == 0)
        return false;
    const uintptr_t base = remote_module_base(process, dll);
    if (base == 0)
        return false;

    auto start = reinterpret_cast<LPTHREAD_START_ROUTINE>(base + rva);
    HANDLE thread = CreateRemoteThread(process, nullptr, 0, start, nullptr, 0, nullptr);
    if (!thread)
        return false;
    bool ok = WaitForSingleObject(thread, kTimeoutMs) == WAIT_OBJECT_0;
    CloseHandle(thread);
    return ok;
}

}  // namespace draftsage::remote
