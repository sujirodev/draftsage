// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "win_support.h"

#include <windows.h>
#include <shlobj.h>

#include <ctime>

namespace draftsage::win {

std::filesystem::path local_appdata_root() {
    PWSTR raw = nullptr;
    if (SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, nullptr, &raw) != S_OK) {
        if (raw) CoTaskMemFree(raw);
        return {};
    }
    std::filesystem::path p(raw);
    CoTaskMemFree(raw);
    return p / "draftsage";
}

std::optional<std::string> read_file(const std::filesystem::path& p) {
    HANDLE h = CreateFileW(p.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE)
        return std::nullopt;
    LARGE_INTEGER size{};
    if (!GetFileSizeEx(h, &size) || size.QuadPart > (64 * 1024 * 1024)) {
        CloseHandle(h);
        return std::nullopt;
    }
    std::string out(static_cast<size_t>(size.QuadPart), '\0');
    DWORD read = 0;
    size_t total = 0;
    while (total < out.size()) {
        if (!ReadFile(h, out.data() + total, static_cast<DWORD>(out.size() - total), &read, nullptr) ||
            read == 0)
            break;
        total += read;
    }
    CloseHandle(h);
    out.resize(total);
    return out;
}

bool write_file_atomic(const std::filesystem::path& p, const std::string& content) {
    std::error_code ec;
    std::filesystem::create_directories(p.parent_path(), ec);

    std::filesystem::path tmp = p;
    tmp += L".tmp";

    HANDLE h = CreateFileW(tmp.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                           FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE)
        return false;
    DWORD written = 0;
    bool ok = content.empty() ||
              (WriteFile(h, content.data(), static_cast<DWORD>(content.size()), &written, nullptr) &&
               written == content.size());
    FlushFileBuffers(h);
    CloseHandle(h);
    if (!ok) {
        DeleteFileW(tmp.c_str());
        return false;
    }
    if (!MoveFileExW(tmp.c_str(), p.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        DeleteFileW(tmp.c_str());
        return false;
    }
    return true;
}

void append_line(const std::filesystem::path& p, const std::string& line) {
    std::error_code ec;
    std::filesystem::create_directories(p.parent_path(), ec);
    HANDLE h = CreateFileW(p.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr,
                           OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE)
        return;
    std::string data = line;
    data += "\r\n";
    DWORD written = 0;
    SetFilePointer(h, 0, nullptr, FILE_END);
    WriteFile(h, data.data(), static_cast<DWORD>(data.size()), &written, nullptr);
    CloseHandle(h);
}

std::string now_iso8601() {
    SYSTEMTIME st{};
    GetSystemTime(&st);
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%04u-%02u-%02uT%02u:%02u:%02uZ", st.wYear, st.wMonth, st.wDay,
                  st.wHour, st.wMinute, st.wSecond);
    return buf;
}

std::filesystem::path module_path(void* hmodule) {
    wchar_t buf[MAX_PATH * 2]{};
    DWORD n = GetModuleFileNameW(reinterpret_cast<HMODULE>(hmodule), buf, _countof(buf));
    if (n == 0)
        return {};
    return std::filesystem::path(buf, buf + n);
}

}  // namespace draftsage::win
