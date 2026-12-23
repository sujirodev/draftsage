# Pesquisa: como o Pengu Loader injeta no client do LoL

Data da pesquisa: 2026-12-21.

Fonte principal: codigo-fonte de https://github.com/PenguLoader/PenguLoader (o antigo PenguLove/PenguLoader nao existe mais; `gh api repos/PenguLove/PenguLoader` retorna 404). Clone somente leitura em
um diretorio temporario local (`<scratchpad>\pengu-src\pl`). Nada foi compilado nem executado.

Branches lidos:

- `main`: ultimo commit 2024-11-25 (base do v1.1.6 em diante, ja com CEF 108).
- `release/v1.1.6`: o que esta em producao (loader WPF/.NET Framework em `loader/`).
- `feat/app-hub`: o mais recente, ultimo commit 2026-08-10. E a reescrita v1.2.0 (core C++ + `boot.dll` + app .NET 10). Os caminhos citados abaixo sao deste branch, salvo indicacao. O documento `docs/design.md` deste branch descreve a arquitetura inteira e foi conferido contra o codigo.

Verificacao local: `C:\Riot Games\League of Legends\libcef.dll` nesta maquina tem versao `108.4.13+ga98cd4c+chromium-108.0.5359.125` (arquivo de 2026-12-18). Ou seja, o client atual ainda usa CEF 108, o mesmo que o Pengu suporta (submodulo `core/cef` aponta para `PenguLoader/cef-headers`, branch `5359` = Chromium 108).

---

## 1. Mecanismo de ativacao

### Windows, modo padrao: IFEO "Debugger" + rundll32

O loader grava no registro (HKLM, exige admin na primeira vez):

```
HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe
    Debugger = rundll32 "<dll>", #6000
```

- v1.1.6 e Tauri (`packages/hub/src-tauri/src/windows/mod_ifeo.rs`, linha 33): `rundll32 "<pasta>\core.dll", #6000`, apontando direto para o core.
- v1.2.0 / app-hub (`app/Pengu.Windows/Activation/IfeoAction.cs`, `BootStubInstaller.cs`): `rundll32 "%ProgramData%\.pengu\boot.dll", #6000`. O `boot.dll` (`core/boot/main.cc`, `core/boot/trust.cc`) fica numa pasta de admin, le um ponteiro por usuario em `%LOCALAPPDATA%\.pengu\active`, verifica uma assinatura ECDSA P-256 embutida numa secao `.pengu` do `core.dll` mais Authenticode (`core/boot/main.cc:176`, `trust::verify`) e so entao injeta. Se a verificacao falhar, o client abre sem plugins e o motivo vai para `%LOCALAPPDATA%\.pengu\boot.log`.

Fluxo de lancamento (`core/src/bootstrap.cc`, compartilhado entre boot.dll e core.dll; no `main` esta em `core/src/dllmain.cc`, funcao `_BootstrapEntry`):

