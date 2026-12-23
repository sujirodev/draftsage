// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "cef_version.h"

#include <windows.h>

#include <string>

#include "context.h"
#include "include/cef_version.h"
#include "include/cef_api_hash.h"
#include "version_gate.h"

namespace draftsage::core {

namespace {
using VersionInfoFn = int (*)(int);
using ApiHashFn = const char* (*)(int);
}  // namespace

bool check_cef_gate() {
    auto& c = ctx();

    HMODULE libcef = GetModuleHandleW(L"libcef.dll");
    if (!libcef) {
        c.status.cef_supported = false;
        c.status.last_error = "libcef.dll nao carregado";
        return false;
    }

    auto version_info = reinterpret_cast<VersionInfoFn>(GetProcAddress(libcef, "cef_version_info"));
    auto api_hash = reinterpret_cast<ApiHashFn>(GetProcAddress(libcef, "cef_api_hash"));
    if (!version_info || !api_hash) {
        c.status.cef_supported = false;
        c.status.last_error = "exports de versao do CEF ausentes";
        return false;
    }

    const int major = version_info(0);
    const int minor = version_info(1);
    const int patch = version_info(2);
    const char* hash = api_hash(0);
    const std::string observed_hash = hash ? hash : "";

    c.status.cef_major = major;
    c.status.cef_version =
        std::to_string(major) + "." + std::to_string(minor) + "." + std::to_string(patch);

    const auto verdict =
        check_cef_version(major, observed_hash, CEF_VERSION_MAJOR, CEF_API_HASH_PLATFORM);
    c.status.cef_supported = verdict.supported;
    if (!verdict.supported)
        c.status.last_error = verdict.reason;
    return verdict.supported;
}

}  // namespace draftsage::core
