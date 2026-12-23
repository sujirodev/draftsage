# Pesquisa: rodar plugins da comunidade do Pengu Loader no nosso injetor

Data: 2026-12-22. Somente leitura e analise; nenhum codigo do projeto, registro IFEO ou client foi alterado.

Fontes lidas:

- Pengu 1.1.6: tag `v1.1.6` (commit 4d641f5, 2024-12-02), clone em `%TEMP%\draftsage-pengu-api`, worktree da tag em `%TEMP%\draftsage-pengu-116`. Caminhos citados como `116:<arquivo>:<linha>`.
- Pengu 1.2 (pre-release): branch `feat/app-hub` (commit 960219f, 2026-08-10), clone ja existente em `%TEMP%\draftsage-pengu-src`. Caminhos citados como `12:<arquivo>:<linha>`.
- Nosso injetor: `injector\core\preload\preload.js`, `injector\core\renderer\renderer.cc`, `injector\core\scheme\scheme.cc`, `injector\core\browser\browser.cc`, `injector\common\scheme_path.cc`, `injector\common\mime.cc`, `injector\common\bridge_config.cc`; painel em `painel\src\host\`.
- Plugins: clones rasos em `%TEMP%\draftsage-pengu-plugins\` (lista na secao 3).

Estado local observado (somente leitura): IFEO do `LeagueClientUx.exe` aponta para `C:\ProgramData\draftsage\draftsage-boot.dll`; o Pengu 1.1.6 continua instalado em `%LOCALAPPDATA%\PenguLoader\` e a pasta `plugins\` dele contem so `draftsage` (o nosso painel publicado como plugin). O IFEO aceita um unico Debugger, entao Pengu e nosso injetor nunca rodam juntos: suportar plugins no injetor e o que permitiria ao usuario largar o Pengu sem perder os plugins.

Resposta curta: sim, a maior parte e reaproveitavel. Das APIs de plugin do Pengu 1.1.6, quase todas sao JavaScript puro no preload (MIT, copiavel com atribuicao). O que falta de verdade no nosso core e (a) servir a pasta de plugins em `https://plugins/` com as mesmas regras de resolucao e os shims de modulo do `assets.cc`, e (b) entregar ao preload a lista de plugins e o conteudo do DataStore. So `Effect`, `openDevTools`, `openPluginsFolder` e o `PluginFS` da 1.2 exigem nativo novo, e todos podem degradar para no-op sem quebrar os plugins da amostra. O ponto que exige desenho novo e a seguranca: hoje qualquer script na pagina do client consegue o token do daemon.

---

## 1. API que o Pengu 1.1.6 expoe aos plugins

### 1.1 Como o core monta o ambiente (renderer)

No `on_context_created` do frame principal (`https://riot:...` terminando em `/index.html`), o core faz, em ordem (`116:core/src/renderer/renderer.cc:216-236`):

1. `window.os = { name, version, build }`, somente leitura (`ExposeOsObject`, `renderer.cc:143-152`).
2. `window.__native` com funcoes nativas (`ExposeNativeFunctions`, `renderer.cc:121-141`): `OpenDevTools`, `OpenPluginsFolder`, `ReloadClient`, `SetWindowVibrancy`, `SetWindowTheme` (`116:core/src/renderer/v8_helper.cc:89-93`), `LoadDataStore`, `SaveDataStore` (`116:core/src/renderer/v8_datastore.cc:77-78`).
3. `window.Pengu = { version: "", superPotato, isMac, plugins: [...], disabledPlugins }` (`LoadPlugins`, `renderer.cc:154-194`). `version` fica vazio e e preenchido pelo preload.
4. Executa o preload com `frame->execute_java_script` (assincrono) (`ExecutePreloadScript`, `renderer.cc:196-212`). Na 1.2 passou a `cef_v8context_t::eval` sincrono, como ja fazemos.

As funcoes de `__native` que mexem na janela ou abrem DevTools mandam mensagem IPC ao processo browser (`@open-devtools`, `@reload-client`, `@set-window-vibrancy`, `@set-window-theme`: `116:core/src/renderer/v8_helper.cc:10-81`), tratadas em `116:core/src/browser/browser.cc:68-96`.

### 1.2 Descoberta de plugins e ordem de carregamento

