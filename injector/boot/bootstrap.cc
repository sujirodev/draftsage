// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// Derivado de PenguLoader (MIT), core/src/bootstrap.cc (commit 960219f).
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
#include "bootstrap.h"

#include <tlhelp32.h>

#include "log.h"
#include "remote_inject.h"

namespace draftsage::bootstrap {

namespace {

DWORD parent_process_id(DWORD process_id) {
    DWORD parent = 0;
    HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snapshot == INVALID_HANDLE_VALUE)
        return 0;
    PROCESSENTRY32W entry{};
    entry.dwSize = sizeof(entry);
    if (Process32FirstW(snapshot, &entry)) {
        do {
            if (entry.th32ProcessID == process_id) {
                parent = entry.th32ParentProcessID;
                break;
            }
        } while (Process32NextW(snapshot, &entry));
    }
    CloseHandle(snapshot);
    return parent;
}

// Um PID reciclado e sempre mais novo que o processo que o leu; rejeita
// candidato criado depois de nos.
bool plausible_parent(HANDLE process) {
    FILETIME parent_created, self_created, ignored;
    if (!GetProcessTimes(process, &parent_created, &ignored, &ignored, &ignored) ||
        !GetProcessTimes(GetCurrentProcess(), &self_created, &ignored, &ignored, &ignored))
        return false;
    return CompareFileTime(&parent_created, &self_created) <= 0;
}

HANDLE open_inherited_parent() {
    DWORD parent_id = parent_process_id(GetCurrentProcessId());
    if (parent_id == 0)
        return nullptr;
    HANDLE process =
        OpenProcess(PROCESS_CREATE_PROCESS | PROCESS_QUERY_LIMITED_INFORMATION, FALSE, parent_id);
    if (process && !plausible_parent(process)) {
        CloseHandle(process);
        return nullptr;
    }
    return process;
}

void free_attribute_list(LPPROC_THREAD_ATTRIBUTE_LIST list) {
    DeleteProcThreadAttributeList(list);
    HeapFree(GetProcessHeap(), 0, list);
}

LPPROC_THREAD_ATTRIBUTE_LIST create_parent_attribute_list(HANDLE* parent_process) {
    *parent_process = open_inherited_parent();
    if (*parent_process == nullptr)
        return nullptr;

    SIZE_T size = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &size);
    auto list = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(HeapAlloc(GetProcessHeap(), 0, size));
    if (list) {
        if (InitializeProcThreadAttributeList(list, 1, 0, &size)) {
            if (UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_PARENT_PROCESS,
                                          parent_process, sizeof(*parent_process), nullptr, nullptr))
                return list;
            DeleteProcThreadAttributeList(list);
        }
        HeapFree(GetProcessHeap(), 0, list);
    }
    CloseHandle(*parent_process);
    *parent_process = nullptr;
    return nullptr;
}

}  // namespace

int launch(wchar_t* command_line, const std::filesystem::path& inject_dll) {
    STARTUPINFOEXW si{};
    PROCESS_INFORMATION pi{};

    HANDLE parent_process = nullptr;
    si.lpAttributeList = create_parent_attribute_list(&parent_process);

    DWORD flags = CREATE_SUSPENDED | DEBUG_ONLY_THIS_PROCESS;
    if (si.lpAttributeList)
        flags |= EXTENDED_STARTUPINFO_PRESENT;
    si.StartupInfo.cb = si.lpAttributeList ? sizeof(si) : sizeof(si.StartupInfo);

    BOOL created = CreateProcessW(nullptr, command_line, nullptr, nullptr, FALSE, flags, nullptr,
                                  nullptr, &si.StartupInfo, &pi);
    DWORD error = created ? 0 : GetLastError();

    // Reparent pode falhar (ex.: pai em job object); perder o handoff do Discord
    // e aceitavel, nao abrir o client nao e. Tenta de novo sem reparent.
    if (!created && si.lpAttributeList) {
        free_attribute_list(si.lpAttributeList);
        CloseHandle(parent_process);
        parent_process = nullptr;
        ZeroMemory(&si, sizeof(si));
        si.StartupInfo.cb = sizeof(si.StartupInfo);
        created = CreateProcessW(nullptr, command_line, nullptr, nullptr, FALSE,
                                 CREATE_SUSPENDED | DEBUG_ONLY_THIS_PROCESS, nullptr, nullptr,
                                 &si.StartupInfo, &pi);
        error = created ? 0 : GetLastError();
    }

    if (si.lpAttributeList)
        free_attribute_list(si.lpAttributeList);
    if (parent_process)
        CloseHandle(parent_process);

    if (!created) {
        // Sem MessageBox (RNF-02): so registra. Esta e a unica falha em que o
        // client nao abre, pois nao foi possivel nem criar o processo.
        boot_log::write("falha ao criar LeagueClientUx, GetLastError=0x%08X", error);
        return 1;
    }

    // Remove o debug object para o client nao rodar debugado (senao fica lento).
    LONG(NTAPI * NtQueryInformationProcess)(HANDLE, DWORD, PVOID, ULONG, PULONG) = nullptr;
    LONG(NTAPI * NtRemoveProcessDebug)(HANDLE, HANDLE) = nullptr;
    LONG(NTAPI * NtClose)(HANDLE) = nullptr;
    HMODULE ntdll = GetModuleHandleW(L"ntdll");
    *reinterpret_cast<void**>(&NtQueryInformationProcess) = reinterpret_cast<void*>(GetProcAddress(ntdll, "NtQueryInformationProcess"));
    *reinterpret_cast<void**>(&NtRemoveProcessDebug) = reinterpret_cast<void*>(GetProcAddress(ntdll, "NtRemoveProcessDebug"));
    *reinterpret_cast<void**>(&NtClose) = reinterpret_cast<void*>(GetProcAddress(ntdll, "NtClose"));

    HANDLE debug_handle = nullptr;
    bool detached = false;
    if (NtQueryInformationProcess && NtRemoveProcessDebug && NtClose &&
        NtQueryInformationProcess(pi.hProcess, 30 /*ProcessDebugObjectHandle*/, &debug_handle,
                                  sizeof(debug_handle), nullptr) >= 0) {
        detached = NtRemoveProcessDebug(pi.hProcess, debug_handle) >= 0;
        NtClose(debug_handle);
    }
    // Falha segura: se o debug object ficar, ninguem consome os eventos de debug
    // e o client congela no primeiro evento. DebugActiveProcessStop desanexa esta
    // thread (a depuradora) pela API documentada.
    if (!detached && !DebugActiveProcessStop(pi.dwProcessId))
        boot_log::write("nao foi possivel desanexar o debugger, GetLastError=0x%08X",
                        GetLastError());

    // Best effort. inject_dll vazio = passthrough (client abre sem injecao).
    // Carrega a DLL (DllMain minimo) e so depois chama o init fora do loader
    // lock (ADR-004).
    if (!inject_dll.empty()) {
        if (!remote::inject(pi.hProcess, inject_dll))
            boot_log::write("injecao do core falhou ou expirou; client abre sem injecao");
        else if (!remote::call_init(pi.hProcess, inject_dll, "DraftsageInit"))
            boot_log::write("init do core nao executou; client abre sem hooks");
    }

    ResumeThread(pi.hThread);
    WaitForSingleObject(pi.hProcess, INFINITE);
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 0;
}

}  // namespace draftsage::bootstrap
