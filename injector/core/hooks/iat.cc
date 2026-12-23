// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "iat.h"

#include <string.h>

namespace draftsage::iat {

namespace {

// Localiza o ponteiro (slot da IAT) que guarda o endereco importado de
// `import_name` vindo de `dll_name`, no modulo `base`. Retorna nullptr se nao
// achar. Percorre a import directory do PE.
void** find_iat_slot(HMODULE base, const char* dll_name, const char* import_name) {
    auto* dos = reinterpret_cast<IMAGE_DOS_HEADER*>(base);
    if (dos->e_magic != IMAGE_DOS_SIGNATURE)
        return nullptr;

    auto* nt = reinterpret_cast<IMAGE_NT_HEADERS*>(reinterpret_cast<BYTE*>(base) + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE)
        return nullptr;

    const IMAGE_DATA_DIRECTORY& dir =
        nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    if (dir.VirtualAddress == 0 || dir.Size == 0)
        return nullptr;

    auto* imports = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(
        reinterpret_cast<BYTE*>(base) + dir.VirtualAddress);

    for (; imports->Name != 0; ++imports) {
        const char* name = reinterpret_cast<const char*>(
            reinterpret_cast<BYTE*>(base) + imports->Name);
        if (_stricmp(name, dll_name) != 0)
            continue;

        // OriginalFirstThunk guarda os nomes; FirstThunk guarda os enderecos (a
        // IAT que vamos patchar). Alguns binarios nao tem OriginalFirstThunk.
        auto* orig = reinterpret_cast<IMAGE_THUNK_DATA*>(
            reinterpret_cast<BYTE*>(base) +
            (imports->OriginalFirstThunk ? imports->OriginalFirstThunk : imports->FirstThunk));
        auto* iat = reinterpret_cast<IMAGE_THUNK_DATA*>(
            reinterpret_cast<BYTE*>(base) + imports->FirstThunk);

        for (; orig->u1.AddressOfData != 0; ++orig, ++iat) {
            if (orig->u1.Ordinal & IMAGE_ORDINAL_FLAG)
                continue;  // importado por ordinal, sem nome
            auto* by_name = reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(
                reinterpret_cast<BYTE*>(base) + orig->u1.AddressOfData);
            if (strcmp(reinterpret_cast<const char*>(by_name->Name), import_name) == 0)
                return reinterpret_cast<void**>(&iat->u1.Function);
        }
    }
    return nullptr;
}

bool write_slot(void** slot, void* value) {
    DWORD old = 0;
    if (!VirtualProtect(slot, sizeof(void*), PAGE_READWRITE, &old))
        return false;
    *slot = value;
    DWORD ignore = 0;
    VirtualProtect(slot, sizeof(void*), old, &ignore);
    return true;
}

}  // namespace

void* patch(HMODULE module, const char* dll_name, const char* import_name, void* replacement) {
    if (module == nullptr)
        module = GetModuleHandleW(nullptr);
    void** slot = find_iat_slot(module, dll_name, import_name);
    if (slot == nullptr)
        return nullptr;
    void* original = *slot;
    if (!write_slot(slot, replacement))
        return nullptr;
    return original;
}

bool unpatch(HMODULE module, const char* dll_name, const char* import_name, void* original) {
    if (module == nullptr)
        module = GetModuleHandleW(nullptr);
    void** slot = find_iat_slot(module, dll_name, import_name);
    if (slot == nullptr)
        return false;
    return write_slot(slot, original);
}

}  // namespace draftsage::iat
