# draftsage injetor (etapa 3)

Carregador de UI que injeta o painel (etapa 2) dentro do client do League of
Legends (processos `LeagueClientUx.exe` e `LeagueClientUxRender.exe
--type=renderer`), sobre CEF 108. Fork enxuto do core do PenguLoader (MIT).
Especificacao: `../docs/specs/03-injetor.md` e contratos em
`../docs/specs/00-visao-geral.md`.

## Binarios

- `draftsage-boot.dll`: alvo do IFEO via `rundll32 ..., #6000`. Lanca o client
  suspenso, remove o debug object, resolve o runtime (`active`/`disabled`/
  `boot-state.json`), verifica a integridade do core e injeta. Falha segura: se
  algo der errado o client abre normal, sem injecao (nunca abre MessageBox).
- `draftsage-core.dll`: hooks de IAT dos 4 exports do libcef, hook de
  `CreateProcessW` (MinHook), scheme `https://draftsage/` servindo o painel e a
  rota `_bridge/config`, e o preload que expoe `window.__draftsageHost` e carrega
  o painel como modulo ESM (contrato `init`/`load` do Pengu).

## Build

Pre-requisitos: MSVC (vcvars64), CMake >= 3.25, Ninja. Da raiz do repo:

```
pwsh scripts/build-injector.ps1            # Release + testes
pwsh scripts/build-injector.ps1 -Config Debug
```

Ou direto (com o ambiente MSVC ja carregado):

```
cd injector
cmake --preset windows-x64-release
cmake --build --preset windows-x64-release
ctest --preset windows-x64-release
```

Os binarios ficam em `injector/build/<preset>/`.

## Dependencias vendorizadas

- `cef/` - headers C do CEF 108 (branch 5359). Sem link com `libcef.lib`
  (ADR-003); os simbolos sao resolvidos por `GetProcAddress`/IAT em runtime.
- `vendor/minhook/` - MinHook 1.3.4 (hook de `CreateProcessW`, ADR-002).

Origem do fork: PenguLoader commit `960219f` (branch `feat/app-hub`).
Licencas em `THIRD_PARTY_NOTICES.md`.

## Testes

`injector_tests` (ctest) cobre as partes puras: resolucao de caminho do scheme e
anti path-traversal, MIME, parse do `bridge.json`, circuit breaker, gate de
versao do CEF, validacao do ponteiro `active` e serializacao do status.

## Aviso

O build nao ativa o injetor no registro (IFEO). A ativacao definitiva pertence a
etapa 4 (instalador); ate la, ativar/desativar em dev com
`scripts/injector-activate.ps1` e `scripts/injector-deactivate.ps1` (ver secao
Injetor do README da raiz). Um injetor de UI viola os ToS da Riot; o injetor em si nao faz
automacao (ver spec 03 secao 8).
