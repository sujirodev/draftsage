# draftsage injetor (etapa 3). Fork enxuto do core do Pengu (MIT).
# C++20, MSVC, x64, CRT estatico (/MT). Ver spec 03 e THIRD_PARTY_NOTICES.md.
cmake_minimum_required(VERSION 3.25)

file(READ "${CMAKE_CURRENT_SOURCE_DIR}/VERSION" DRAFTSAGE_VERSION)
string(STRIP "${DRAFTSAGE_VERSION}" DRAFTSAGE_VERSION)

project(draftsage_injector VERSION ${DRAFTSAGE_VERSION} LANGUAGES C CXX)

if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
  message(FATAL_ERROR "draftsage injetor so compila x64")
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_C_STANDARD 11)

# CRT estatico (RNF-03): o client sempre abre, sem redistribuivel.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

# Versao em formato de virgulas para o FileVersion.
string(REPLACE "." ";" _ver_parts "${DRAFTSAGE_VERSION}")
list(LENGTH _ver_parts _ver_len)
while(_ver_len LESS 4)
  list(APPEND _ver_parts "0")
  list(LENGTH _ver_parts _ver_len)
endwhile()
string(REPLACE ";" "," DRAFTSAGE_VER_COMMA "${_ver_parts}")

# -----------------------------------------------------------------------------
# Opcoes de compilacao conformes (RNF-06).
add_library(draftsage_flags INTERFACE)
target_compile_options(draftsage_flags INTERFACE
  $<$<COMPILE_LANGUAGE:CXX>:/permissive-> /W4 /sdl /guard:cf /EHsc /utf-8 /Zc:__cplusplus)
target_link_options(draftsage_flags INTERFACE /guard:cf)

# -----------------------------------------------------------------------------
# MinHook (vendorizado, BSD-2-Clause).
file(GLOB MINHOOK_SRC "${CMAKE_CURRENT_SOURCE_DIR}/vendor/minhook/src/*.c"
                      "${CMAKE_CURRENT_SOURCE_DIR}/vendor/minhook/src/hde/*.c")
add_library(minhook STATIC ${MINHOOK_SRC})
target_include_directories(minhook PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/vendor/minhook/include")
target_compile_options(minhook PRIVATE /W0)

# -----------------------------------------------------------------------------
# Logica pura (sem CEF, sem Win32): usada por boot, core e pelos testes.
add_library(draftsage_pure STATIC
  common/mime.cc
  common/scheme_path.cc
  common/bridge_config.cc
  common/breaker.cc
  common/version_gate.cc
  common/active_pointer.cc
  common/json_min.cc
  common/status_json.cc
  common/plugins.cc)
target_include_directories(draftsage_pure PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/common")
target_link_libraries(draftsage_pure PRIVATE draftsage_flags)

# Suporte Win32 compartilhado (nao entra nos testes).
add_library(draftsage_win STATIC
  common/win_support.cc
  common/remote_inject.cc)
target_include_directories(draftsage_win PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/common")
target_link_libraries(draftsage_win PRIVATE draftsage_flags PUBLIC Shell32 Ole32 Psapi)

# -----------------------------------------------------------------------------
# Testes das partes puras (ctest, sem framework externo).
enable_testing()
add_executable(injector_tests tests/test_main.cc)
target_link_libraries(injector_tests PRIVATE draftsage_pure draftsage_flags)
add_test(NAME injector_tests COMMAND injector_tests)

# Checagem de ACL do core (Win32, usa o disco).
add_executable(trust_tests tests/test_trust.cc boot/trust.cc)
target_include_directories(trust_tests PRIVATE boot)
target_link_libraries(trust_tests PRIVATE draftsage_flags Advapi32)
add_test(NAME trust_tests COMMAND trust_tests)

# -----------------------------------------------------------------------------
# version.rc por alvo.
function(add_version_rc out target desc)
  set(DRAFTSAGE_TARGET "${target}")
  set(DRAFTSAGE_DESC "${desc}")
  configure_file("${CMAKE_CURRENT_SOURCE_DIR}/cmake/version.rc.in"
                 "${CMAKE_CURRENT_BINARY_DIR}/${target}.rc" @ONLY)
  set(${out} "${CMAKE_CURRENT_BINARY_DIR}/${target}.rc" PARENT_SCOPE)
endfunction()

# -----------------------------------------------------------------------------
# boot.dll (alvo do IFEO via rundll32 #6000).
add_version_rc(BOOT_RC draftsage-boot "draftsage boot (bootstrap IFEO)")
add_library(draftsage-boot SHARED
  boot/dllmain.cc
  boot/bootstrap.cc
  boot/runtime.cc
  boot/trust.cc
  boot/log.cc
  boot/boot.def
  ${BOOT_RC})
set_target_properties(draftsage-boot PROPERTIES OUTPUT_NAME "draftsage-boot" PREFIX "")
target_include_directories(draftsage-boot PRIVATE boot)
target_link_libraries(draftsage-boot PRIVATE draftsage_pure draftsage_win draftsage_flags Advapi32)

# -----------------------------------------------------------------------------
# preload.g.h gerado de preload.js (dependencia do build, RNF/CA-11).
set(PRELOAD_GEN "${CMAKE_CURRENT_BINARY_DIR}/generated")
set(PRELOAD_HEADER "${PRELOAD_GEN}/preload.g.h")
add_custom_command(
  OUTPUT "${PRELOAD_HEADER}"
  COMMAND ${CMAKE_COMMAND}
          -DIN=${CMAKE_CURRENT_SOURCE_DIR}/core/preload/preload.js
          -DOUT=${PRELOAD_HEADER}
          -DVER=${DRAFTSAGE_VERSION}
          -P ${CMAKE_CURRENT_SOURCE_DIR}/cmake/embed_preload.cmake
  DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/core/preload/preload.js
          ${CMAKE_CURRENT_SOURCE_DIR}/cmake/embed_preload.cmake
  COMMENT "Gerando preload.g.h")
add_custom_target(preload_header DEPENDS "${PRELOAD_HEADER}")

# -----------------------------------------------------------------------------
# core.dll (hooks do CEF, scheme, preload).
add_version_rc(CORE_RC draftsage-core "draftsage core (hooks CEF)")
add_library(draftsage-core SHARED
  core/dllmain.cc
  core/context.cc
  core/cef_glue.cc
  core/cef_version.cc
  core/hooks/iat.cc
  core/hooks/process.cc
  core/browser/browser.cc
  core/scheme/scheme.cc
  core/renderer/renderer.cc
  "${PRELOAD_HEADER}"
  ${CORE_RC})
add_dependencies(draftsage-core preload_header)
set_target_properties(draftsage-core PROPERTIES OUTPUT_NAME "draftsage-core" PREFIX "")
target_compile_definitions(draftsage-core PRIVATE DRAFTSAGE_VERSION="${DRAFTSAGE_VERSION}")
target_include_directories(draftsage-core PRIVATE
  core core/hooks core/browser core/scheme core/renderer
  "${CMAKE_CURRENT_SOURCE_DIR}/cef"   # headers CEF referenciados como include/...
  "${PRELOAD_GEN}")
target_link_libraries(draftsage-core PRIVATE
  draftsage_pure draftsage_win minhook draftsage_flags Shell32 Ole32 Psapi Bcrypt)

# Assinatura pos-build opcional (nao obrigatoria nesta fase; ver sign.cmake).
include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/sign.cmake" OPTIONAL)