- Pasta: `config::plugins_dir()` = chave `plugins_dir` do arquivo `config` ou `<pasta do loader>\plugins` (`116:core/src/config.cc:182-189`). Nesta maquina: `%LOCALAPPDATA%\PenguLoader\plugins`.
- Varredura (`get_plugin_entries`, `116:core/src/renderer/renderer.cc:15-77`), na ordem do `read_dir` (no NTFS, alfabetica):
  - `plugins/x.js` (arquivo .js de topo);
  - `plugins/x/index.js`;
  - `plugins/@autor/x/index.js` (namespace de autor, `renderer.cc:54-66`);
  - nomes que comecam com `_` ou `.` sao ignorados (`renderer.cc:38`, `renderer.cc:59`).
- Desabilitados: o config guarda `disabled_plugins` como lista de hashes FNV-1a hex do caminho em minusculas (`116:core/src/config.cc:191`); o preload remove os que batem e tambem tudo sob `@default/` (`116:plugins/src/preload/loader.ts:5-38`).
- Carga (`116:plugins/src/preload/loader.ts:40-78`): todos em paralelo via `Promise.all`; para cada um `await import('https://plugins/' + entry)`, depois `await plugin.init(context)` se existir, e registra `load` (ou `default`) como listener de `window` `load`.
- Gate: o preload registra `rcp.preInit('rcp-fe-common-libs', ...)` que espera todos os plugins terminarem `init` antes de o client continuar inicializando (`loader.ts:80-84`). Na 1.2 esse gate ganhou teto de 15 s (`12:packages/preload/src/preload/loader.ts:140-168`).
- `load-hooks.ts` faz listeners tardios de `load` e `DOMContentLoaded` dispararem mesmo assim (`116:plugins/src/preload/load-hooks.ts:1-30`).

### 1.3 Contexto passado a `init`

`{ rcp, socket }` e, se a entrada tiver pasta, `meta = { name }` (`116:plugins/src/preload/loader.ts:48-57`). Bug da 1.1.6: `name = entry.substring(0, entry.indexOf('/'))`, entao `@autor/x/index.js` recebe `meta.name = "@autor"` (`loader.ts:50`). A 1.2 corrigiu para `@autor/x` e passou a incluir `fs` (`12:packages/preload/src/preload/loader.ts:25-50`, `98-111`).

### 1.4 Globais e funcoes

| API | Definicao | Natureza |
|---|---|---|
| `Pengu.version` | preenchido de `plugins/package.json` ("1.1.6") e congelado (`116:plugins/src/preload/index.ts:5-8`) | JS |
| `Pengu.superPotato`, `Pengu.isMac`, `Pengu.plugins` | `116:core/src/renderer/renderer.cc:162-186`; tipos em `116:plugins/src/types.d.ts:70-75` | dado vindo do nativo |
| super potato | se ligado, CSS sem transicoes, hook de `createElement` e PATCH em `/lol-settings/v1/local/lol-user-experience` (`116:plugins/src/preload/super-potato.ts:1-47`) | JS |
| `window.os` | `renderer.cc:143-152` | dado nativo |
| `DataStore.{has,get,set,remove}` | mapa em memoria carregado de `__native.LoadDataStore()`, cada `set/remove` grava tudo com `SaveDataStore` (`116:plugins/src/preload/api/DataStore.ts:1-50`). No disco: arquivo `datastore` na pasta do loader (`116:core/src/config.cc:60-62`), JSON com XOR pela chave fixa `A5dgY6lz9fpG9kGNiH1mZ` (`116:core/src/renderer/v8_datastore.cc:6-13`) | JS + nativo (arquivo) |
| `CommandBar.{addAction,show,update}` | `116:plugins/src/views/components/CommandBar/root.ts:22-42`; atalho Ctrl+K (`CommandBar/index.tsx:11-18`); acoes padrao em `CommandBar/data.ts` | JS (SolidJS) |
| `Toast.{success,error,promise}` | `116:plugins/src/views/components/Toaster.tsx:8-21` (solid-toast) | JS |
| UI do Pengu | raiz `#pengu-root` com shadow DOM dentro de `#lol-uikit-layer-manager` (`116:plugins/src/views/index.tsx:9-44`) | JS |
| `Effect.{apply,clear,setTheme}` | `116:plugins/src/preload/api/Effect.ts:110-131`; tipos `transparent/blurbehind/acrylic/unified/mica/vibrancy` (`types.d.ts:49-59`); chama `__native.SetWindowVibrancy/SetWindowTheme` | nativo (DWM + fundo transparente do CEF) |
| `rcp.{preInit,postInit,whenReady,get}` | intercepta `document.dispatchEvent` para eventos `riotPlugin.announce:<nome>` e envolve o `registrationHandler` (`116:plugins/src/preload/rcp/hooks.ts:20-125`); tambem `window.rcp` nao enumeravel (`hooks.ts:134-139`) | JS |
| `socket.{observe,disconnect}` | abre `new WebSocket(provider.context.socket._endpoint, 'wamp')` no `preInit` de `rcp-fe-common-libs`, assina com `[5, 'OnJsonApiEvent_...']` (`116:plugins/src/preload/rcp/socket.ts:17-89`) | JS |
| `openDevTools()` | `__native.OpenDevTools()` (`116:plugins/src/preload/api/index.ts:6-8`) | nativo (IPC) |
| `openPluginsFolder(sub?)` | `__native.OpenPluginsFolder`, com filtro de `..` (`api/index.ts:10-19`) | nativo (shell) |
| `reloadClient()` | `__native.ReloadClient()` -> `reload_ignore_cache` no browser (`api/index.ts:21-23`, `browser.cc:73-76`) | nativo (IPC) |
| `restartClient()` | `fetch('/riotclient/kill-and-restart-ux', {method:'POST'})` (`api/index.ts:25-29`) | JS |
| `getScriptPath()` | primeira URL `.js` do `Error().stack` (`api/index.ts:31-35`) | JS |
| hotkeys nativas | F12/Ctrl+Shift+I DevTools, Ctrl+Shift+R reload, Ctrl+Shift+Enter restart (`116:core/src/browser/keyboard.cc:32-50`) | nativo, nao e API de plugin |
| `https://riotclient/` | proxy para a API do Riot Client com Basic auth (`116:core/src/browser/riotclient.cc:29-34`, `97`, `167-192`), sempre ligado na 1.1.6 (`config.cc:243-247`) | nativo; nenhum plugin da amostra usa |

