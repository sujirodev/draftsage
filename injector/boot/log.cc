// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "log.h"

#include <cstdarg>
#include <cstdio>
#include <string>

#include "win_support.h"

namespace draftsage::boot_log {

void write(const char* fmt, ...) {
    char buf[1024];
    va_list args;
    va_start(args, fmt);
    std::vsnprintf(buf, sizeof(buf), fmt, args);
    va_end(args);

    const auto root = win::local_appdata_root();
    if (root.empty())
        return;
    const std::string line = win::now_iso8601() + " " + buf;
    win::append_line(root / "logs" / "boot.log", line);
}

}  // namespace draftsage::boot_log
