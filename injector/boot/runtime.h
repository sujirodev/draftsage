// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - resolucao do runtime do boot (RF-04, RF-06, RF-07).
// Le runtime\disabled, runtime\active e runtime\boot-state.json e decide se
// injeta o core ou faz passthrough. Toda recusa vai para boot.log.
#pragma once

#include <filesystem>

namespace draftsage::runtime {

struct Decision {
    bool inject = false;
    std::filesystem::path core_dll;  // valido so quando inject == true
};

// Decide o lancamento atual. Nunca lanca excecao; qualquer problema vira
// passthrough (inject == false), garantindo que o client sempre abra (RNF-01).
Decision resolve();

}  // namespace draftsage::runtime