### 1.5 Scheme `https://plugins/` (imports, assets, CSS/temas)

`116:core/src/browser/assets.cc`, registrado em `assets.cc:407-413` (chamado em `browser.cc:23`):

- URL `https://plugins/<caminho>`: tira a query, decodifica URI (`assets.cc:114-127`) e junta com a pasta de plugins.
- Barra final -> `index.js` (`assets.cc:131-135`); sem extensao -> tenta `<x>.js`, depois `<x>/index.js` (`assets.cc:143-151`). Isso permite `import './dist/index'` sem extensao.
- Quando o pedido e de script (`RT_SCRIPT`, ou seja, `import`), devolve modulos sinteticos (`assets.cc:157-171`):
  - `.css` -> modulo que injeta `<link rel=stylesheet>` com a propria URL (`SCRIPT_IMPORT_CSS`, `assets.cc:45-57`). E assim que funcionam os temas: `import './theme.css'`; `url('./assets/bg.jpg')` no CSS resolve relativo a `https://plugins/<pasta>/`.
  - `.json` -> `export default JSON.parse(...)` (`assets.cc:59-63`).
  - `?raw` -> texto (`assets.cc:65-69`); `?url` e extensoes de imagem/midia/fonte -> URL (`assets.cc:71-74`, lista em `assets.cc:26-43`).
- MIME pelo CEF, JS sempre `no-store`, outros `max-age=31536000, immutable`, `Range` para midia, ETag por hash da URL, `Access-Control-Allow-Origin: *` (`assets.cc:208-270`, `222`, `366-371`).
- Observacao: o `assets.cc` da 1.1.6 nao tem guarda de path traversal; a 1.2 adicionou `path_guard.h`.

Plugins usam o host `plugins` de forma literal, nao so via import relativo: Elaina-V3 monta `//plugins/${pasta}/...` em 30 lugares e extrai a pasta do stack com a regex `/(?:http|https):\/\/plugins\/.../` (`Elaina-V3/src/src/otherThings.ts:8-24`); Sona faz o mesmo em `src/lib/plugin-resolver.ts:24-72`. Logo, servir em `https://draftsage/plugins/` quebraria esses plugins.

### 1.6 O que a 1.2 (pre-release) acrescenta

Tipos publicos em `12:packages/types/index.d.ts`:

- `context.fs` (PluginFS: `read/write/mkdir/stat/ls/rm`, escopo na pasta do plugin; `index.d.ts:26-31`, `63-95`), nativo em `12:core/src/renderer/v8_pluginfs.cc`.
- `Settings.{register,open,close,list}` com gaveta de configuracoes e hotkey (`index.d.ts:390-398`; `12:packages/preload/src/views/components/Settings/index.tsx:119`). JS.
- `Toast.{info,warning,loading,custom,dismiss,update}` e opcoes (`index.d.ts:151-168`). JS.
- `DataStore.flush()` com gravacao debounced (`index.d.ts:174-191`).
- `Pengu.autoUpdateCheck`, `Pengu.useTransparency` (`index.d.ts:404-421`; `12:core/src/renderer/renderer.cc:172-176`).
- JSON gravavel (`$write`) e imports `?dir` (`index.d.ts:253-312`; instalados por `12:packages/preload/src/preload/api/index.ts:5-6`), nativos (`v8_json_write.cc`, `v8_dir.cc`).

