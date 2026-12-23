# draftsage injetor - assinatura pos-build (Authenticode).
#
# Nesta fase (Build) a assinatura NAO e aplicada: nao ha certificado comercial
# (V-10 / OQ-07) e o injetor nao e ativado no registro. Este arquivo existe como
# ponto de extensao: quando houver certificado, defina DRAFTSAGE_SIGN=ON e as
# variaveis abaixo, e os binarios serao assinados com signtool + timestamp.
#
#   cmake --preset windows-x64-release -DDRAFTSAGE_SIGN=ON \
#         -DDRAFTSAGE_SIGN_PFX=caminho.pfx -DDRAFTSAGE_SIGN_TS=http://timestamp...
#
# Sem DRAFTSAGE_SIGN, este arquivo e um no-op.

if(NOT DRAFTSAGE_SIGN)
  return()
endif()

find_program(SIGNTOOL signtool)
if(NOT SIGNTOOL)
  message(WARNING "DRAFTSAGE_SIGN=ON mas signtool nao encontrado; pulando assinatura")
  return()
endif()

foreach(tgt draftsage-boot draftsage-core)
  add_custom_command(TARGET ${tgt} POST_BUILD
    COMMAND "${SIGNTOOL}" sign /fd SHA256
            /f "${DRAFTSAGE_SIGN_PFX}"
            /tr "${DRAFTSAGE_SIGN_TS}" /td SHA256
            "$<TARGET_FILE:${tgt}>"
    VERBATIM)
endforeach()
