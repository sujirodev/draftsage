// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - bindings minimos da API C do CEF.
//
// Derivado de PenguLoader (MIT), core/src/pengu.h (CefRefCount e o literal _s).
// Copyright (c) 2024 Pengu Loader. Ver THIRD_PARTY_NOTICES.md.
//
// So o necessario para a v1 enxuta: contagem de referencia para os handlers
// CAPI e conversao de cef_string_t. Sem metaprogramacao de bind de metodo
// (os handlers atribuem os ponteiros de funcao direto, com self por cast).
#pragma once

#include <atomic>
#include <cstddef>
#include <string>

// LCUX usa strings CEF em UTF-16.
#define CEF_STRING_TYPE_UTF16 1
#include "include/internal/cef_string.h"
#include "include/capi/cef_base_capi.h"

namespace draftsage::cef {

// Contagem de referencia para objetos CAPI do CEF (cef_*_t). Derivado do
// CefRefCount do Pengu (MIT).
template <typename T>
struct RefCount : public T {
    template <typename U>
    explicit RefCount(const U*) noexcept : T{}, ref_(1) {
        T::base.size = sizeof(U);
        T::base.add_ref = _add_ref;
        T::base.release = _release;
        T::base.has_one_ref = _has_one_ref;
        T::base.has_at_least_one_ref = _has_at_least_one_ref;
        self_delete_ = [](void* self) noexcept { delete static_cast<U*>(self); };
    }

private:
    void (*self_delete_)(void*);
    std::atomic<size_t> ref_;

    static void CEF_CALLBACK _add_ref(cef_base_ref_counted_t* b) noexcept {
        ++reinterpret_cast<RefCount*>(b)->ref_;
    }
    static int CEF_CALLBACK _release(cef_base_ref_counted_t* b) noexcept {
        auto* self = reinterpret_cast<RefCount*>(b);
        if (--self->ref_ == 0) {
            self->self_delete_(b);
            return 1;
        }
        return 0;
    }
    static int CEF_CALLBACK _has_one_ref(cef_base_ref_counted_t* b) noexcept {
        return reinterpret_cast<RefCount*>(b)->ref_ == 1;
    }
    static int CEF_CALLBACK _has_at_least_one_ref(cef_base_ref_counted_t* b) noexcept {
        return reinterpret_cast<RefCount*>(b)->ref_ > 0;
    }
};

// Libera uma cef_string_userfree_t (ex.: retorno de get_url/get_header_by_name)
// chamando a funcao do proprio libcef resolvida por GetProcAddress, para nao
// liberar memoria de outro heap com o CRT estatico nosso.
void free_userfree(cef_string_userfree_t s);

// Converte cef_string_t (UTF-16) para std::string UTF-8.
std::string to_utf8(const cef_string_t* s);

// Converte std::string UTF-8 para std::u16string.
std::u16string to_utf16(const std::string& s);

// cef_string_t de copia propria (dtor copia). Use forward() para transferir.
struct OwnedStr {
    cef_string_t value{};
    explicit OwnedStr(const std::string& utf8);
    ~OwnedStr();
    OwnedStr(const OwnedStr&) = delete;
    OwnedStr& operator=(const OwnedStr&) = delete;
};

// Literal UTF-16 para cef_string_t temporario (nao possui a memoria).
inline cef_string_t lit(const char16_t* s, size_t l) {
    return cef_string_t{(char16*)s, l, nullptr};
}

}  // namespace draftsage::cef

// Operador de literal: u"texto"_s -> cef_string_t temporario.
inline cef_string_t operator""_s(const char16_t* s, size_t l) {
    return cef_string_t{(char16*)s, l, nullptr};
}