Nenhum plugin da amostra depende da 1.2 de forma obrigatoria; Elaina-V3 usa `context.fs` mas tem fallback (`isContextFSExist`, `Elaina-V3/src/src/utils/fileSystem.ts:6-39`).

---

## 2. O que o nosso injetor oferece hoje e lacunas

Hoje (`injector\core\preload\preload.js`):

- `window.__draftsageHost = { kind:'draftsage', version, hostApi:1, getBridgeConfig, storage }` (`preload.js:34-49`).
- `window.DataStore` compativel, mas sobre `localStorage` com prefixo `draftsage:` (`preload.js:11-31`, `52-66`), o mesmo backing do `storage` do painel.
- Contexto do painel com `rcp: undefined, socket: undefined` (`preload.js:71`); importa so `https://draftsage/panel/index.js` (`preload.js:73-93`).
- Scheme `https://draftsage/` com duas rotas: `/_bridge/config` e `/panel/...` (`scheme.cc:50-95`); path guard (`scheme_path.cc:6-61`); MIME fixo e curto (`mime.cc:22-41`); sem shims de modulo, sem resolucao sem extensao, sem `Range`; ACAO so para `https://riot:<app-port>` e `https://127.0.0.1:<app-port>` (`bridge_config.cc:48-53`).
- Renderer: so o eval sincrono do preload, sem V8 nativo (`renderer.cc:44-60`). Browser: sem hook de IPC, teclado ou janela (`browser.cc`).
- A spec 03 coloca "carregamento de plugins de terceiros" fora de escopo (03-injetor.md, 1.3). Suportar plugins e mudanca de escopo da spec.

Lacunas, por onde se resolve:

| Lacuna | Tipo de solucao |
|---|---|
| Host `https://plugins/` servindo a pasta de plugins | C++ no scheme existente (mais uma chamada a `register_scheme_handler_factory`), sem hook novo |
| Resolucao `/` -> `index.js`, sem extensao -> `.js` ou `/index.js`, decode de URI | C++ no scheme (`scheme_path.cc`) |
| Shims de modulo `.css`, `.json`, `?raw`, `?url`, assets | C++ no scheme; precisa do `resource_type` do request (`RT_SCRIPT`) |
| MIME de midia/fontes (mp4, webm, mp3, ogg, otf, avif, bmp) e `Range` | C++ no scheme (`mime.cc` e handler) |
| `Pengu.plugins` (lista do disco, filtrada) | renderer le a pasta e injeta a lista como string JSON no texto do preload antes do eval (sem V8 nativo) |
| `Pengu.version/superPotato/isMac`, `window.os` | JS (os via `navigator.userAgent`; `build` aproximado) |
| `rcp`, `socket` | JS, copiar `rcp/hooks.ts` e `rcp/socket.ts` (MIT). Funciona porque nosso preload ja roda sincrono antes dos scripts do client |
| loader com `init/load`, gate de `rcp-fe-common-libs` com teto 15 s, `load-hooks`, `@default`, `_`/`.` | JS |
| `DataStore` persistente e separado do painel | JS + persistencia (ver 4.3) |
| `CommandBar`, `Toast` (1.1.6 e 1.2), `Settings` (1.2) | JS (UI propria leve, sem SolidJS) |
| `restartClient`, `getScriptPath`, `reloadClient` | JS (`reloadClient` = `location.reload()`, aproximacao de `reload_ignore_cache`) |
| `openPluginsFolder` | nativo (ShellExecute) ou rota no daemon; no-op aceitavel |
| `openDevTools` | nativo (IPC + DevTools), proibido pela nossa politica (RNF-05): no-op com aviso |
| `Effect` | nativo (DWM + hook por pattern scan do fundo do CEF, removido do fork): no-op com aviso, `Pengu.useTransparency = false` |
| `context.fs`, `$write`, `?dir` (1.2) | nativo; fora da v1, plugins da amostra degradam |
| `https://riotclient/` | nativo; nao necessario para a amostra |
| Isolamento do token do daemon | ver 4.4; hoje inexistente |

---

## 3. Amostra de plugins e classificacao

