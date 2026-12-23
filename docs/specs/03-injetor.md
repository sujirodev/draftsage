# Spec 03 - Injetor C++

Projeto: draftsage. Etapa 3 de 4 (daemon, painel, injetor, instalador).
Data: 2026-12-21. Portugues do Brasil. Sem emojis.

Base de pesquisa lida: `docs/decisao-de-stack.md`, `docs/pesquisa/injetor.md`,
`docs/pesquisa/riscos-e-politicas.md`, `docs/pesquisa/boas-praticas.md`,
`docs/pesquisa/projetos-existentes.md`. Codigo-fonte do Pengu (somente leitura) em
`<caminho-local>\pengu-src\pl` (branch `feat/app-hub`, commit 960219f, 2026-08-10).

Contratos entre etapas: `docs/specs/00-visao-geral.md` e a fonte unica da verdade (caminhos, valor do IFEO, ponteiro, `bridge.json`, `injector-status.json`, API de host `window.__draftsageHost`). Onde esta spec divergir dele, vale o 00. Em especial: o boot fica em `C:\ProgramData\draftsage\draftsage-boot.dll` e o core em `C:\Program Files\draftsage\versions\<x.y.z>\draftsage-core.dll` (C-02).

Convencoes desta spec:
- "a verificar" = nao confirmado na pesquisa nem nos insumos; nao implementar sem teste.
- Caminhos `%ProgramFiles%`, `%ProgramData%`, `%LOCALAPPDATA%` sao os do Windows 11.
- Referencias ao Pengu citam o arquivo original de onde o comportamento foi derivado.

---

## 1. Objetivo e escopo

### 1.1 Objetivo

Carregar o painel (etapa 2) dentro do client do League of Legends, no processo
`LeagueClientUx.exe` (browser CEF) e nos renderers `LeagueClientUxRender.exe --type=renderer`,
expondo ao painel uma API de host compativel com a de plugin do Pengu Loader, e entregando ao
painel a porta e o token da ponte local do daemon (etapa 1). O injetor e um carregador de UI:
nao contem logica de LCU, de builds nem de IA.

Produto: dois binarios nativos assinados.
- `draftsage-boot.dll`: estavel, raramente muda, alvo do IFEO.
- `draftsage-core.dll`: evolui, instala os hooks do CEF e serve o painel.

Decisao de arquitetura: Opcao A (fork enxuto do core do Pengu, branch `feat/app-hub`, MIT),
em dois binarios com ativacao por IFEO + rundll32 e hooks por IAT + MinHook. Ver ADR-001.

### 1.2 Escopo

- Ativacao por IFEO Debugger apontando para `boot.dll` via rundll32.
- Bootstrap: lancar `LeagueClientUx.exe` suspenso, remover o debug object, injetar o core,
  reparentar sob `LeagueClient.exe` (best effort), aguardar o client fechar.
- Separacao boot/core: boot le ponteiro por usuario, verifica integridade do core, injeta.
- Circuit breaker e kill switch (arquivo `disabled`).
- Hooks dos 4 exports do `libcef.dll`: `cef_initialize`, `cef_browser_host_create_browser`,
  `cef_request_context_create_context` (no LCUX), `cef_execute_process` (no renderer).
- Hook de `CreateProcessW` para injetar nos renderers.
- Gate de versao do CEF (major + hash de API + presenca dos exports).
- Scheme handler `https://draftsage/` servindo o painel do disco e a rota `_bridge/config`.
- Preload proprio pequeno que expoe `window.__draftsageHost` e carrega o painel.
- Status em arquivo JSON para daemon e instalador.
- Testes (doctest + fake libcef) e build reprodutivel (CMake + vcpkg).

### 1.3 Fora de escopo

- Qualquer automacao de jogo ou de champ select (fica no daemon, etapa 1).
- Qualquer codigo dentro de `League of Legends.exe`, do Riot Client ou do Vanguard.
- Lobby reveal, auto-dodge, leitura de memoria do jogo.
- Logica de LCU, builds, Claude: o injetor nunca fala com a LCU nem com a Anthropic.
- Transparencia/vibrancy, DevTools custom, remote debugging, proxy do Riot Client,
  captura de credenciais, super potato, PluginFS, hotkeys, dllproxy/symlink `version.dll`,
  macOS. Tudo removido do fork (ver boas praticas).
- Mudanca de escopo (2026-12-22): o carregamento de plugins da comunidade do Pengu 1.1.6
  saiu desta lista e esta na spec 06 (`06-plugins.md`): host `https://plugins/`, camada de
  compatibilidade no preload, toggles por plugin desligados por padrao, nonce exigido por
  `/_bridge/config` e `getBridgeConfig` fora do `window`. As APIs nativas acima continuam
  fora (no-op com aviso na camada de compatibilidade).
- Instalacao/escrita do IFEO em HKLM e empacotamento: pertencem a etapa 4 (instalador).
  O injetor apenas define o contrato (valor exato do Debugger, paths, schema de status).

---

## 2. Requisitos

### 2.1 Requisitos funcionais

- RF-01: O boot deve lancar `LeagueClientUx.exe` com `CREATE_SUSPENDED | DEBUG_ONLY_THIS_PROCESS`,
  remover o debug object (`NtQueryInformationProcess` classe 30 + `NtRemoveProcessDebug` + `NtClose`)
  e so entao retomar o processo. Derivado de `core/src/bootstrap.cc`.
- RF-02: O boot deve injetar `draftsage-core.dll` no processo suspenso e aguardar o client fechar
  (rundll32 vive a sessao toda, pois `LeagueClient.exe` espera o processo que criou).
