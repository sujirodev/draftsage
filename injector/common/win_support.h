// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - utilitarios Win32 compartilhados por boot e core.
// (Nao entra no executavel de teste; depende de Win32.)
#pragma once

#include <filesystem>
#include <optional>
#include <string>

namespace draftsage::win {

// %LOCALAPPDATA%\draftsage (dados por usuario, C-03). Vazio em falha.
std::filesystem::path local_appdata_root();

// Le um arquivo inteiro como string de bytes. nullopt se nao existir/abrir.
std::optional<std::string> read_file(const std::filesystem::path& p);

// Grava atomico: escreve em arquivo temp no mesmo diretorio e MoveFileEx.
bool write_file_atomic(const std::filesystem::path& p, const std::string& content);

// Anexa uma linha ao arquivo de log (cria diretorio e arquivo se preciso).
void append_line(const std::filesystem::path& p, const std::string& line);

// Timestamp ISO 8601 UTC, ex.: "2026-12-22T19:02:13Z".
std::string now_iso8601();

// Caminho completo do modulo (DLL/EXE) a partir do seu HMODULE.
std::filesystem::path module_path(void* hmodule);

}  // namespace draftsage::win