Legenda: **A** = so shim JS; **B** = precisa da extensao do scheme handler (C++ no componente existente, sem hook novo); **C** = precisa de nativo novo (IPC, V8 ou janela). "Degrada" = a chamada pode virar no-op sem quebrar o plugin.

| Plugin (licenca, ultimo commit) | APIs usadas (onde) | Classe | Automacao / risco |
|---|---|---|---|
| nomi-san/balance-buff-viewer (MIT, 2026-12-09) | nenhuma global do Pengu; abre WAMP direto via `link[rel="riot:plugins:websocket"]` (`src/index.ts:128-136`); `index.js` faz `import './dist/index'` sem extensao | B (resolucao sem extensao) | nenhuma |
| nomi-san/ahri-theme (MIT, 2024-02) | `import './theme.css'` (`ahri-theme/index.js:1`); `url('./assets/bg.jpg')` e Google Fonts no CSS (`theme.css:1`, `28`) | B (shim CSS + assets) | nenhuma |
| egirlcatnip/acrylic-league-theme (2026-05) | `window.Effect.apply("mica")` (`index.js:15`), `import "./theme.css"` (`index.js:18`) | B + C (Effect); sem Effect o CSS carrega mas o visual translucido nao | nenhuma |
| iIlusion/FriendsNotifier (2023-10) | `init(context)` + `context.socket.observe` (`index.js:9-10`, `33`), `Toast`, `CommandBar.addAction` (`index.js:51`), `DataStore` | A | nenhuma |
| Elaina69/Invite-all-friends (2023-12) | `.js` de topo; `DataStore` (21x), `Toast.promise/success` (`Invite_all_friends.js:54`, `73`), POST em `/lol-lobby/v2/lobby/invitations` | A | convite em massa (spam) |
| nomi-san/permaban-plugin (2023-05) | `.js` de topo; import de CDN `https://cdn.jsdelivr.net/npm/nano-jsx/+esm` (`permaban.js:8`); POST `/process-control/v1/process/quit` (`permaban.js:15`) | A (nenhuma API) | pegadinha que fecha o client; codigo remoto |
| dumpsabfuck/auto-champion-select (GPL-3.0, 2026-09) | `index.js` reexporta `load` de `https://cdn.jsdelivr.net/npm/auto-champion-select@latest?min` (`index.js:8`); `DataStore`, `Toast.promise`, `CommandBar.addAction` (`src/command-bar-actions.js:197`) | A | auto pick/ban e aceite (`src/league-client-endpoints.js:2`, `26`); codigo remoto `@latest` |
| Nicetyone/league-lean (MIT, 2026-05) | `init(context)` guarda `socket` (`index.js:22-39`), `socket.observe` (`lcu.js:87`), `import "./styles/lean.css"` (`index.js:4`), `Toast`, `DataStore`, `openPluginsFolder`, `reloadClient` (`lib/self-update.js:24-32`) | A + B; `openPluginsFolder` degrada | auto-accept, auto lock-in, auto-honor (`features/`) |
| WJZ-P/sona (AGPL-3.0, 2026-12-18) | `context.rcp.postInit('rcp-fe-ember-libs', ...)` (`src/lib/ember-hook.ts:250`), `socket.observe` (`src/lib/lcu.ts:1908`), `getScriptPath` + `//plugins/<pasta>/` (`src/lib/plugin-resolver.ts:24-72`), `Effect.apply` (`src/lib/features.ts:1330`), `openDevTools` (`DebugPage.tsx:1083`), `reloadClient`, `openPluginsFolder`, `DataStore` (24x), `Toast`, `Pengu.version` (`AboutPage.tsx:30`) | A + B; Effect/DevTools/pasta degradam | auto-accept, auto-lock, auto-ban (`src/lib/lcu.ts:731`, `823-825`); baixa o core do jsDelivr e executa com `new Function` (`src/shell/index.ts:29`, `231`, `291`) |
| Elaina69/Elaina-V3 (MIT, 2026-11) | `Pengu.plugins` para achar escopo `@autor` (`src/src/otherThings.ts:35-38`), regex no stack por `https://plugins/` (`otherThings.ts:8-24`), `context.fs` da 1.2 com fallback (`src/src/utils/fileSystem.ts:6-39`), `rcp.postInit` (`src/src/plugins/skipHonor.js:136`, `198`), `socket.observe`, `Effect.apply/clear` (`customHomepage.ts:1286-1297`), `restartClient`, `openPluginsFolder(sub)`, `DataStore` (26x), `Toast`, imports `//plugins/<pasta>/config/*.js` | A + B; C para Effect e fs (degradam) | auto-accept (`src/src/plugins/autoAccept.ts:115`); importa dados de CDN (`src/src/theme/Cdn.ts:37`) |

