# draftsage injetor - gera preload.g.h (array C) a partir de preload.js.
# Substitui @DRAFTSAGE_VERSION@ e embute os bytes em hex (sem problemas de escape).
# Uso: cmake -DIN=<preload.js> -DOUT=<preload.g.h> -DVER=<x.y.z> -P embed_preload.cmake

if(NOT DEFINED IN OR NOT DEFINED OUT OR NOT DEFINED VER)
  message(FATAL_ERROR "embed_preload: faltam IN, OUT ou VER")
endif()

file(READ "${IN}" content)
string(REPLACE "@DRAFTSAGE_VERSION@" "${VER}" content "${content}")

set(tmp "${OUT}.src")
file(WRITE "${tmp}" "${content}")
file(READ "${tmp}" hex HEX)
file(REMOVE "${tmp}")

string(LENGTH "${hex}" hexlen)
math(EXPR bytes "${hexlen} / 2")

set(body "")
set(i 0)
set(col 0)
while(i LESS hexlen)
  string(SUBSTRING "${hex}" ${i} 2 byte)
  set(body "${body}0x${byte},")
  math(EXPR col "${col} + 1")
  if(col EQUAL 16)
    set(body "${body}\n  ")
    set(col 0)
  endif()
  math(EXPR i "${i} + 2")
endwhile()

file(WRITE "${OUT}"
"// Gerado automaticamente a partir de core/preload/preload.js. Nao editar.
#pragma once
#include <cstddef>
static const unsigned char kPreloadScript[] = {
  ${body}
};
static const size_t kPreloadScriptSize = ${bytes};
")
