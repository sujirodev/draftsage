// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - hook por patch de IAT (ADR-003, RF-10).
// Troca a entrada da Import Address Table do modulo principal para um export do
// libcef.dll, guardando o original. Import ausente = no-op (retorna nullptr).
#pragma once

#include <windows.h>

namespace draftsage::iat {

// Substitui, na IAT de `module` (NULL = exe principal), a entrada importada de
// `dll_name` com nome `import_name`, por `replacement`. Retorna o ponteiro
// original, ou nullptr se o import nao existir (nada e alterado).
void* patch(HMODULE module, const char* dll_name, const char* import_name, void* replacement);

// Restaura a entrada para `original` (usado em teardown/testes). Retorna true
// se encontrou e restaurou.
bool unpatch(HMODULE module, const char* dll_name, const char* import_name, void* original);

}  // namespace draftsage::iat