Resumo:

- So shim JS (A) bastaria para 4 de 10: FriendsNotifier, Invite-all-friends, permaban, auto-champion-select.
- Com a extensao do scheme handler (A + B), funcionam todos os 10 nas funcoes principais. B e trabalho em codigo que ja temos (`scheme.cc`, `scheme_path.cc`, `mime.cc`), nao hook novo.
- Nativo novo (C) so melhora acrylic-league-theme (sem Effect o tema perde o efeito), Sona e Elaina (efeitos de janela, DevTools, PluginFS). Nenhum quebra se essas APIs forem no-op.
- 5 de 10 automatizam acoes no client (aceite, pick/ban/lock, honra, convites em massa) e 4 de 10 executam codigo baixado de CDN em tempo de execucao.

---

## 4. Desenho minimo proposto

### 4.1 Pasta de plugins

- Padrao: `%LOCALAPPDATA%\draftsage\plugins\`, mesma estrutura do Pengu (`x.js`, `x\index.js`, `@autor\x\index.js`; ignora `_*` e `.*`; ignora `@default\`).
- Opcao "usar a pasta do Pengu": caminho configuravel, sugerido `%LOCALAPPDATA%\PenguLoader\plugins` (ou o `plugins_dir` do `config` do Pengu, `116:core/src/config.cc:182-189`). Nesse modo, excluir sempre a pasta `draftsage` (o nosso proprio painel publicado como plugin Pengu, contrato C-09/C-17), senao o painel carrega duas vezes.
- O core le a pasta no renderer (como o Pengu faz em `renderer.cc:15-77`) e so lista entradas que estejam habilitadas em `%LOCALAPPDATA%\draftsage\plugins.json` (ver 4.5).
- Importar dados do Pengu: o daemon pode converter o `datastore` do Pengu (XOR com a chave publica de `v8_datastore.cc:6`) para o nosso formato, para Elaina/Sona nao perderem configuracoes.

### 4.2 Scheme

- Servir em `https://plugins/` (mesmo host do Pengu). Motivo: plugins populares dependem do host literal (Elaina, Sona; secao 1.5). `https://draftsage/plugins/` quebraria esses dois.
- Implementacao: no `hooked_create_context` (`browser.cc`), registrar uma segunda fabrica com dominio `plugins`, raiz = pasta de plugins, reaproveitando `resolve_scheme_path` (com guarda de traversal, que o Pengu 1.1.6 nao tem) e adicionando: resolucao sem extensao e `index.js`, decode de URI, shims de modulo para `RT_SCRIPT` (CSS/JSON/raw/url/assets, mesmo texto do `assets.cc:45-74`, MIT), MIME de midia e fontes, `Range`.
- O host `plugins` nunca serve `_bridge/*` nem nada fora da pasta. Nao servir arquivos de plugin desabilitado (o handler checa a mesma lista habilitada).
- ACAO: manter restrito a origem do LCUX, nao `*`.

### 4.3 Shim de compatibilidade (preload)

Um segundo bloco no `preload.js`, ativado so quando ha plugins habilitados, portando do Pengu (MIT, com cabecalho de atribuicao):

- `window.Pengu = { version: '1.1.6-compat', superPotato: false, isMac: false, plugins: [...], useTransparency: false }`, congelado. A lista vem injetada pelo renderer no texto do preload (substituicao de marcador, como ja fazemos com `@DRAFTSAGE_VERSION@`).
- `rcp` e `socket`: copia de `rcp/hooks.ts` e `rcp/socket.ts`. Efeito colateral bom: o painel passa a receber `context.socket` no modo injetor e o `observeLcu` deixa de ser no-op (`painel\src\host\adapter.ts:34-38`).
- Loader: mesmas regras do `loader.ts` (paralelo, `init` com `{rcp, socket, meta}` com o `meta.name` corrigido da 1.2, `load`/`default` no `load`, gate em `rcp-fe-common-libs` com teto de 15 s, `load-hooks`).
- `DataStore`: separado do storage do painel (prefixo ou arquivo proprio). Persistencia: o Pengu usa arquivo porque a origem da pagina inclui a porta (`https://riot:<app-port>`); se essa porta mudar a cada abertura do client, o `localStorage` atual (inclusive o do painel) nao persiste. A verificar no client. Se a porta variar: o renderer injeta o conteudo do arquivo no preload (leitura sincrona garantida) e as gravacoes vao por `PUT https://draftsage/_plugins/datastore` (debounced, como o `flush` da 1.2).
- `Toast` (API da 1.2, que inclui a da 1.1.6), `CommandBar` (Ctrl+K) e `Settings.register` minimo: UI leve propria em shadow DOM dentro de `#lol-uikit-layer-manager`, sem SolidJS.
- `restartClient`, `getScriptPath`: copia literal. `reloadClient`: `location.reload()`.
- No-op com `console.warn`: `Effect.*`, `openDevTools`, `openPluginsFolder` (ou rota no daemon para abrir a pasta, sem token de plugin, so `GET /v1/plugins/open-folder` restrito), `context.fs` ausente (plugins da 1.2 ja checam).
- Deteccao de host no painel continua correta: `detectHost` testa `__draftsageHost` antes de `window.Pengu` (`painel\src\host\adapter.ts:22-26`). Manter essa ordem e regra de contrato (C-17 diz "Pengu detectado por window.Pengu").

