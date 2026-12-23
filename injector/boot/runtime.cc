// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "runtime.h"

#include <windows.h>
#include <shlobj.h>

#include "active_pointer.h"
#include "breaker.h"
#include "log.h"
#include "trust.h"
#include "win_support.h"

namespace draftsage::runtime {

namespace {

std::filesystem::path program_files() {
    PWSTR raw = nullptr;
    if (SHGetKnownFolderPath(FOLDERID_ProgramFiles, 0, nullptr, &raw) != S_OK) {
        if (raw) CoTaskMemFree(raw);
        return {};
    }
    std::filesystem::path p(raw);
    CoTaskMemFree(raw);
    return p;
}

}  // namespace

Decision resolve() {
    Decision passthrough;

    const auto root = win::local_appdata_root();
    if (root.empty()) {
        boot_log::write("nao foi possivel resolver %%LOCALAPPDATA%%; passthrough");
        return passthrough;
    }
    const auto runtime_dir = root / "runtime";

    // RF-06: kill switch.
    std::error_code ec;
    if (std::filesystem::exists(runtime_dir / "disabled", ec)) {
        boot_log::write("kill switch runtime\\disabled presente; passthrough");
        return passthrough;
    }

    // RF-04: ponteiro active.
    const auto active_raw = win::read_file(runtime_dir / "active");
    if (!active_raw) {
        boot_log::write("runtime\\active ausente; passthrough");
        return passthrough;
    }
    const auto versions_root = program_files() / "draftsage" / "versions";
    const auto active = validate_active(*active_raw, versions_root);
    if (active.status != ActiveStatus::kOk) {
        boot_log::write("runtime\\active invalido (status=%d); passthrough",
                        static_cast<int>(active.status));
        return passthrough;
    }

    const auto core_dll = active.version_dir / "draftsage-core.dll";

    // RF-05 / V-10: integridade do core (ACL de admin).
    const auto verdict = trust::verify_core(core_dll);
    if (verdict != trust::Verdict::kTrusted) {
        boot_log::write("core recusado: %s; passthrough", trust::verdict_text(verdict));
        return passthrough;
    }

    // RF-07: circuit breaker.
    const auto state_path = runtime_dir / "boot-state.json";
    BreakerState state = parse_breaker(win::read_file(state_path).value_or("{}"));
    const auto decision = decide_launch(state);
    if (!decision.should_inject) {
        boot_log::write("circuit breaker disparado (%d/%d falhas); passthrough",
                        state.consecutive_failures, state.max_failures);
        return passthrough;
    }
    // Incrementa antes de injetar; o core zera ao reportar saude.
    win::write_file_atomic(state_path, serialize_breaker(decision.next, win::now_iso8601()));

    Decision go;
    go.inject = true;
    go.core_dll = core_dll;
    return go;
}

}  // namespace draftsage::runtime
