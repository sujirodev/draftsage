// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - teste da checagem de ACL do core (boot/trust.cc, RF-05).
// Usa o disco: cria pastas temporarias com ACLs diferentes.
#include <windows.h>
#include <sddl.h>
#include <aclapi.h>

#include <cstdio>
#include <filesystem>
#include <fstream>

#include "trust.h"

using draftsage::trust::Verdict;
using draftsage::trust::verify_core;

static int g_failures = 0;

#define CHECK(cond)                                                      \
    do {                                                                 \
        if (!(cond)) {                                                   \
            ++g_failures;                                                \
            std::printf("FALHA %s:%d: %s\n", __FILE__, __LINE__, #cond); \
        }                                                                \
    } while (0)

static bool is_elevated() {
    HANDLE token = nullptr;
    TOKEN_ELEVATION e{};
    DWORD size = 0;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token))
        return false;
    const bool ok = GetTokenInformation(token, TokenElevation, &e, sizeof(e), &size) && e.TokenIsElevated;
    CloseHandle(token);
    return ok;
}

// Aplica SDDL (dono + DACL protegida) no caminho.
static bool apply_sddl(const std::filesystem::path& p, const wchar_t* sddl) {
    PSECURITY_DESCRIPTOR sd = nullptr;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, SDDL_REVISION_1, &sd, nullptr))
        return false;
    BOOL present = FALSE, defaulted = FALSE;
    PACL dacl = nullptr;
    PSID owner = nullptr;
    GetSecurityDescriptorDacl(sd, &present, &dacl, &defaulted);
    GetSecurityDescriptorOwner(sd, &owner, &defaulted);
    const DWORD rc = SetNamedSecurityInfoW(
        const_cast<wchar_t*>(p.c_str()), SE_FILE_OBJECT,
        OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION,
        owner, nullptr, dacl, nullptr);
    LocalFree(sd);
    return rc == ERROR_SUCCESS;
}

int main() {
    namespace fs = std::filesystem;
    const fs::path base = fs::temp_directory_path() / ("draftsage-trust-" + std::to_string(GetCurrentProcessId()));
    std::error_code ec;
    fs::remove_all(base, ec);

    // 1. Pasta do %TEMP%: o SID do proprio usuario tem escrita. A versao antiga
    //    (lista de grupos Users/Everyone) aceitava; a allowlist recusa.
    const fs::path user_dir = base / "user";
    fs::create_directories(user_dir);
    { std::ofstream(user_dir / "draftsage-core.dll") << "x"; }
    CHECK(verify_core(user_dir / "draftsage-core.dll") == Verdict::kWritableByNonAdmin);

    // 2. Core ausente.
    CHECK(verify_core(user_dir / "nao-existe.dll") == Verdict::kMissing);

    if (is_elevated()) {
        // 3. Layout protegido como Program Files: dono Administradores, escrita so
        //    para SYSTEM/Administradores, Users so leitura.
        const fs::path good = base / "good";
        fs::create_directories(good);
        { std::ofstream(good / "draftsage-core.dll") << "x"; }
        const wchar_t* kProtected = L"O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)";
        CHECK(apply_sddl(good / "draftsage-core.dll", L"O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;0x1200a9;;;BU)"));
        CHECK(apply_sddl(good, kProtected));
        CHECK(verify_core(good / "draftsage-core.dll") == Verdict::kTrusted);

        // 4. Mesma pasta, mas Users pode criar arquivos (como C:\ProgramData).
        CHECK(apply_sddl(good, L"O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)(A;CI;0x116;;;BU)"));
        CHECK(verify_core(good / "draftsage-core.dll") == Verdict::kWritableByNonAdmin);

        // 5. ACE inherit-only (CREATOR OWNER do Program Files) nao vale para o objeto.
        CHECK(apply_sddl(good, L"O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICIIO;FA;;;CO)"));
        CHECK(verify_core(good / "draftsage-core.dll") == Verdict::kTrusted);

        // Devolve escrita para conseguir apagar.
        apply_sddl(good, L"O:BAD:(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;WD)");
        apply_sddl(good / "draftsage-core.dll", L"O:BAD:(A;;FA;;;WD)");
    } else {
        std::printf("aviso: sem elevacao, casos com dono Administradores pulados\n");
    }

    fs::remove_all(base, ec);
    std::printf("trust: %d falhas\n", g_failures);
    return g_failures == 0 ? 0 : 1;
}