### 4.4 Isolamento do token do daemon

Problema atual: plugins rodam no mesmo realm JS e na mesma origem do painel. Qualquer script na pagina pode chamar `window.__draftsageHost.getBridgeConfig()` ou fazer `fetch('https://draftsage/_bridge/config')`, porque a origem `https://riot:<app-port>` e aceita (`bridge_config.cc:48-53`). O C-09 ja registra isso como risco aceito; com plugins de terceiros deixa de ser aceitavel.

Proposta em camadas (v1 barata, v2 forte):

1. Nonce de sessao: o core gera 128 bits aleatorios por processo browser, coloca no `extra_info` junto de `draftsage_main` (`browser.cc`, `hooked_create_browser`), o renderer le em `on_browser_created` e injeta no texto do preload. `/_bridge/config` passa a exigir o header `X-Draftsage-Nonce` igual, alem da origem. O nonce fica numa variavel do IIFE externo, nunca dentro do corpo de uma funcao exposta (para `Function.prototype.toString` nao vazar).
2. Capacidade em vez de global: `getBridgeConfig` sai de `window.__draftsageHost` (que fica so com `kind`, `version`, `hostApi`, `storage` do painel) e vai para o contexto passado ao `init` do painel (`context.draftsageHost`). Mudanca pequena no contrato da secao 6 do 00-visao-geral e em `painel\src\host\draftsage.ts`. Nao pode ser "uso unico" porque o painel redescobre a ponte quando o daemon reinicia (`painel\src\bridge\discovery.ts:28-35`).
3. Ordem: o preload importa e roda `init` do painel antes de importar qualquer plugin de terceiro; o painel captura `fetch` e `WebSocket` nativos no topo do modulo (hoje `discover` usa `fetch` global em tempo de chamada, `discovery.ts:28`, interceptavel por um plugin que troque `window.fetch`). `Object.freeze` em `__draftsageHost` e `defineProperty` nao gravavel.
4. Storage do painel fora do `DataStore` dos plugins (hoje compartilham o prefixo `draftsage:`, `preload.js:11-31`).
5. Lado do daemon (vale mesmo se 1-4 falharem): token nunca devolve a chave da Anthropic nem segredos; acoes com efeito (aplicar build, gastar tokens de IA) com limite de taxa e confirmacao no painel; log de uso por sessao.

Limite honesto: no mesmo realm, 1-4 sao defesa em profundidade, nao isolamento. Um plugin malicioso pode ler o DOM do painel e envenenar prototipos. Isolamento real (v2) e mover a parte do painel que fala com o daemon para um iframe de origem `https://draftsage` (origem diferente da pagina do client), com `/_bridge/config` aceitando so essa origem e o restante do painel na pagina falando com o iframe por `postMessage` validado. Plugins nao leem o DOM de um iframe de outra origem.

Contexto: um plugin de terceiro ja tem, por construcao, acesso total a LCU do usuario (faz `fetch('/lol-...')` com a autenticacao do client). O ganho do isolamento e proteger o que o daemon adiciona (IA, dados locais, acoes).

### 4.5 Toggle por plugin no painel

