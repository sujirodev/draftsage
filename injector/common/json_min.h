// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - leitor JSON minimo (so o que o injetor precisa).
// Extrai valores de chaves de nivel superior em JSON de confianca gravado por
// outras etapas do proprio projeto. Nao e um parser completo; logica pura.
#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace draftsage::json_min {

// Valor string da chave (decodifica \" \\ \/ \n \r \t \uXXXX basicos).
std::optional<std::string> get_string(const std::string& json, const std::string& key);

// Valor inteiro da chave.
std::optional<int64_t> get_int(const std::string& json, const std::string& key);

// Valor booleano da chave.
std::optional<bool> get_bool(const std::string& json, const std::string& key);

// Array de strings da chave (ex.: "enabled": ["a","b"]). Item que nao e string
// encerra a leitura com o que ja foi lido; chave ausente ou nao array = nullopt.
std::optional<std::vector<std::string>> get_string_array(const std::string& json,
                                                         const std::string& key);

// Escapa uma string para embutir em JSON (sem as aspas externas).
std::string escape(const std::string& raw);

}  // namespace draftsage::json_min