1. O Windows, ao ver o IFEO, executa `rundll32 ... #6000 <linha de comando original do LeagueClientUx.exe>`.
2. `CreateProcessW` com `CREATE_SUSPENDED | DEBUG_ONLY_THIS_PROCESS` (o flag de debug evita que o IFEO dispare de novo).
3. `NtQueryInformationProcess(..., 30 /*ProcessDebugObjectHandle*/)` + `NtRemoveProcessDebug` + `NtClose`: remove o debugger logo em seguida, para o processo nao rodar debugado.
4. Injecao classica: `VirtualAllocEx` + `WriteProcessMemory` + `CreateRemoteThread(LoadLibraryW, caminho_da_dll)` (`bootstrap.cc:145-147`).
5. `ResumeThread` e `WaitForSingleObject` no processo (o rundll32 precisa viver a sessao toda, porque o `LeagueClient.exe` espera pelo processo que ele criou).
6. Novidade da v1.2.0: usa `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS` (`bootstrap.cc:120`) para reparentar o LeagueClientUx sob o `LeagueClient.exe`, corrigindo o handoff do Discord (issue #106). Best effort; se falhar, lanca normal.

Motivo de usar rundll32 em vez de exe proprio (comentario em `BootStubInstaller.cs` e `docs/design.md` 2.3): um exe desconhecido registrado como IFEO Debugger foi quarentenado pelo Defender mesmo assinado; rundll32 e assinado pela Microsoft.

### Processos filhos (renderer)

IFEO so pega o processo pai. Dentro do `LeagueClientUx.exe`, o core faz hook inline de `CreateProcessW` (`core/src/dllmain.cc`, `Hooked_CreateProcessW`): quando a linha de comando contem `LeagueClientUxRender.exe` e `--type=renderer`, cria suspenso, injeta a propria DLL pelo mesmo metodo `CreateRemoteThread/LoadLibraryW` e resume. GPU, utility e crashpad sao ignorados.

### Windows, modo alternativo: symlink + DLL proxy

`packages/hub/src-tauri/src/windows/mod_symlink.rs`: cria `<LoL>\version.dll` como symlink para o `core.dll` (exige admin ou Developer Mode). O `core/src/dllproxy.cc` reexporta todas as funcoes de `version.dll`, `d3d9.dll` e `dwrite.dll`, carregando a DLL real de `System32` (ou `SysWOW64`) sob demanda. Nesse modo nao ha bootstrap; o loader do Windows carrega a DLL pela ordem de busca, e o `DllMain` faz o resto.

### macOS

- v1.1.x/main: `insert_dylib` (`core/insert_dylib.c`) adiciona `LC_LOAD_DYLIB` num `libEGL.dylib` do client (dispara o reparo do client da Riot).
- v1.2.0 (`app/Pengu.MacOS/Activation/LcuxWatcher.cs`, `RespawnAction.cs`): vigia `proc_listpids` a cada 5 ms, da `SIGSTOP` no `LeagueClientUx` novo, le argv/envp via `KERN_PROCARGS2` e relanca com `DYLD_INSERT_LIBRARIES=core.dylib`. O original fica parado (nao e morto). Fora do nosso escopo (Windows), so para referencia.

### Diferencas entre versoes

| Versao | Loader | Ativacao Windows | CEF |
| --- | --- | --- | --- |
| v0.6 / v1.0.x (2023) | WPF | IFEO -> core.dll #6000 | 91 |
| v1.1.6 (2024-12-02, ultima estavel) | WPF/.NET Framework (`loader/` em `release/v1.1.6`) | IFEO -> core.dll #6000, ou symlink | 108 |
| main (2024-11) | Tauri/Rust + SolidJS (`loader/src-tauri`) | IFEO ou symlink | 108 |
| v1.2.0 (pre-release 2026-07-31, branch `feat/app-hub`) | .NET 10 (`app/`), Tauri ainda presente em `packages/hub` | IFEO -> boot.dll (assinatura) -> core.dll, reparent | 108 |

---

## 2. Como o core se engancha no CEF

Estilo geral (`core/src/pengu.h`, `docs/design.md` 2.2): usa a API C do CEF (`cef_*_t`, structs de ponteiros de funcao), sem `libcef_wrapper`. Os headers vem do submodulo `core/cef`.

### Mecanismo de hook

`core/src/hook.h`: hook inline proprio, sem Detours/MinHook. Sobrescreve os 12 primeiros bytes da funcao alvo com `movabs rax, <addr>; jmp rax` (x64) e, para chamar o original, restaura temporariamente os bytes (classe `Restorable`, com mutex). `hook(lib, proc, fn)` resolve o alvo por `GetProcAddress` nos exports do `libcef.dll`.

### Checagem de versao

`core/src/libcef.cc`, `check_libcef_version`: chama `cef_version_info(0)` e compara com `CEF_VERSION_MAJOR` dos headers. Se diferente, mostra "Pengu does not support your Client version." e nao hooka nada. Foi exatamente essa a mensagem das issues #127 e #129 quando o client foi de CEF 91 para 108 em 2024.

### Processo browser (`LeagueClientUx.exe`), `core/src/browser/browser.cc`

Exports hookados (`HookBrowserProcess`, linhas ~300-318):

- `cef_initialize`: troca `app->on_before_command_line_processing` pelo hook; preenche `cache_path`/`root_cache_path` apenas se a Riot deixou vazio; liga `persist_user_preferences` se DevTools estiver habilitado.
- `OnBeforeCommandLineProcessing` (hook do callback, nao export): captura `--riotclient-app-port` e `--riotclient-auth-token` antes de o CEF remove-los; remove `--no-proxy-server` se configurado; adiciona `--remote-debugging-port=<n>` se `debug_port` estiver no config; `--disable-web-security` se `insecure_mode`; switches de otimizacao; `--log-severity=disable`.
- `cef_browser_host_create_browser`: se a URL comeca com `https://riot:` e termina em `/bootstrap.html`, e o browser principal. Marca `extra_info["is_main"]` (que o CEF repassa ao renderer) e hooka o client: `get_keyboard_handler` (F12, Ctrl+Shift+R etc., `keyboard.cc`), `get_life_span_handler` (janela/transparencia, `window.cc`) e `on_process_message_received` (IPC renderer -> browser: `@open-devtools`, `@reload-client`, `@set-window-vibrancy`, `@set-window-theme`).
- `cef_request_context_create_context`: registra dois scheme handlers via `register_scheme_handler_factory`: `https://plugins/` (`assets.cc:416-419`, serve arquivos da pasta de plugins como modulos ES, com shims estilo Vite para `.css`, `.json`, `?raw`, `?url`, imagens, Range requests e `Cache-Control: no-store` para JS) e `https://riotclient/` (`riotclient.cc`, proxy opcional para a API do Riot Client com Basic auth injetado).
- Alem disso: hook de `CreateProcessW` (renderers), `ShowWindow`/`SetWindowPos` no "silent mode" (`window.cc:126-128`), e um hook achado por pattern scan de bytes (`41 83 F8 01 74 0B 41 83 F8 02 75 0A 45 31 C0`) em `CefContext::GetBackgroundColor`, nao exportado, para forcar fundo transparente (`libcef.cc`). Esse pattern quebra a cada CEF major.

### CSP

Nao ha hook de CSP no codigo. A solucao e usar o esquema `https` com host sintetico (`https://plugins/...`), que passa pela CSP do `index.html` do client (explicado em `docs/design.md` 3.4). A opcao `insecure_mode` adiciona `--disable-web-security`, mas e opcional.

### Remote debugging

Existe, desligado por padrao: config `debug_port` faz o core anexar `--remote-debugging-port` no `OnBeforeCommandLineProcessing` (`browser.cc`). DevTools embutido via `show_dev_tools` com um `DevToolsClient` proprio (`devtools.cc`).

### Processo renderer (`LeagueClientUxRender.exe --type=renderer`), `core/src/renderer/renderer.cc`

- Hook do export `cef_execute_process` (linha 388). Dentro dele troca `app->get_render_process_handler` e, no handler retornado, substitui `on_context_created` e `on_browser_created`.
- `OnBrowserCreated`: `is_main_ = extra_info tem "is_main"`.
- `OnContextCreated`: se `is_main_` e a URL do frame comeca com `https://riot:` e termina em `/index.html`, entao:
  - `window.os = { name, version, build }`;
  - `window.__native = { OpenDevTools, OpenPluginsFolder, ReloadClient, SetWindowTheme, SetWindowVibrancy, LoadDataStore, SaveDataStore, ... }` via um `cef_v8handler_t` unico (`v8_helper.cc`, `v8_datastore.cc`; no app-hub tambem `v8_pluginfs.cc`, `v8_dir.cc`, `v8_json_write.cc`);
  - `window.Pengu = { version, plugins: [lista de entradas achadas no disco], disabledPlugins, superPotato, isMac }`;
  - executa o preload com `cef_v8context_t::eval` sincrono (no `main` era `frame->execute_java_script`, que e assincrono; a mudanca garante que o preload roda antes dos scripts do client disparam `riotPlugin.announce:*`).
- O preload e embutido na DLL em release: o build do Vite gera `packages/preload/dist/preload.g.h` com um array C, incluido no `renderer.cc`. Em debug le `preload.js` do disco.

### Preload e plugins (`packages/preload/src/preload/`)

- `loader.ts`: filtra plugins desabilitados (hash FNV-1a), faz `await import('https://plugins/' + entrada)`, chama `init({ rcp, socket, meta })` se exportado e registra `load`/`default` no evento `load`.
- `api/native.ts`: captura `window.__native` e apaga do escopo global.
- `api/DataStore.ts`: `DataStore.{has,get,set,remove}`, persistido pelo core em arquivo JSON com XOR, gravacao assincrona (`v8_datastore.cc:10`).
- `api/Effect.ts`: `Effect.apply/clear/setTheme` (mica, acrylic, blur).
- `rcp/hooks.ts`: intercepta `document.dispatchEvent` para eventos `riotPlugin.announce:<nome>` dos plugins internos do client (`rcp-fe-*`), oferecendo `rcp.preInit`, `rcp.postInit`, `rcp.whenReady`, `rcp.get`.
- `rcp/socket.ts`: WebSocket WAMP no endpoint interno do LCDS, `socket.observe(api, listener)` para eventos `OnJsonApiEvent_*`.
- `load-hooks.ts`: polyfill para listeners de `load`/`DOMContentLoaded` registrados tarde.
- Estrutura de plugins aceita: `plugins/x.js`, `plugins/x/index.js`, `plugins/@autor/x/index.js`.

---

## 3. Linguagens, build, tamanho e dependencias

Linguagens segundo a API do GitHub (bytes): C++ 117.738, TypeScript 96.669, Rust 55.665, C 15.557, Objective-C++ 5.955.

| Componente | Linguagem | Build | Linhas (contadas com wc -l no branch feat/app-hub) |
| --- | --- | --- | --- |
| core (`core/src`, sem headers CEF) | C++20 (+ ObjC++ no mac) | CMake + Ninja (CI) e `core.vcxproj` (Visual Studio), MSVC com `/permissive` obrigatorio; `make` no macOS | cerca de 6.800 |
| boot (`core/boot`) | C++ | CMake / vcxproj | cerca de 800 |
| preload (`packages/preload/src/preload`) | TypeScript, Vite gerando IIFE | pnpm + Vite | cerca de 1.400 (fora a UI SolidJS em `views/`) |
| loader v1.2.0 (`app/`) | C# .NET 10 (WebView2/WKWebView, AOT) | dotnet | cerca de 8.700 |
| loader transicional (`packages/hub`) | Rust (Tauri) + SolidJS | cargo + pnpm | nao contado |

Dependencias do core: apenas os headers C do CEF 108 (`PenguLoader/cef-headers`, branch 5359), Win32 e ntdll. Sem Detours, sem MinHook, sem libcef_wrapper, sem link com `libcef.lib` (tudo via `GetProcAddress`). Testes com doctest vendorizado (`core/tests/vendor/doctest.h`).

---

## 4. Licenca

`LICENSE` no `main`, em `release/v1.1.6` e em `feat/app-hub`: MIT, "Copyright (c) 2024 Pengu Loader". Historico: WTFPL em 2023 (commit 0f182f6), voltou para MIT em 2024-11-09 (commit 58ec23a, "back to MIT license"). A API do GitHub tambem reporta `MIT`.

O que a MIT permite: usar, copiar, modificar, mesclar, publicar, distribuir, sublicenciar e vender, inclusive fork e copia de trechos para projeto proprio, com codigo fechado ou outra licenca.

Obrigacao unica: incluir o aviso de copyright e o texto da permissao "em todas as copias ou partes substanciais do Software". Na pratica: manter o `LICENSE` original (ou um `THIRD_PARTY_NOTICES`) junto do nosso codigo que derivar do core. Sem garantia de nenhum tipo.

Observacoes:

- Os headers do CEF (`core/cef`) sao de outro repo e tem licenca propria (BSD do CEF); nao conferi o arquivo de licenca daquele submodulo.
- Se reaproveitarmos o `boot.dll`, a chave publica embutida (`core/boot/trust_key.h`) e do projeto Pengu; um fork precisa gerar a propria chave (`build/new-trust-key.ps1`) ou remover a verificacao.
- `steele123/maoloader` (fork em Rust, citado abaixo) nao tem licenca declarada pela API do GitHub, entao nao pode ser copiado.

---

## 5. Pontos de quebra historicos e manutencao

Quebras confirmadas nas issues:

- #127 (2024-08-13) e #129 (2024-10-10): "Pengu does not support your Client version" quando o PBE e depois o live passaram de CEF 91 para 108. Correcao exigiu novos headers (commit bf18f34 "core: switch to cef 108"), `root_cache_path` (d6aef96) e, no mac, comentar linhas no `browser.cc`. Release corrigido: v1.1.2 (2024-08-26).
- Commit e0e3213: "fix: 14.20 command line conflict" (patch 14.20 do client mudou a linha de comando).
- #90 "Bootstrapper failed with error 0x5", #85 "Application Error in rundll32.exe", #48 "NtCreateUserProcess returns XXXXXXXX", #121/#64/#63/#54 "Failed to perform activation": problemas do caminho IFEO/rundll32 (permissao, antivirus).
- #106: handoff de stream do Discord quebrado pelo rundll32 intermediario (resolvido com reparent na v1.2.0).
- #108 (2024-01): duvida sobre Vanguard; usuarios relataram que funcionou com Vanguard. Um usuario relatou ban em 2024-05 usando plugin de auto-accept e auto-pick (repo Kennn-dev/aram-pengu-loader-plugin); o mantenedor sugeriu que foi outra ferramenta (lobby reveal). Causa nao confirmada.
- #146 (2026-07-16, aberta): pergunta se o projeto ainda sera atualizado; um comentario de 2026-09-29 especula que a Riot vai fundir lobby e jogo depois do Worlds. Isso e boato, nao confirmei nada sobre isso.

Pontos frageis segundo o proprio codigo/doc: checagem rigida de `CEF_VERSION_MAJOR`; pattern de bytes do `GetBackgroundColor`; deteccao por URL (`https://riot:...bootstrap.html` e `/index.html`); captura de credenciais do Riot Client na linha de comando (o doc chama de "acknowledged-fragile"); nomes de exe.

Frequencia de manutencao:

- Releases estaveis: v1.1.0 (2023-09), v1.1.2 (2024-08), v1.1.3 (2024-08), v1.1.4 (2024-10), v1.1.6 (2024-12-02, ultima estavel).
- Pre-releases: v1.2.0-dev.328.1 e v1.1.6-main-ready.325.1 (ambas 2026-07-31).
- Commits por mes (branch feat/app-hub): ativo em 2023, esparso em 2024, nada entre 2024-12 e 2026-04, depois 8 commits em 2026-05 e 7 em 2026-08. O repo teve push em 2026-12-17 (pela API), mas nao identifiquei em qual branch.
- Conclusao: o CEF so mudou de major uma vez em cerca de 3 anos (91 -> 108); como a v1.1.6 de 2024 ainda casa com o CEF 108 do client local, ela provavelmente ainda funciona hoje, mas nao testei.

---

## 6. Alternativas open source

| Projeto | O que e | Licenca / atividade | Observacao |
| --- | --- | --- | --- |
| PenguLoader/pengu-rust | Reimplementacao do core em Rust | MIT, push 2026-12-07, 4 estrelas | README: bootstrapper IFEO e symlink e hooks prontos; assets de plugin, preload e plugins de usuario ainda nao feitos. Incompleto. |
| steele123/maoloader | Fork em Rust + Tauri + SvelteKit, "inspired heavily by PenguLoader" | Sem licenca declarada, push 2026-12-16 | `dll/src/cef.rs` hooka os mesmos 4 exports (`cef_initialize`, `cef_browser_host_create_browser`, `cef_request_context_create_context`, `cef_execute_process`). Nao pode ser copiado sem licenca. |
| Triggered0/lcu-mcp | Servidor MCP: LCU REST, WAMP e CDP | MIT, push 2026-09-29 | O acesso ao DOM via CDP depende do Pengu Loader expor a porta de debug. Nao injeta nada sozinho. |
| LeagueAkari/LeagueAkari | Toolkit Electron sobre a LCU API | MIT, push 2026-12-20 | Nao injeta no client; o `remote-debugging-port` no codigo e do proprio Electron. |
| baseballlover723/lcu-plugin-manager | Gerenciador de "plugins" em JS | GPL-3.0, push 2023-11 | Pelo README, sao plugins externos; nao verifiquei se injeta UI. Parece abandonado. |
| Plugins de terceiros (awesome-pengu, Elaina-theme, sona, ReimaginedLC, rumi-chan/league-client-mcp) | Plugins/temas | varios | Todos rodam sobre o Pengu; nao sao injetores. |

Caminhos mais simples, avaliados:

- **Remote debugging (CDP) sem DLL**: o Pengu adiciona `--remote-debugging-port` de dentro do `OnBeforeCommandLineProcessing`, o que prova que o CEF do client aceita o switch quando ele chega por ali. Nao confirmei se o switch funciona quando so e adicionado na linha de comando do processo (por exemplo, por um wrapper IFEO que relanca o `LeagueClientUx.exe` com o argumento extra), porque o app da Riot pode mexer na linha de comando no proprio callback. Se funcionar, daria para injetar o painel com `Page.addScriptToEvaluateOnNewDocument` a partir do daemon Python, sem DLL. Custos: ainda precisa do IFEO (ou outro jeito de mudar o argv), abre uma porta de controle total do client em loopback (o Pengu deixa isso desligado e sem documentacao por ser superficie de ataque), e o script entra depois do que entra com o `eval` sincrono do Pengu, entao perde a interceptacao do `riotPlugin.announce`. Nao achei projeto open source ativo que faca so isso.
- **Proxy de rede**: nao achei projeto que injete UI por proxy. A propria opcao `use_proxy` do Pengu so remove `--no-proxy-server`. Nao confirmei viabilidade (o client carrega a UI de `https://riot:<token>@127.0.0.1:<porta>`, local).
- **Painel fora do client**: o daemon Python pode mostrar uma janela propria (overlay ou app) usando so a LCU API. Nao mexe no client e e o caminho de menor risco, mas nao fica "dentro" do client.

---

## 7. Politica da Riot e risco de ban

Fatos verificados:

- Termos de Servico da Riot (ultima modificacao 2024-12-01, https://www.riotgames.com/en/terms-of-service): secao 3.2 proibe "reproduction, redistribution, or modification of the Riot Services"; secao 7.1 item 11 proibe "Using any unauthorized third party programs, including mods, hacks, cheats". Um injetor de UI no client e, pela letra dos termos, um mod nao autorizado.
- Pagina "Riot's Stance" sobre apps de terceiros (https://support.riotgames.com/en-us/riot/events/third-party-applications): o foco e "applications that impede the competitive nature of our games"; proibido expor informacao ofuscada, "Taking actions on your behalf (botting or scripting)", tirar conclusoes durante a partida, alterar o campo de visao. Penas variam e incluem banimento permanente para uso "consistent, blatant". Auto-accept e auto-pick nao sao citados nominalmente; podem cair em "actions on your behalf". Nao confirmei a interpretacao da Riot.
- Politica da LCU API (https://developer.riotgames.com/docs/lol): "not officially supported for use with third party applications", sem garantias; pede registrar o app no Developer Portal informando endpoints usados. Post de 2019 (https://www.riotgames.com/en/DevRel/changes-to-the-lcu-api-policy) dizia que so endpoints aprovados podem ser usados.
- Politicas gerais do Developer Portal (atualizadas 2025-05-29): produtos nao podem criar vantagem injusta; nao falam de injecao no client.
- Bloqueio de acesso a memoria do jogo a partir de 2026-10-06 (https://support.riotgames.com/en-us/riot/performance/game-memory-access-removed-for-third-party-apps): fala de "game memory" e "game client"; nao menciona o LeagueClientUx nem mods de UI. Diz que o bloqueio em si nao gera ban.
- Nao encontrei nenhuma declaracao oficial da Riot sobre o Pengu Loader especificamente.
- A afirmacao do `docs/design.md` do Pengu de que LeagueClientUx e LeagueClientUxRender estao fora do escopo do Vanguard e do proprio projeto; nao achei fonte oficial da Riot que confirme.

Avaliacao: o Pengu existe desde 2021 com uso amplo e nao ha relato confirmado de ban por ele sozinho; o unico relato (issue #108) envolvia automacao de champ select e a causa nao foi esclarecida. O risco real parece vir mais do que o plugin faz (automacao, revelar informacao escondida como lobby reveal) do que da injecao na UI. Mesmo assim, tecnicamente viola os ToS e a Riot pode mudar de postura sem aviso. Nao tocar no `League of Legends.exe` e manter as acoes automatizadas dentro do que a LCU API ja expoe reduz, mas nao elimina, o risco.

---

## Recomendacao

**Fork/adaptacao do core do Pengu, nao escrever do zero.**

Motivos:

- MIT permite fork e copia; obrigacao e so manter o aviso de copyright.
- O nucleo que importa e pequeno e esta resolvido: bootstrap IFEO (cerca de 300 linhas em `bootstrap.cc`), hook inline (`hook.h`), hook de `CreateProcessW`, 4 exports do libcef (`cef_initialize`, `cef_browser_host_create_browser`, `cef_request_context_create_context`, `cef_execute_process`), `OnContextCreated` com `eval` sincrono do preload e o scheme handler `https://plugins/`. Reescrever isso gasta tempo para chegar no mesmo lugar e herdar os mesmos pontos de quebra.
- O CEF do client local (108) e o mesmo dos headers do Pengu, entao o core atual deve funcionar sem ajuste de versao (nao testei).

Escopo sugerido para o nosso injetor (cortar do Pengu): manter bootstrap IFEO via rundll32, `CreateProcessW` hook, os 4 hooks CEF, `https://plugins/` (ou um unico arquivo do nosso painel), preload proprio pequeno com ponte para o daemon Python (WebSocket/HTTP em localhost). Remover transparencia/pattern scan, Effect, riotclient proxy, super potato, DevTools custom, macOS, boot.dll assinado (ou manter com chave propria, se for distribuir). Isso deve ficar em torno de 1.500 a 2.500 linhas de C++ (estimativa minha, nao medida).

Linguagem: C++20 com MSVC e CMake, igual ao upstream. Os headers C do CEF encaixam direto e o diff com o upstream fica simples de acompanhar quando o CEF mudar. Rust e viavel (pengu-rust e maoloader provam), mas o pengu-rust esta incompleto e o maoloader nao tem licenca; Rust exigiria bindgen dos headers CEF e reescrita. O plugin/painel dentro do client em TypeScript; o daemon segue em Python.

Alternativa ainda mais barata para validar o produto antes: rodar nosso painel como plugin do proprio Pengu Loader (v1.1.6) e so depois trocar pelo injetor proprio, mantendo a mesma API JS.

Estimativa de esforco (uma pessoa com experiencia em C++/Win32, estimativa minha):

- Fork enxuto do core + preload minimo + ponte com o daemon: 1 a 2 semanas.
- Instalador/ativacao (IFEO com admin, desinstalar, lidar com antivirus): mais 3 a 5 dias.
- Do zero, sem olhar o Pengu: 3 a 6 semanas, com mais risco nos detalhes (IFEO recursivo, debug object, renderer filho, timing do preload).
- Manutencao: baixa enquanto o client ficar no CEF 108; quando a Riot trocar de CEF major (aconteceu uma vez em cerca de 3 anos), atualizar headers e revisar os hooks, de dias a 2 semanas.