- O daemon (que ja escreve arquivos e tem a ponte autenticada) le a pasta de plugins e grava `%LOCALAPPDATA%\draftsage\plugins.json`: `{ "schema": 1, "third_party_enabled": false, "plugins": { "<entrada normalizada>": { "enabled": false } } }` (snake_case, C-00).
- Rotas novas no daemon, com o token do painel: `GET /v1/plugins` (lista, cabecalho JSDoc `@name/@author/@description/@link` quando houver) e `PATCH /v1/plugins/<id>`.
- O core so le esse arquivo (no renderer e no scheme `plugins`). Mudanca vale no proximo reload do client; o painel oferece "recarregar agora".
- Padrao: chave geral desligada e cada plugin novo desligado (opt-in). Ao ligar a chave geral, aviso explicito: plugins de terceiros rodam com o mesmo poder do client e podem violar os ToS.
- Kill switch existente (`runtime\disabled`) desliga tudo, inclusive plugins.

### 4.6 Riscos

- ToS da Riot e Pengu Usage Policy: 5 dos 10 plugins da amostra automatizam aceite de partida, pick/ban/lock-in, honra ou convites. Isso e exatamente o que a politica do Pengu proibe e o que mais pesa para ban (spec 03, 8.1). Como plugins rodam no mesmo realm, nao da para bloquear endpoints de forma confiavel. Medidas: nao distribuir, nao recomendar nem catalogar plugins; opt-in com aviso; opcionalmente uma lista de alerta (nao bloqueio) que marca no painel plugins que chamam `/lol-matchmaking/v1/ready-check/accept` ou `/lol-champ-select/v1/session/actions/*/complete`. O draftsage em si continua sem automacao.
- Codigo remoto: Sona (`new Function` de jsDelivr), auto-champion-select (`@latest`), Elaina e permaban importam codigo ou dados de CDN em tempo de execucao. A pasta local nao representa o que roda; um commit malicioso no upstream entra direto no client.
- Pasta gravavel pelo usuario: qualquer processo do usuario pode largar um `.js` que roda dentro do client com acesso a LCU. O nosso core exige pasta so de admin para a DLL; plugins abrem essa porta no nivel JS. Mitigacao: opt-in por entrada (arquivo novo nao roda sem ser habilitado no painel); opcional, guardar hash do `index.js` no `plugins.json` e pedir reconfirmacao quando mudar.
- Pegadinhas/destrutivos: permaban fecha o client (`/process-control/v1/process/quit`).
- Superficie do injetor: servir uma segunda pasta aumenta o codigo do scheme e a chance de bug de traversal; reaproveitar `resolve_scheme_path` e os testes de nivel 1.
- Conflito com o Pengu: um so Debugger no IFEO. Se o usuario reativar o Pengu, o painel volta ao modo Pengu (C-09) e os plugins rodam pelo Pengu; nada a fazer no injetor.
- Licencas: copiar `rcp/hooks.ts`, `rcp/socket.ts`, `loader.ts`, `load-hooks.ts` e os shims do `assets.cc` e permitido (MIT) com aviso em `THIRD_PARTY_NOTICES.md`. Sona e AGPL e auto-champion-select GPL: so executamos o codigo que o usuario instalou, nao copiamos nem redistribuimos.
- Manutencao: o contrato `riotPlugin.announce:*`/`registrationHandler` e o `_endpoint` do socket sao internos da Riot; quando mudarem, quebram Pengu e nos ao mesmo tempo.

### 4.7 Estimativa de tamanho (ordem de grandeza)

- Scheme `plugins` + resolucao + shims + MIME + Range: algumas centenas de linhas de C++ e testes doctest para resolucao e traversal.
- Renderer: varredura da pasta, leitura de `plugins.json` e injecao de lista/nonce no preload: dezenas de linhas.
- Preload/shim: cerca de 400 a 600 linhas de JS (rcp + socket + loader + DataStore + Toast/CommandBar/Settings minimos).
- Daemon: rotas `/v1/plugins`, `plugins.json`, conversao do `datastore` do Pengu.
- Painel: tela de plugins com toggles e aviso; receber `getBridgeConfig` pelo contexto; capturar `fetch`/`WebSocket`.

---

## 5. Pendencias a verificar

- Se a porta de `https://riot:<app-port>` muda a cada abertura do client (decide se `localStorage` serve para o `DataStore`; afeta tambem o `storage` atual do painel).
- Se o CSP atual do `index.html` do LCUX permite `import` de `https://cdn.jsdelivr.net` (plugins da amostra dependem; o design do Pengu diz que o CSP foi relaxado, `12:docs/design.md:334`).
- Se `get_resource_type` retorna `RT_SCRIPT` para `import()` dinamico no CEF 108 da forma que o `assets.cc` assume (o Pengu depende disso; testar no nosso handler).
- Comportamento de sync XHR ou leitura no renderer para o `DataStore` antes de qualquer `init`.