- RF-03: O boot deve reparentar o LCUX sob `LeagueClient.exe` via
  `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS` (fix do handoff do Discord, issue #106), com fallback
  sem reparent se falhar.
- RF-04: O boot deve resolver o core lendo `%LOCALAPPDATA%\draftsage\runtime\active` (caminho
  absoluto do diretorio da versao; o core e `<dir>\draftsage-core.dll` e o painel `<dir>\panel\`,
  00-visao-geral C-05). Arquivo ausente, vazio, relativo ou fora de `{app}\versions\` = lancamento
  normal do client, sem injecao.
- RF-05: O boot deve verificar a integridade do core antes de injetar (Authenticode;
  v2: assinatura ECDSA P-256 com chave propria do projeto). Falha = lancamento normal + log.
  Politica sem certificado comercial: a decidir (00-visao-geral V-10).
- RF-06: Kill switch: se `%LOCALAPPDATA%\draftsage\runtime\disabled` existir, o boot faz
  passthrough (lanca o client sem injetar).
- RF-07: Circuit breaker: o boot incrementa um contador em `runtime\boot-state.json` antes de
  injetar e o zera quando o core reporta saude; apos N falhas seguidas (default 3, configuravel)
  passa a lancar limpo ate reativacao manual.
- RF-08: O core, em `DllMain`, deve apenas `DisableThreadLibraryCalls` e guardar o `HMODULE`.
  Toda inicializacao (config, gate de versao, hooks) vai em export separado chamado fora do
  loader lock. Sem User32/registro/CreateProcess/LoadLibrary no DllMain.
- RF-09: O core deve identificar o processo pelo basename exato do exe (nao substring) e por
  `--type=renderer`; deve ignorar gpu/utility/crashpad, `LeagueClient.exe` e nunca tocar
  `League of Legends.exe`.
- RF-10: O core deve instalar hooks por patch de IAT para `cef_initialize`,
  `cef_browser_host_create_browser`, `cef_request_context_create_context` (no LCUX) e
  `cef_execute_process` (no renderer). Import nao encontrado = loga e segue sem aquele hook.
- RF-11: O core deve hookar `CreateProcessW` (via MinHook, ver ADR-002) para criar o renderer
  suspenso, injetar o core e retomar.
- RF-12: Gate de versao em duas camadas antes de qualquer hook: `cef_version_info(0)` igual ao
  major embutido (108) e `cef_api_hash(0)` igual ao `CEF_API_HASH_PLATFORM` dos headers, mais a
  presenca dos 4 exports. Falha em qualquer item = nenhum hook. Nunca abrir dialogo modal.
  Logar `cef_version_info(0..7)` completo.
- RF-13: Em `cef_initialize`, so encadear `on_before_command_line_processing` se necessario; nao
  preencher `cache_path`/`root_cache_path` quando a Riot ja preencheu; nunca adicionar
  `--remote-debugging-port` nem `--disable-web-security`.
- RF-14: Em `cef_browser_host_create_browser`, marcar `extra_info` com chave propria
  (`draftsage_main`) apenas quando a URL comecar com `https://riot:` e terminar em `/bootstrap.html`.
- RF-15: Em `cef_request_context_create_context`, registrar o scheme handler de `https://draftsage/`.
- RF-16: O scheme handler deve servir apenas a pasta do painel instalado, com MIME por extensao,
  `Cache-Control: no-store` em JS, ETag, bloqueio de path traversal (`path_guard`), e
  `Access-Control-Allow-Origin` restrito a origem do LCUX (a verificar, open question OQ-01).
- RF-17: A rota `https://draftsage/_bridge/config` deve responder `{base_url, token}` lidos do
  arquivo de descoberta do daemon (`%LOCALAPPDATA%\draftsage\bridge.json`), lido sob demanda.
- RF-18: No renderer, `cef_execute_process` deve encadear `get_render_process_handler` e, no
  handler, `on_browser_created` (ler `is_main` do extra_info) e `on_context_created`.
- RF-19: Em `on_context_created`, apenas no frame principal (URL `https://riot:...index.html`),
  expor `window.__draftsageHost` e rodar o preload com `cef_v8context_t::eval` sincrono.
- RF-20: Patches de vtable idempotentes: checar null e checar se o ponteiro ja e o nosso antes de
  salvar o original (evita recursao infinita em `on_context_created`). Liberar `extra_info`.
- RF-21: O core deve gravar `%LOCALAPPDATA%\draftsage\runtime\injector-status.json` (schema
  versionado) apos aplicar/pular hooks, para daemon e instalador lerem.
- RF-22: O preload deve expor `window.__draftsageHost` (ver 4.5) e importar
  `https://draftsage/panel/index.js`, chamando o painel como plugin (`init`/`load`).
- RF-23: Falha segura: toda falha (ponteiro ausente, DLL ausente, assinatura invalida, versao CEF
  diferente, hook nao instalado, timeout de injecao) resulta em client aberto normalmente, sem
  MessageBox, com motivo logado.

### 2.2 Requisitos nao funcionais

- RNF-01: Invariante de seguranca de falha: `LeagueClientUx.exe` sempre abre. Nenhum caminho de
  erro pode impedir o client de iniciar.
- RNF-02: Zero UI nativa no client (sem MessageBox/dialog), pois dialogo segura a thread do loader
  com o processo suspenso (motivo do timeout de 10 s no Pengu).
- RNF-03: `boot.dll` compilado com CRT estatico (sem redistribuivel, para o client sempre abrir).
- RNF-04: Timeout de injecao de 10 s; estourou = lancamento normal.
- RNF-05: Superficie minima: nao ligar remote debugging, `--disable-web-security`, nem proxy do
  Riot Client em build de usuario.
- RNF-06: Codigo conforme ao padrao: compilar com `/permissive- /W4 /sdl /guard:cf` (eliminar a
  dependencia de `/permissive` do Pengu, ver boas praticas).
- RNF-07: Binarios assinados com Authenticode + timestamp (Smart App Control bloqueia DLL
  desconhecida e nao assinada). Ver secao 8 e OQ-07.
- RNF-08: Reproducibilidade: CMake + vcpkg manifest com `builtin-baseline` fixo; versao unica lida
  de um arquivo do repo.
- RNF-09: Atribuicao MIT do Pengu, BSD do CEF, BSD-2 do MinHook e MIT do doctest em
  `THIRD_PARTY_NOTICES.md`; cabecalho "Derivado de PenguLoader (MIT)" em cada arquivo copiado;
  registrar o commit de origem (960219f).
- RNF-10: Reversibilidade: o injetor nunca apaga IFEO de terceiros; contrato de desinstalacao
  remove o Debugger so se apontar para o nosso boot.dll (executado pela etapa 4).
- RNF-11: Compatibilidade com um unico major de CEF por versao do core; troca de major = atualizar
  headers vendorizados e revisar hooks.

---

## 3. Arquitetura

### 3.1 Diagrama

```
Windows carrega IFEO de LeagueClientUx.exe
  Debugger = rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000
        |
        v
+---------------------------+      le        +------------------------------------+
|  draftsage-boot.dll (#6000)|--------------->| runtime\active   -> caminho do core |
|  - CreateProcess SUSPENDED|                | runtime\disabled -> kill switch     |
|    DEBUG_ONLY_THIS_PROCESS|                | runtime\boot-state.json (breaker)   |
|  - remove debug object    |<---------------| core verificado (Authenticode)      |
|  - verifica core          |   grava        +------------------------------------+
|  - injeta core            |
|  - reparent LeagueClient  |
|  - WaitForSingleObject    |
+-------------+-------------+
              | injeta (VirtualAllocEx + CreateRemoteThread/LoadLibraryW)
              v
   LeagueClientUx.exe (processo browser CEF 108)  <--- draftsage-core.dll
      |  gate de versao CEF (major + api_hash + exports)
      |  IAT hooks: cef_initialize / create_browser / create_context
      |  MinHook: CreateProcessW
      |  scheme https://draftsage/ (painel + _bridge/config)
      |  grava runtime\injector-status.json
      |
      | CreateProcessW cria renderer suspenso, injeta core, resume
      v
   LeagueClientUxRender.exe --type=renderer  <--- draftsage-core.dll
      |  IAT hook: cef_execute_process -> get_render_process_handler
      |  on_context_created (frame principal https://riot:...index.html):
      |     window.__draftsageHost + eval sincrono do preload
      v
   preload -> import('https://draftsage/panel/index.js') -> painel (etapa 2)
      |
      | painel le __draftsageHost.getBridgeConfig() -> {baseUrl, token}
      v
   painel fala direto com o daemon FastAPI em 127.0.0.1 (etapa 1)

   daemon grava %LOCALAPPDATA%\draftsage\bridge.json {port, token, ...}
   core le bridge.json e responde em https://draftsage/_bridge/config
```

### 3.2 Componentes e responsabilidades

- boot (`injector/boot`, `draftsage-boot.dll`): export ordinal `#6000` para rundll32; bootstrap
  (CreateProcess suspenso, remove debug, injeta, reparent, wait); `trust` (verifica core);
  resolve runtime; circuit breaker e kill switch; log em `logs\boot.log`. Invariante: o client
  sempre abre.
- core/entry (`dllmain.cc`): identifica o processo (basename + `--type=renderer`), despacha, e
  DllMain minimo.
- core/hooks/iat (`iat.cc`): patch de IAT do modulo principal para os 4 exports; guarda o original;
  no-op se o import nao existir.
- core/hooks/process (`process.cc`): MinHook em `CreateProcessW` para injetar nos renderers.
- core/cef_version (`cef_version.cc`): le `cef_version_info`/`cef_api_hash`, compara com
  `supported-cef.json` embutido, decide hook total/parcial/nenhum, sem dialogo.
- core/browser: `Hooked_CefInitialize`, `Hooked_CreateBrowser`, `Hooked_CreateContext`.
- core/scheme: resource handler de `https://draftsage/` (derivado de assets.cc/path_guard.h), rota
  `_bridge/config`.
- core/renderer: `Hooked_CefExecuteProcess`, `on_browser_created`, `on_context_created`,
  `window.__draftsageHost`, eval do preload.
- core/status: grava `injector-status.json`.
- preload (TypeScript, Vite IIFE, gerado em `preload.g.h`): loader, rcp/hooks, rcp/socket,
  DataStore, host adapter.
- tests: doctest para logica pura + integracao com fake libcef + smoke manual.
- build: CMakePresets, vcpkg.json, script de assinatura.
- legal: THIRD_PARTY_NOTICES.

### 3.3 Fluxo de dados

1. Windows dispara o IFEO; rundll32 chama `#6000` do boot com argv original do LCUX.
2. Boot le `disabled`/`active`/`boot-state.json`, verifica o core, injeta, reparenta, aguarda.
3. Core no LCUX valida a versao do CEF, instala IAT hooks e o hook de CreateProcessW, registra o
   scheme, grava status.
4. Core intercepta a criacao do renderer, injeta, retoma.
5. Core no renderer expoe `window.__draftsageHost` e roda o preload no frame principal.
6. Preload importa o painel via `https://draftsage/panel/index.js`.
7. Painel pede `getBridgeConfig()`; no injetor isso vem de `https://draftsage/_bridge/config`, que o
   core monta lendo `bridge.json` do daemon.
8. Painel fala direto com o daemon (127.0.0.1) usando porta e token.

### 3.4 ADRs

ADR-001: Opcao A (fork do core do Pengu em boot + core, IFEO + rundll32).
- Decisao: fork enxuto do branch `feat/app-hub`, dois binarios, ativacao IFEO.
- Alternativas rejeitadas: (B) DLL proxy `version.dll`/`dwrite.dll` na pasta do LoL - rejeitada
  porque o patcher da Riot repara/apaga arquivos estranhos (quebra silenciosa por patch), search-order
  hijack e dos padroes mais sinalizados por EDR, e carrega em todo exe da pasta (risco de esbarrar
  em "nada no processo do jogo"); (C) sem DLL, relancar LCUX com `--remote-debugging-port` e injetar
  via CDP - rejeitada porque nao foi verificado que o switch pega vindo so da linha de comando, abre
  controle total do client em loopback, e o script entra depois do eval sincrono (perde a API
  compativel com Pengu que o painel precisa).
- Consequencia: exige admin uma vez (HKLM IFEO e boot em Program Files); conflita com o Pengu
  instalado (mesmo valor Debugger); mantem 1 hook inline (CreateProcessW).

ADR-002: Mecanismo de hook inline = MinHook, nao Detours nem o hook.h do Pengu. CONFLITO RESOLVIDO.
- Conflito: o bloco de arquitetura recomenda Microsoft Detours para `CreateProcessW`; o bloco de
  boas praticas e os deps verificados recomendam MinHook e marcam Detours como "nao recomendado".
- Decisao: MinHook 1.3.4 (BSD-2-Clause, release 2025-03-28). Motivos: (1) o esquema do Pengu
  (`hook.h`) restaura os bytes originais para chamar o original e serializa tudo sob mutex, deixando
  uma janela em que outra thread cria renderer sem injecao; (2) MinHook usa trampolim (sem janela) e
  permite `MH_QueueEnableHook` + `MH_ApplyQueued` (ativacao atomica, tudo ou nada) e
  `MH_DisableHook(MH_ALL_HOOKS)` para reverter; (3) Detours nao tem release desde 2018 (4.0.1), ao
  passo que MinHook e ativo. O unico ganho citado do Detours (`DetourCreateProcessWithDllExW`) nao
  compensa. Avaliar `DetourCreateProcessWithDllExW` fica como OQ-05 (so experimento), mantendo
  CreateRemoteThread + LoadLibraryW como padrao.
- Alternativa rejeitada: hook.h do Pengu (janela de corrida + serializacao); Detours (sem manutencao).

ADR-003: Hook dos exports do libcef por patch de IAT, nao hook inline.
- Decisao: os 4 exports do libcef sao chamados por import estatico dos exes (confirmado localmente:
  LCUX importa `cef_initialize`, `cef_browser_host_create_browser`, `cef_request_context_create_context`;
  LCUXRender importa `cef_execute_process`), entao trocar a entrada na IAT dispensa escrever em codigo,
  dispensa trampolim e, se o import nao existir, vira no-op. Mantem-se a troca de ponteiros nas structs
  `cef_*_t` para os callbacks (vtable), que nao e export.
- Alternativa rejeitada: hook inline nos exports (hook.h) - desnecessario e mais fragil.
- A verificar (OQ-04): que nenhuma das 4 funcoes e chamada por ponteiro obtido via `GetProcAddress`
  e que a IAT ja esta resolvida no ponto da injecao.

ADR-004: DllMain minimo.
- Decisao: DllMain so faz `DisableThreadLibraryCalls` e guarda o HMODULE; inicializacao em export
  separado chamado fora do loader lock. Evita o problema do Pengu (MessageBox/config/hooks no DllMain,
  que forcou o timeout de 10 s).
- Alternativa rejeitada: inicializar no DllMain (loader lock proibe LoadLibrary, registro, User32).

ADR-005: Scheme HTTPS com host sintetico unico `https://draftsage/`.
- Decisao: registrar um resource handler para `https://draftsage/` no request context, em vez de scheme
  custom. O CEF recomenda esquema built-in com dominio unico (scheme custom exigiria
  `OnRegisterCustomSchemes` em todos os processos), e o host sintetico https passa pela CSP do LCUX
  (comprovado no Pengu com `https://plugins/`).
- Alternativa rejeitada: scheme custom; servir o painel por disco direto (CSP bloqueia).

ADR-006: DLL burra, daemon dono da logica.
- Decisao: o painel fala direto com o daemon em 127.0.0.1; o injetor so entrega porta e token
  (lidos de `bridge.json`) e serve o painel. Nenhuma logica de LCU/IA no core.
- Consequencia: se a CSP `connect-src` do LCUX nao permitir `ws://127.0.0.1:<porta>` (OQ-02), plano B
  e tunelar REST pelo scheme `https://draftsage/api/` (WebSocket exigiria SSE via resource handler).

ADR-007: Integridade do core na v1 por ACL de admin, nao por Authenticode (fecha V-10, RF-05).
- Contexto: o ponteiro `runtime\active` e gravavel pelo usuario; sem verificacao, qualquer processo
  do usuario poderia apontar o boot para uma DLL arbitraria que roda dentro do client. Sem
  certificado comercial (OQ-07, V-10), exigir Authenticode valido bloquearia toda injecao, inclusive
  a do nosso proprio core nao assinado.
- Decisao: na v1 o boot so injeta um core cuja pasta da versao E o proprio arquivo da DLL nao concedam
  escrita a principais nao-administrativos (Everyone, Authenticated Users, Users, Interactive). A
  checagem le a DACL com `GetNamedSecurityInfoW` e recusa se achar ACE de permissao com mascara de
  escrita para esses SIDs; falha ao ler a seguranca tambem recusa (fail-safe). Como o core vive em
  `%ProgramFiles%\draftsage\versions\<x.y.z>\` (C-02), pasta cuja ACL padrao so da escrita a admin,
  um processo comum do usuario nao consegue trocar a DLL. Isso soma-se a validacao de caminho de
  `active` (C-05, RF-04): tem que ficar dentro de `{app}\versions\`.
- Alternativa adiada: assinatura Authenticode e assinatura ECDSA P-256 com chave propria do projeto
  (embutida numa secao do core, verificada pelo boot) ficam para a v2, quando houver certificado ou
  distribuicao publica. Implementadas em `injector/boot/trust.cc`.
- Consequencia: a garantia depende da ACL correta da pasta de instalacao (responsabilidade do
  instalador, etapa 4); se o usuario afrouxar a ACL manualmente, a protecao cai. Aceitavel para uso
  pessoal na v1.

---

## 4. Contratos com as outras etapas

Todos os paths usam `%LOCALAPPDATA%\draftsage\` para dados por usuario e
`%ProgramFiles%\draftsage\` (core e painel) e `%ProgramData%\draftsage\` (so o boot) para binarios de admin. Codificacao UTF-8. JSON com campo `schema`
inteiro versionado.

### 4.1 Injetor <-> Instalador (etapa 4): ativacao IFEO

- Chave: `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe`,
  view de 64 bits (`KEY_WOW64_64KEY`).
- Valor: `Debugger` (REG_SZ) =
  `rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000`
  (o export `#6000` e o ordinal do bootstrap; caminho gravado expandido; motivo de ProgramData na
  spec 04 ADR-03; 00-visao-geral C-04).
- Quem grava: o instalador (admin). O injetor so define o contrato.
- Regras: antes de gravar, ler o Debugger atual; se apontar para outro programa (ex.: Pengu), nao
  sobrescrever sem confirmacao do usuario. Na desinstalacao, remover o valor so se apontar para o
  nosso boot.dll; apagar a chave so se ficar vazia. Nunca apagar IFEO de terceiros.

### 4.2 Injetor <-> Instalador: runtime do core

- `%LOCALAPPDATA%\draftsage\runtime\active`: uma linha UTF-8 sem BOM com o diretorio absoluto da
  versao em uso (ex.: `C:\Program Files\draftsage\versions\0.4.0`), que contem `draftsage-core.dll`
  e `panel\` (00-visao-geral C-05). O core nunca fica em pasta gravavel pelo usuario.
- Atualizacao: baixar novo core assinado, gravar o ponteiro de forma atomica (write em temp +
  `MoveFileEx`). Arquivo ausente ou vazio = client abre sem injecao.

### 4.3 Injetor <-> Instalador/Daemon: controle

- `runtime\disabled` (arquivo): existe = boot faz passthrough. Kill switch do usuario/daemon.
- `runtime\boot-state.json`: contador do circuit breaker. Schema:

```json
{
  "schema": 1,
  "consecutive_failures": 0,
  "max_failures": 3,
  "last_launch_ts": "2026-12-21T12:00:00Z",
  "tripped": false
}
```

  O boot incrementa `consecutive_failures` antes de injetar; o core, ao reportar saude, zera.
  `tripped=true` quando `consecutive_failures >= max_failures`; nesse estado o boot lanca limpo.

- `runtime\injector-status.json` (gravado pelo core, lido por daemon e instalador). Schema final
  em 00-visao-geral C-06 (acrescenta `cef_major`, `pid` e `panel_loaded` ao exemplo abaixo):

```json
{
  "schema": 1,
  "core_version": "1.2.0",
  "cef_version": "108.4.13+ga98cd4c+chromium-108.0.5359.125",
  "cef_supported": true,
  "hooks": {
    "iat_browser": true,
    "iat_renderer": true,
    "create_process": true,
    "scheme": true
  },
  "last_error": null,
  "ts": "2026-12-21T12:00:03Z"
}
```

### 4.4 Injetor <-> Daemon: descoberta da ponte

- O daemon grava `%LOCALAPPDATA%\draftsage\bridge.json` com ACL do perfil do usuario (schema
  final em 00-visao-geral C-07, com `name`, `host` e `api_version`; porta padrao 48410):

```json
{
  "schema": 1,
  "port": 51234,
  "token": "<opaco>",
  "pid": 4242,
  "version": "0.1.0",
  "started_at": "2026-12-21T12:00:00Z"
}
```

- O core (processo browser) le esse arquivo sob demanda e responde em
  `https://draftsage/_bridge/config` com:

```json
{ "base_url": "http://127.0.0.1:48410", "token": "<opaco>" }
```

- O injetor nunca fala com a LCU nem com a Anthropic; so repassa porta e token ao painel.

### 4.5 Injetor <-> Painel (etapa 2): carregamento e API de host

- Carregamento: o painel e publicado como pasta com `index.js` (ESM) e `manifest.json` em
  `<diretorio do ponteiro>\panel\`, servida em `https://draftsage/panel/`.
  O mesmo bundle e publicado como plugin Pengu em `<Pengu>\plugins\draftsage\index.js`.
- API de plugin: o painel exporta `init(context)` e `load()` como plugin Pengu;
  `context = { rcp, socket, meta }`.
- Contrato final da API de host: 00-visao-geral secao 6 (dono: spec 02 4.3). `window.__draftsageHost`
  existe so no injetor, com `kind: "draftsage"`, `hostApi: 1` (inteiro), `storage` e `toast?`.
  Desde a spec 06, `getBridgeConfig()` -> `{baseUrl, token}` nao fica no `window`: vai no
  `context.draftsageHost` do `init` do painel e usa o nonce de sessao. A lista abaixo e a
  proposta original, substituida:
  - `DataStore.{ has, get, set, remove }`
  - `window.__draftsageHost = {`
    - `kind: "draftsage-injector" | "pengu",`
    - `version: string,`
    - `apiVersion: string,  // semver da API de host`
    - `getBridgeConfig(): Promise<{ baseUrl: string, token: string }>`
    - `}`
- No host Pengu, `getBridgeConfig` e implementado pelo proprio painel (mecanismo definido pelas
  etapas 1 e 2, OQ-03); no injetor vem de `https://draftsage/_bridge/config`.
- Restricoes do painel: nao usar `Effect`, `CommandBar`, `PluginFS` nem `window.__native`.
- Versao de API: o preload expoe `__draftsageHost.apiVersion`; o painel declara `minApiVersion` e
  degrada se o host for mais antigo.

### 4.6 Injetor <-> Daemon: saude no painel

- O daemon le `injector-status.json` e expoe em `GET /v1/system` (`activation.injector`, 00-visao-geral C-06), para painel e instalador
  mostrarem "injetor ativo / CEF nao suportado / desativado por falhas".

### 4.7 Regra de escopo comum (todas as etapas)

O injetor so carrega em `LeagueClientUx.exe` e `LeagueClientUxRender.exe --type=renderer`, so na
pagina principal `https://riot:...index.html`, nunca no processo do jogo, e nao adiciona
`--remote-debugging-port` nem `--disable-web-security`.

---

## 5. Stack e dependencias (versoes verificadas)

| Item | Versao | Uso | Fonte |
|---|---|---|---|
| PenguLoader/PenguLoader (base do fork) | branch `feat/app-hub` commit 960219f (2026-08-10); estavel v1.1.6 (2024-12-02) | bootstrap IFEO, hooks CEF, scheme handler, testes (MIT) | github.com/PenguLoader/PenguLoader/releases/tag/v1.1.6 |
| PenguLoader/cef-headers | branch `5359` (CEF 108.4.13+ga98cd4c+chromium-108.0.5359.125) | headers C do CEF 108 | github.com/PenguLoader/cef-headers/tree/5359 |
| MinHook | 1.3.4 (2025-03-28), port vcpkg `minhook` | hook inline de CreateProcessW (BSD-2-Clause) | github.com/TsudaKageyu/minhook/releases/tag/v1.3.4 |
| vcpkg | 2026.10.16 (2026-10-20) | manifest mode, builtin-baseline | github.com/microsoft/vcpkg/releases/tag/2026.10.16 |
| CMake | 4.5.2 (2026-12-18); VS 2026 traz 4.1.1 | build (usar presets schema <= 10 p/ compat com o CMake do VS) | github.com/Kitware/CMake/releases/tag/v4.5.2 |
| MSVC Build Tools | 14.50 (compilador 19.50, toolset v145, LTS) no VS 2026 18.x | compilador C++20 | learn.microsoft.com/cpp/overview/what-s-new-for-msvc |
| doctest | 2.5.3 (2026-07-06); Pengu vendoriza 2.4.x | testes unitarios sem CEF | github.com/doctest/doctest/releases/tag/v2.5.3 |
| Microsoft Detours | 4.0.1 (2018-04-16), MIT | ALTERNATIVA rejeitada (ver ADR-002) | github.com/microsoft/Detours/releases/tag/v4.0.1 |
| Artifact Signing (ex-Trusted Signing) | servico Azure, SKU Basic/Premium | assinatura Authenticode; Public Trust p/ individuo so EUA/Canada (Brasil nao listado) | learn.microsoft.com/azure/artifact-signing/quickstart |

A verificar: toolset MSVC alvo exato (v143 do VS 2022 ou v145 do VS 2026) e versao minima do CMake
para os presets no ambiente de build (OQ-11); licenca do submodulo `cef-headers` (API do GitHub
retorna NOASSERTION; aviso BSD vem dos proprios headers, OQ-12).

---

## 6. Estrutura de pastas e arquivos

```
injector/
  CMakeLists.txt
  CMakePresets.json            # windows-x64-debug, windows-x64-release, Ninja + MSVC
  vcpkg.json                   # manifest, builtin-baseline fixo (minhook; doctest se nao vendorizar)
  VERSION                      # versao unica lida pelo build
  THIRD_PARTY_NOTICES.md
  README.md                    # commit de origem do fork (960219f)
  cmake/
    sign.cmake                 # assinatura pos-build (Authenticode)
    preload.cmake              # dependencia do passo JS -> preload.g.h
  cef/                         # headers C do CEF 108 vendorizados (branch 5359)
  boot/
    dllmain.cc                 # export #6000 (rundll32)
    bootstrap.cc               # CreateProcess suspenso, debug object, injecao, reparent, wait
    trust.cc / trust.h         # verificacao do core (Authenticode; v2 ECDSA chave propria)
    runtime.cc                 # resolve active, disabled, boot-state.json, circuit breaker
    log.cc                     # boot.log
    boot.def                   # exporta #6000
  core/
    dllmain.cc                 # DllMain minimo + despacho por processo
    init.cc                    # export de inicializacao (fora do loader lock)
    cef_version.cc             # gate de versao (version_info + api_hash + exports)
    supported-cef.json         # lista embutida de versoes conhecidas
    hooks/
      iat.cc / iat.h           # patch de IAT dos 4 exports
      process.cc               # MinHook em CreateProcessW
    browser/
      browser.cc               # Hooked_CefInitialize / CreateBrowser / CreateContext
      path_guard.h             # is_inside (anti path traversal)
      assets.cc / assets_range.h  # resource handler enxuto
    scheme/
      scheme.cc                # https://draftsage/ + rota _bridge/config
    renderer/
      renderer.cc              # Hooked_CefExecuteProcess, on_context_created, __draftsageHost
    status.cc                  # grava injector-status.json
    pengu.h / cefstr.h         # bindings da API C (refatorados p/ lvalues, sem /permissive)
    preload.g.h                # gerado do build JS (preload)
  preload/                     # TypeScript, Vite IIFE
    package.json
    vite.config.ts
    src/
      loader.ts
      rcp/hooks.ts
      rcp/socket.ts
      api/DataStore.ts
      host.ts                  # adapter window.__draftsageHost
      load-hooks.ts
  tests/
    vendor/doctest.h           # ou port vcpkg
    unit/                      # path_guard, parse de cmdline, gate de versao, ranges, breaker
    integration/
      fake_libcef/             # libcef.dll falso exportando os 4 simbolos
      host_exe/                # exe de teste que importa os mesmos exports
```

---

## 7. Configuracao, toggles e defaults

O injetor tem pouca configuracao; a maior parte da politica e dos toggles de funcao fica no daemon.

| Config | Onde | Default | Efeito |
|---|---|---|---|
| Ativacao (IFEO) | HKLM (gravado pelo instalador) | ausente ate o usuario instalar | liga/desliga toda a injecao |
| Kill switch | `runtime\disabled` (arquivo) | ausente | se existe, boot faz passthrough |
| Ponteiro do core | `runtime\active` | ausente | ausente/vazio = sem injecao |
| `max_failures` do breaker | `runtime\boot-state.json` | 3 | N falhas seguidas = desativa sozinho |
| Politica de CEF desconhecido (mesmo major) | `supported-cef.json` embutido + flag | hookar (configuravel) | major diferente nunca hooka; versao desconhecida do mesmo major hooka por padrao (OQ-06) |
| `cache_path` | nao mexer | herda da Riot | so preencher se a Riot deixou vazio |
| remote debugging / disable-web-security | nunca | off | proibido em build de usuario |
| Nivel de log do boot | `boot.log` | info | diagnostico |

Defaults de seguranca: sem injecao a menos que ativado; sem UI nativa; sem switches de rede; falha
sempre cai em client limpo.

---

## 8. Seguranca, riscos e politicas

### 8.1 Riot / ToS

- Um injetor de UI e, pela letra dos ToS da Riot (secao 3.2 "modification of the Riot Services" e
  7.1 "unauthorized third party programs, including mods"), um mod nao autorizado. Risco existe e nao
  se elimina.
- O risco maior vem do que o painel automatiza, nao da injecao de UI. O injetor e so carregador:
  nenhuma automacao propria, nada dentro da partida, nada de memoria do jogo, nada de lobby reveal.
- Pengu Usage Policy proibe automacao (auto-accept, auto-dodge, auto-ban/pick) qualquer que seja a
  ferramenta. Isso restringe o que o daemon faz, nao o injetor.
- Vanguard: os mantenedores do Pengu afirmam que LCUX/LCUXRender ficam fora do escopo do Vanguard;
  nao ha fonte oficial da Riot que confirme (a verificar). Bloqueio de memoria do jogo (2026-10-06)
  afeta `game memory`, nao a LCU, e o aviso diz que o bloqueio em si nao gera ban.

### 8.2 Seguranca tecnica

- Integridade do core: o ponteiro `active` e gravavel pelo usuario; sem verificacao, qualquer
  processo do usuario poderia apontar o boot para uma DLL arbitraria que roda dentro do client.
  Mitigacao: boot verifica Authenticode e exige o core em pasta gravavel so por admin; v2 adiciona
  assinatura ECDSA P-256 com chave propria (a do Pengu em `trust_key.h` nao serve).
- Scheme handler: servir so a pasta do painel, com `path_guard` (anti traversal), MIME por extensao,
  `Cache-Control: no-store` em JS, e `Access-Control-Allow-Origin` restrito a origem do LCUX (nao `*`).
- Ponte: a logica fica no daemon (127.0.0.1 + token); o core so repassa porta e token. Nao abrir
  remote debugging nem `--disable-web-security` (dao controle total do client a qualquer processo local).
- IFEO e tecnica de persistencia catalogada (MITRE T1546.012) e monitorada por EDR (regra Elastic
  "Image File Execution Options Injection"). Usar rundll32 (assinado pela Microsoft) + DLL, escrita
  explicita, documentada e reversivel. Um exe proprio como Debugger ja foi quarentenado pelo Defender
  mesmo assinado.

### 8.3 Assinatura

Smart App Control (Windows 11) em modo de aplicacao bloqueia codigo desconhecido e nao assinado.
Caminho realista (OQ-07): certificado OV de CA comercial com chave em HSM/token (exigencia CA/B desde
2023-06-01), ou, para uso pessoal, rodar sem assinatura sabendo do risco. Artifact Signing Public
Trust nao esta disponivel para individuo no Brasil; SignPath Foundation exige tudo open source sob
licenca OSI e rejeita PUA (o que um injetor pode ser classificado). SmartScreen ganha reputacao com
historico de downloads.

### 8.4 Pitfalls herdados (mitigacao embutida nos RFs)

- `GetExitCodeThread` de `CreateRemoteThread(LoadLibraryW)` trunca o HMODULE em 32 bits no x64; serve
  so como sucesso/falha. Para chamar um export de init remoto, achar a base com `EnumProcessModulesEx`
  e somar o RVA.
- Hooks de callback nao idempotentes geram recursao infinita em `on_context_created` (RF-20).
- `DEBUG_ONLY_THIS_PROCESS` e o que impede o IFEO de disparar de novo; esquecer de remover o debug
  object deixa o client lento (rodando debugado).
- rundll32 precisa viver a sessao toda; sair cedo parece crash para o `LeagueClient.exe`.
- Nao preencher `cache_path`/`root_cache_path` quando a Riot ja definiu (CEF 108 exige cache dentro do
  root; sobrescrever vaza a string e divide o cache).
- `preload.g.h` depende do passo JS rodar antes do CMake; modelar como dependencia do build (nao so
  WARNING como no Pengu).

---

## 9. Estrategia de testes e criterios de aceite

### 9.1 Testes (tres niveis, derivados do Pengu)

- Nivel 1 (doctest, sem CEF): logica pura - `path_guard`/is_inside, parser de linha de comando e de
  URL, gate de versao (major + api_hash), comparacao de ranges, circuit breaker, leitura do ponteiro
  `active` e do `bridge.json`.
- Nivel 2 (integracao): um `libcef.dll` falso compilado dos headers C do CEF 108, exportando os 4
  simbolos, e um exe hospedeiro que importa os mesmos nomes; carrega nossa DLL e valida instalacao e
  reversao dos hooks de IAT e os caminhos de falha (versao errada, export ausente). Cobre o fail-safe
  sem o client real.
- Nivel 3 (smoke manual/CI self-hosted): contra o client real, so em build de desenvolvimento,
  verificando `injector-status.json`. Automatizar e OQ-10 (CI self-hosted com conta de teste ou
  checklist manual por patch).

### 9.2 Criterios de aceite (verificaveis)

- CA-01: Com `runtime\active` ausente, `runtime\disabled` presente, core com assinatura invalida, ou
  versao de CEF diferente do major, o `LeagueClientUx.exe` abre normalmente e `boot.log` registra o
  motivo. (cobre RNF-01, RF-04, RF-05, RF-06, RF-12, RF-23)
- CA-02: Nenhum MessageBox/dialogo nativo em nenhum caminho. (RNF-02)
- CA-03: No teste nivel 2, instalar e reverter os 4 hooks de IAT nao deixa a IAT alterada; export
  ausente vira no-op logado. (RF-10, ADR-003)
- CA-04: Gate de versao recusa major diferente e hash de API diferente; `injector-status.json` reflete
  `cef_supported=false` e `hooks` todos `false`. (RF-12, RF-21)
- CA-05: O scheme `https://draftsage/` serve `panel/index.js` com `Cache-Control: no-store`, bloqueia
  path traversal (`../`), e nega origem diferente da do LCUX. (RF-16)
- CA-06: `https://draftsage/_bridge/config` retorna `{base_url, token}` iguais ao `bridge.json`; se o
  arquivo nao existe, retorna erro tratado (nao crash). (RF-17, 4.4)
- CA-07: O preload roda via eval sincrono so no frame principal e expoe `window.__draftsageHost` com
  `kind="draftsage"`, `hostApi=1` e `getBridgeConfig()`. (RF-19, RF-22, 4.5)
- CA-08: `on_context_created` chamado duas vezes nao causa recursao (idempotente). (RF-20)
- CA-09: O core nao injeta em gpu/utility/crashpad, `LeagueClient.exe` nem `League of Legends.exe`
  (match por basename exato). (RF-09, 4.7)
- CA-10: Circuit breaker desativa apos `max_failures` falhas seguidas e o core saudavel zera o
  contador. (RF-07)
- CA-11: Build reproduz com `cmake --preset windows-x64-release`; falta do `preload.g.h` falha o build
  (nao WARNING). (RNF-08, pitfall do preload)
- CA-12: Smoke no client real: `injector-status.json` mostra os 4 hooks `true` e o painel carrega.
  (nivel 3)

---

## 10. Plano de implementacao (tarefas pequenas, ordenadas)

Fase 0 comeca pelo painel como plugin do Pengu (etapa 2) e so troca para o injetor quando o
subconjunto de API (`window.__draftsageHost`) estiver estavel.

| # | Tarefa | Estimativa |
|---|---|---|
| T-01 | Esqueleto do repo: CMakeLists, CMakePresets (schema <= 10), vcpkg.json (baseline fixo, minhook), VERSION, THIRD_PARTY_NOTICES, cabecalhos de atribuicao, vendorizar cef-headers 5359 e doctest | 0.5 dia |
| T-02 | Refatorar os bindings da API C (pengu.h/cefstr) para lvalues e compilar com `/permissive- /W4 /sdl /guard:cf` (remover dependencia de /permissive) | 1 dia |
| T-03 | Logica pura + testes nivel 1: path_guard, parser de cmdline/URL, comparacao de versao/hash, ranges, leitura de active/bridge.json, circuit breaker | 1.5 dia |
| T-04 | boot: dllmain (#6000), bootstrap (CreateProcess suspenso, debug object, injecao, reparent, wait, timeout 10 s), runtime (active/disabled/boot-state), trust (Authenticode), boot.log | 2 dias |
| T-05 | core/entry: DllMain minimo + init export + despacho por basename e --type=renderer | 0.5 dia |
| T-06 | cef_version: version_info + api_hash + presenca dos exports, supported-cef.json, status sem dialogo | 1 dia |
| T-07 | hooks/iat: patch de IAT dos 4 exports, guardar original, no-op se ausente | 1 dia |
| T-08 | Teste nivel 2: fake libcef.dll + host exe, validar instalar/reverter hooks e caminhos de falha | 1.5 dia |
| T-09 | hooks/process: MinHook em CreateProcessW, injecao no renderer (CreateRemoteThread + LoadLibraryW) | 1.5 dia |
| T-10 | browser: Hooked_CefInitialize (sem switches), Hooked_CreateBrowser (marca draftsage_main), Hooked_CreateContext (registra scheme) | 1.5 dia |
| T-11 | scheme: resource handler https://draftsage/ (assets enxuto, path_guard, MIME, no-store, ETag, CORS restrito) + rota _bridge/config lendo bridge.json | 2 dias |
| T-12 | renderer: Hooked_CefExecuteProcess, on_browser_created/on_context_created idempotentes, window.__draftsageHost, eval sincrono do preload | 2 dias |
| T-13 | preload (TS/Vite): loader, rcp/hooks, rcp/socket, DataStore, host adapter; geracao de preload.g.h como dependencia do build (preload.cmake) | 1.5 dia |
| T-14 | status: gravar injector-status.json; integrar boot-state/circuit breaker com o core saudavel | 1 dia |
| T-15 | Assinatura pos-build (sign.cmake) e CI em windows-latest | 1 dia |
| T-16 | Smoke nivel 3 contra o client real + checklist por patch | 1 dia |

Total aproximado: 3 a 4 semanas para uma pessoa com experiencia em C++/Win32. Estimativas minhas,
coerentes com a pesquisa (1.500 a 2.500 linhas de C++ depois do corte).

---

## 11. Questoes em aberto

Fechadas pelo 00-visao-geral: OQ-03 (C-09: `bridge.json` na pasta do plugin no modo Pengu) e OQ-08 (modos exclusivos; `activate` recusa Debugger de terceiros). OQ-01 e OQ-02 viraram V-02 e V-01; OQ-04 e OQ-13 viraram V-07.

- OQ-01: Origem real do LCUX hoje (`https://127.0.0.1:<porta>/` ou `https://riot:<porta>`) para
  restringir o `Access-Control-Allow-Origin` do scheme e o CORS do daemon. Confirmar no client atual.
- OQ-02: A CSP do `index.html` do LCUX permite `connect-src` para `http/ws` em 127.0.0.1 (ponte direta
  painel -> daemon) ou sera preciso tunelar pelo scheme (REST viavel; WebSocket nao passa por scheme
  handler, exigiria SSE via resource handler)? Testar com DevTools na fase plugin Pengu.
- OQ-03: Como o painel obtem porta e token do daemon quando roda como plugin do Pengu (sem
  `_bridge/config`)? Decisao das etapas 1 e 2 (validar Origin + porta do lockfile no daemon, ou
  pareamento manual).
- OQ-04: Confirmar em runtime que a IAT do exe ja esta resolvida no ponto da injecao e que nenhuma das
  4 funcoes e chamada por ponteiro obtido via `GetProcAddress`.
- OQ-05: `DetourCreateProcessWithDllExW` para o renderer funciona com o sandbox/token do
  LeagueClientUxRender, ou manter CreateRemoteThread + LoadLibraryW? (so experimento; padrao definido
  na ADR-002).
- OQ-06: Politica para versao CEF desconhecida do mesmo major (108.x diferente de 108.4.13): hookar por
  padrao ou exigir lista de versoes testadas atualizada pelo atualizador?
- OQ-07: Assinatura - certificado OV/EV comercial (HSM/token) viavel para uso pessoal no Brasil, ou
  rodar sem assinatura assumindo o risco com Smart App Control?
- OQ-08: Coexistencia com Pengu Loader instalado (ambos disputam o mesmo valor Debugger): detectar e
  oferecer desativar o Pengu, ou recusar ativacao?
- OQ-09: O reparent sob `LeagueClient.exe` (fix do Discord) e seguro com Vanguard e com o crash handler
  da Riot? O Pengu marca como best effort.
- OQ-10: Smoke automatizado contra o client real - CI self-hosted com conta de teste ou checklist
  manual por patch?
- OQ-11: Toolset MSVC alvo (v143 do VS 2022 ou v145 do VS 2026) e versao minima do CMake para os
  presets; confirmar no ambiente de build antes de fixar.
- OQ-12: Licenca do submodulo `PenguLoader/cef-headers` (GitHub retorna NOASSERTION); confirmar que o
  aviso e o BSD do CEF antes de vendorizar.
- OQ-13: A verificar - sandbox do Chromium no client (o Pengu assume `--no-sandbox`); se a Riot ligar o
  sandbox, a criacao dos renderers passa pelo broker e o hook de CreateProcessW pode nao ver.
