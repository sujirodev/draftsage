// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "context.h"

#include "breaker.h"
#include "win_support.h"

namespace draftsage::core {

Context& ctx() {
    static Context c;
    return c;
}

void init_context(HMODULE self) {
    auto& c = ctx();
    c.self_module = self;
    c.self_path = win::module_path(self);
    c.version_dir = c.self_path.parent_path();
    c.panel_root = c.version_dir / "panel";
    c.local_appdata = win::local_appdata_root();
}

void flush_status() {
    auto& c = ctx();
    if (c.local_appdata.empty())
        return;
    const auto runtime_dir = c.local_appdata / "runtime";
    win::write_file_atomic(runtime_dir / "injector-status.json",
                           serialize_status(c.status, win::now_iso8601()));

    // Saude = os hooks essenciais do processo browser subiram. Zera o breaker.
    if (c.status.cef_supported && c.status.iat_browser && c.status.scheme) {
        const auto state_path = runtime_dir / "boot-state.json";
        if (auto raw = win::read_file(state_path)) {
            const auto healthy_state = healthy(parse_breaker(*raw));
            win::write_file_atomic(state_path,
                                   serialize_breaker(healthy_state, win::now_iso8601()));
        }
    }
}

}  // namespace draftsage::core
