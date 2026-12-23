// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "trust.h"

#include <windows.h>
#include <aclapi.h>
#include <sddl.h>

namespace draftsage::trust {

namespace {

// Mascaras que representam poder de modificar a DLL/pasta.
constexpr DWORD kWriteMask = FILE_WRITE_DATA | FILE_APPEND_DATA | FILE_WRITE_EA |
                             FILE_WRITE_ATTRIBUTES | FILE_DELETE_CHILD | WRITE_DAC |
                             WRITE_OWNER | DELETE | GENERIC_WRITE | GENERIC_ALL;

// Allowlist: so SYSTEM, Administradores e TrustedInstaller podem ter escrita ou
// ser donos. Qualquer outro SID (Users, Everyone, o SID do proprio usuario,
// OWNER RIGHTS...) com escrita deixa um processo sem elevacao trocar a DLL.
bool is_admin_principal(PSID sid) {
    for (WELL_KNOWN_SID_TYPE type : {WinLocalSystemSid, WinBuiltinAdministratorsSid}) {
        BYTE buf[SECURITY_MAX_SID_SIZE];
        DWORD size = sizeof(buf);
        if (CreateWellKnownSid(type, nullptr, buf, &size) && EqualSid(sid, buf))
            return true;
    }
    PSID ti = nullptr;
    bool is_ti = false;
    if (ConvertStringSidToSidW(L"S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464",
                               &ti)) {
        is_ti = EqualSid(sid, ti) != FALSE;
        LocalFree(ti);
    }
    return is_ti;
}

// Verifica dono e DACL do caminho: recusa se um principal fora da allowlist e
// dono (dono tem WRITE_DAC implicito) ou recebe escrita numa ACE que vale para o
// proprio objeto.
Verdict check_path_acl(const std::filesystem::path& p) {
    PSECURITY_DESCRIPTOR sd = nullptr;
    PACL dacl = nullptr;
    PSID owner = nullptr;
    DWORD rc = GetNamedSecurityInfoW(p.c_str(), SE_FILE_OBJECT,
                                     OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
                                     &owner, nullptr, &dacl, nullptr, &sd);
    if (rc != ERROR_SUCCESS || dacl == nullptr || owner == nullptr) {
        if (sd) LocalFree(sd);
        // DACL nula = acesso irrestrito; tratar como nao confiavel.
        return Verdict::kError;
    }

    Verdict verdict = is_admin_principal(owner) ? Verdict::kTrusted : Verdict::kWritableByNonAdmin;
    for (WORD i = 0; verdict == Verdict::kTrusted && i < dacl->AceCount; ++i) {
        LPVOID ace_raw = nullptr;
        if (!GetAce(dacl, i, &ace_raw))
            continue;
        auto* header = reinterpret_cast<ACE_HEADER*>(ace_raw);
        if (header->AceType != ACCESS_ALLOWED_ACE_TYPE || (header->AceFlags & INHERIT_ONLY_ACE))
            continue;
        auto* ace = reinterpret_cast<ACCESS_ALLOWED_ACE*>(ace_raw);
        PSID sid = &ace->SidStart;
        if ((ace->Mask & kWriteMask) != 0 && !is_admin_principal(sid))
            verdict = Verdict::kWritableByNonAdmin;
    }
    LocalFree(sd);
    return verdict;
}

}  // namespace

Verdict verify_core(const std::filesystem::path& core_dll) {
    std::error_code ec;
    if (!std::filesystem::exists(core_dll, ec) || !std::filesystem::is_regular_file(core_dll, ec))
        return Verdict::kMissing;

    // Checa o diretorio da versao e o arquivo. Qualquer um gravavel por nao-admin
    // recusa a injecao (fail-safe: client abre limpo).
    Verdict dir_v = check_path_acl(core_dll.parent_path());
    if (dir_v != Verdict::kTrusted)
        return dir_v;
    return check_path_acl(core_dll);
}

const char* verdict_text(Verdict v) {
    switch (v) {
        case Verdict::kTrusted: return "confiavel";
        case Verdict::kWritableByNonAdmin: return "pasta do core gravavel por nao-admin";
        case Verdict::kMissing: return "core ausente";
        case Verdict::kError: return "nao foi possivel ler a ACL do core";
    }
    return "desconhecido";
}

}  // namespace draftsage::trust
