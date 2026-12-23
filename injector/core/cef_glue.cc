// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
#include "cef_glue.h"

#include <windows.h>

#include <cstdlib>
#include <cstring>

// Conversoes UTF-8 <-> UTF-16 por Win32, para nao depender das funcoes de
// string exportadas pelo libcef (ADR-003: sem link com libcef.lib).
namespace draftsage::cef {

void free_userfree(cef_string_userfree_t s) {
    if (!s)
        return;
    using FreeFn = void (*)(cef_string_userfree_t);
    static FreeFn fn = []() -> FreeFn {
        HMODULE libcef = GetModuleHandleW(L"libcef.dll");
        return libcef ? reinterpret_cast<FreeFn>(
                            GetProcAddress(libcef, "cef_string_userfree_utf16_free"))
                      : nullptr;
    }();
    if (fn)
        fn(s);
}

std::string to_utf8(const cef_string_t* s) {
    if (!s || !s->str || s->length == 0)
        return {};
    const int need = WideCharToMultiByte(CP_UTF8, 0, reinterpret_cast<const wchar_t*>(s->str),
                                         static_cast<int>(s->length), nullptr, 0, nullptr, nullptr);
    if (need <= 0)
        return {};
    std::string out(static_cast<size_t>(need), '\0');
    WideCharToMultiByte(CP_UTF8, 0, reinterpret_cast<const wchar_t*>(s->str),
                        static_cast<int>(s->length), out.data(), need, nullptr, nullptr);
    return out;
}

std::u16string to_utf16(const std::string& s) {
    if (s.empty())
        return {};
    const int need =
        MultiByteToWideChar(CP_UTF8, 0, s.c_str(), static_cast<int>(s.size()), nullptr, 0);
    if (need <= 0)
        return {};
    std::u16string out(static_cast<size_t>(need), u'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), static_cast<int>(s.size()),
                        reinterpret_cast<wchar_t*>(out.data()), need);
    return out;
}

namespace {
void free_owned(char16* p) {
    std::free(p);
}
}  // namespace

OwnedStr::OwnedStr(const std::string& utf8) {
    const std::u16string u16 = to_utf16(utf8);
    const size_t n = u16.size();
    auto* buf = static_cast<char16*>(std::malloc((n + 1) * sizeof(char16)));
    if (!buf) {
        value.str = nullptr;
        value.length = 0;
        value.dtor = nullptr;
        return;
    }
    std::memcpy(buf, u16.c_str(), n * sizeof(char16));
    buf[n] = 0;
    value.str = buf;
    value.length = n;
    value.dtor = free_owned;
}

OwnedStr::~OwnedStr() {
    if (value.dtor && value.str)
        value.dtor(value.str);
}

}  // namespace draftsage::cef
