// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - injecao de DLL e chamada do init remoto.
// Usado pelo boot (injeta no LeagueClientUx) e pelo core (injeta nos renderers).
// A inicializacao do core roda fora do loader lock: a DLL e carregada por
// LoadLibraryW (DllMain minimo) e so depois o export de init e chamado por uma
// segunda thread remota (ADR-004, pitfall 8.4 do HMODULE truncado).
#pragma once

#include <windows.h>

#include <filesystem>

namespace draftsage::remote {

// VirtualAllocEx + WriteProcessMemory + CreateRemoteThread(LoadLibraryW).
// Timeout 10 s (RNF-04). dll vazio = false. true se LoadLibraryW remoto retornou
// modulo valido.
bool inject(HANDLE process, const std::filesystem::path& dll);

// Chama `export_name` (assinatura int(void)) da `dll` ja carregada em `process`,
// numa thread remota fora do loader lock. Resolve a base remota por
// EnumProcessModulesEx e o RVA do export lendo a DLL local. Timeout 10 s.
// true se a thread rodou ate o fim.
bool call_init(HANDLE process, const std::filesystem::path& dll, const char* export_name);

}  // namespace draftsage::remote
