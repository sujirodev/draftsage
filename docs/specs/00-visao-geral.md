# Spec 00: Visao geral e contratos entre etapas

Versao: 1.0 (2026-12-21). Escrita pela revisao de consistencia das specs 01 a 04.

Este documento e a **fonte unica da verdade** para tudo que cruza a fronteira entre etapas: nomes de arquivos, caminhos, porta, token, formato das mensagens, nomes de eventos, versoes de contrato e codigos de saida. Quando uma spec de etapa divergir daqui, vale este documento; a spec da etapa continua dona dos detalhes internos.

Specs:

- `01-daemon.md`: daemon Python (LCU, features, builds, Claude, API local). Dono da API HTTP/WS.
- `02-painel.md`: painel JS/TS dentro do client. Dono do contrato de host (`window.__draftsageHost`) e do manifesto do painel.
- `03-injetor.md`: boot + core C++ (fork enxuto do Pengu). Dono do comportamento do boot/core e do arquivo de status do injetor.
- `04-instalador.md`: setup Inno, launcher/tray/atualizador (dentro do executavel do daemon). Dono dos caminhos de instalacao, do IFEO, da CLI de sistema e do manifesto de update.
- `05-matchup.md`: matchup na champ select (oponente provavel da rota, runas e arsenal com WR do confronto). Daemon dono dos dados e da API; painel dono do card.
- `06-plugins.md`: plugins da comunidade do Pengu 1.1.6 no injetor (host `https://plugins/`, camada de compatibilidade no preload, toggles por plugin, nonce do `_bridge/config`). Injetor dono do host e do preload; daemon dono de `plugins.json` e das rotas; painel dono da secao de plugins.

Regras de produto que valem para todas: nada de automacao dentro da partida, nada no processo `League of Legends.exe`, nada de lobby reveal, dodge ou quit de champ select. Automacoes de champ select (auto-accept, auto-ban, auto-lock) desligadas por padrao e so com aceite de risco; import de runas/feiticos/item sets e sugestoes ligados.

---

## 1. Diagrama do sistema

```
                    GitHub Releases (latest-<canal>.json + .sig, setup.exe)
                                     ^ HTTPS (usuario comum)
                                     |
+------------------------------ sessao do usuario, NAO elevado -------------------------------+
|                                                                                              |
| HKCU Run -> "C:\Program Files\draftsage\daemon\draftsage.exe" run --idle                     |
|   +--------------------------------------------------------------------------------------+  |
|   | draftsage.exe (PyInstaller onedir, 1 processo, 1 loop asyncio + thread da tray)        |  |
|   |  etapa 4: launcher/ tray/ activation/ updater/ pengu_mode/ diag/  (secao [system])    |  |
|   |  etapa 1: lcu/ (discovery = ClientWatch)  core/  features/  builds/  llm/  api/       |  |
|   |           API FastAPI http://127.0.0.1:48410/v1  (REST + WS /v1/events, Bearer)       |  |
|   +-------+----------------------+--------------------------------+----------------------+  |
|           | REST+WAMP (TLS        | grava                           | HTTPS                   |
|           | riotgames.pem)        v                                 v                         |
|           |      %LOCALAPPDATA%\draftsage\  bridge.json  token  config.toml  state.db        |
|           |                                runtime\{active,disabled,boot-state.json,         |
|           |                                         injector-status.json}  logs\             |
|           |                                                     OP.GG MCP, Lolalytics,        |
|           |                                                     Mobalytics, DDragon/CDragon,  |
|           |                                                     Anthropic API                 |
+-----------|----------------------------------------------------------------------------------+
            |
   LeagueClient.exe --CreateProcess--> IFEO HKLM64 LeagueClientUx.exe Debugger
            |        rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000   (etapa 3)
            |              le runtime\active, verifica core, injeta, aguarda o client fechar
            v
   LeagueClientUx.exe (CEF 108, LCU)  <-- C:\Program Files\draftsage\versions\x.y.z\draftsage-core.dll
     |  scheme https://draftsage/panel/  (serve versions\x.y.z\panel\)
     |  https://draftsage/_bridge/config (POST com nonce de sessao; le bridge.json)
     |  https://plugins/  (so plugins ligados em plugins.json; spec 06)
     v
   LeagueClientUxRender.exe --type=renderer  <-- draftsage-core.dll
     preload -> window.__draftsageHost -> import('https://draftsage/panel/index.js')
             -> depois do painel: import('https://plugins/<entrada>') dos plugins ligados
     painel (etapa 2) --HTTP/WS 127.0.0.1:<porta>/v1 + Bearer--> daemon

   Modo Pengu (fase 1, sem IFEO nosso):
     Pengu Loader -> import('https://plugins/draftsage/index.js')
     painel le <plugins>\draftsage\bridge.json (copia escrita pelo daemon) -> daemon

   Nunca: League of Legends.exe, Riot Client, Vanguard.
```

Modos de UI no client (`[system].mode` no `config.toml`): `none` (padrao, so daemon), `pengu` (painel como plugin do Pengu Loader instalado pelo usuario) e `injector` (nosso boot/core). `pengu` e `injector` sao mutuamente exclusivos: ao ativar `injector`, o daemon remove a pasta `<plugins>\draftsage\`; com Debugger de terceiros (Pengu) no IFEO, `activate` recusa (codigo 20) e oferece o modo `pengu`.

---

## 2. Tabela de contratos (fonte unica)

Convencoes gerais:

- **C-00. Casing e encoding.** Todo JSON em disco e no fio (REST, WS, arquivos) usa `snake_case`. A API JS do host (`window.__draftsageHost`) usa `camelCase`, por ser objeto JS. Arquivos UTF-8 sem BOM. Arquivos JSON compartilhados tem campo `schema` inteiro.
- Escrita atomica de qualquer arquivo compartilhado: grava em temp na mesma pasta e troca com `os.replace`/`MoveFileEx`.

| ID | Contrato | Valor decidido | Produtor | Consumidores |
|---|---|---|---|---|
| C-01 | Executaveis | `{app}\daemon\draftsage.exe` (sem console; daemon, launcher, tray, atualizador) e `{app}\daemon\draftsage-cli.exe` (com console, mesma base, para dev e diagnostico). `{app}` = `C:\Program Files\draftsage` | 01 (build), 04 (empacota) | 04, usuario |
| C-02 | Layout de instalacao (admin) | `{app}\daemon\`, `{app}\versions\<x.y.z>\draftsage-core.dll`, `{app}\versions\<x.y.z>\panel\{index.js,manifest.json}`, `{app}\draftsage-boot.dll` (copia de reparo), `{app}\config.default.toml`, `{app}\licenses\`; boot ativo em `C:\ProgramData\draftsage\draftsage-boot.dll` (ACL herdada, Users so leitura e execucao) | 04 | 03, 01 |
| C-03 | Dados por usuario | Raiz `%LOCALAPPDATA%\draftsage\` (= `platformdirs.user_data_dir("draftsage", appauthor=False)`; subpastas fixadas por nos, sem usar `user_log_dir`): `config.toml`, `bridge.json`, `token`, `state.db`, `static\<patch>\`, `logs\daemon.log*`, `logs\boot.log`, `updates\`, `runtime\` (C-05), `plugins\`, `plugins.json`, `plugins-datastore.json`, `runtime\plugins-status.json` (C-31 a C-34) | 01, 03, 04 | todos |
| C-04 | IFEO | `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe`, vista 64 bits, valor `Debugger` REG_SZ = `rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000` (caminho expandido). Gravado por `activate` (reg.exe elevado) ou pela tarefa "Ativar o injetor" do setup (reg.exe). Remocao: so o valor, so se for nosso (comparacao do caminho completo), depois a chave se vazia. Debugger de terceiros: `activate` recusa e nunca sobrescreve; o setup so troca com aceite explicito e guarda o valor em `HKLM\SOFTWARE\draftsage\IfeoBackup`, que a desinstalacao restaura (spec 04 secao 12) | 04 grava, 03 define o ordinal | Windows, 03 |
| C-05 | Runtime do injetor | Pasta `%LOCALAPPDATA%\draftsage\runtime\`: `active` (uma linha, caminho absoluto do **diretorio** da versao, ex. `C:\Program Files\draftsage\versions\0.4.0`; o boot carrega `<dir>\draftsage-core.dll` e o core serve `<dir>\panel\`; ausente/vazio/relativo/fora de `{app}\versions\` = client limpo); `disabled` (existe = passthrough); `boot-state.json` (circuit breaker, schema na spec 03 4.3); `injector-status.json` (C-06). Recusas do boot em `logs\boot.log` (uma linha por recusa, contrato da spec 04 4.2) | 04 grava `active`/`disabled`; 03 grava `boot-state.json`, `injector-status.json`, `boot.log` | 03, 04, 01 |
| C-06 | `injector-status.json` | `{"schema":1,"core_version":"0.4.0","cef_version":"108.4.13+ga98cd4c+chromium-108.0.5359.125","cef_major":108,"cef_supported":true,"pid":12345,"hooks":{"iat_browser":true,"iat_renderer":true,"create_process":true,"scheme":true},"panel_loaded":true,"last_error":null,"ts":"2026-12-21T19:02:13Z"}`. Exposto pelo daemon em `GET /v1/system` (`activation.injector`) | 03 | 01, 04 |
| C-07 | Descoberta da ponte (`bridge.json`) | `%LOCALAPPDATA%\draftsage\bridge.json`, regravado a cada start do daemon, removido no shutdown limpo: `{"schema":1,"name":"draftsage","host":"127.0.0.1","port":48410,"token":"<token_urlsafe(32)>","pid":12345,"version":"0.1.0","api_version":"1.0.0","started_at":"2026-12-21T18:00:00Z"}`. Substitui o `runtime.json` e os `bootstrap.json` da spec 01. Consumidor valida com `GET /v1/health` (`name` e `pid`) antes de confiar | 01 | 03 (core), 04 |
| C-08 | Token | Gerado pelo daemon no primeiro start (`secrets.token_urlsafe(32)`), persistido em `%LOCALAPPDATA%\draftsage\token`, copiado para `bridge.json`; rotacao manual (`rotate-token` ou `POST /v1/token/rotate`) regrava os dois. Nunca em URL, log, DOM ou DataStore | 01 | 02, 03, 04 |
| C-09 | Entrega do token ao painel | Modo injetor: `context.draftsageHost.getBridgeConfig()` -> `Promise<{baseUrl, token}>`, capacidade entregue pelo preload no `init` do painel (fora do `window`, spec 06 D-11), que a obtem por `POST https://draftsage/_bridge/config` com o nonce de sessao no corpo `text/plain` (sem o nonce: 403 `nonce_required`; resposta `{"base_url":"http://127.0.0.1:48410","token":"..."}`, montada pelo core lendo C-07 sob demanda). Modo Pengu: o daemon grava copia de C-07 em `<plugins do Pengu>\draftsage\bridge.json` enquanto `mode == "pengu"`; o painel le com `fetch(new URL('./bridge.json?ts=' + Date.now(), import.meta.url), {cache:'no-store'})`. Fallback dos dois: varrer a faixa de portas com `GET /v1/health` (sem token, so para status "nao pareado"). Risco aceito no modo Pengu: outros plugins conseguem ler o token. No injetor, nonce + capacidade + painel antes dos plugins sao defesa em profundidade, nao isolamento (spec 06 secao 5; isolamento por iframe na v2) | 01, 03 | 02 |
| C-10 | Endereco da API | `http://127.0.0.1:<porta>`, prefixo `/v1`; WS `ws://127.0.0.1:<porta>/v1/events`. Porta preferida `48410`, fallback `48410-48419` (provisorio). Bind so em `127.0.0.1`. Painel nunca usa `localhost`. Se mixed content ou CSP bloquearem `http`/`ws` a partir da pagina `https` do client, plano B da spec 03 ADR-006 (tunel REST por `https://draftsage/api/`) ou TLS local no daemon; decisao depende da verificacao V-01 | 01 | 02, 03, 04 |
| C-11 | Versao do contrato da API | `api_version` semver string (`"1.0.0"`), em `/v1/health`, `bridge.json` e `welcome`. Compatibilidade por major: o painel aceita major 1. Mudanca incompativel = novo prefixo `/v2` e major 2 | 01 | 02, 04 |
| C-12 | Autenticacao e origem | REST: `Authorization: Bearer <token>` (exceto `GET /v1/health`). WS: token na primeira mensagem `hello`. `TrustedHost` `127.0.0.1`/`localhost`. CORS por regex `^https://127\.0\.0\.1:\d+$` (origem da **pagina** do client, nao do modulo; verificado em V-02). PNA nao foi pedido no CEF 108; responder `Access-Control-Allow-Private-Network: true` mesmo assim, por seguranca contra upgrade do CEF | 01 | 02 |
| C-13 | Erros REST | `{"error":{"code":"<codigo estavel>","message":"<pt-BR>","details":{}}}`. HTTP: 401 `unauthorized`, 403 `policy_blocked`, 404, 409 (`risk_ack_required`, `lcu_disconnected`, `client_open`, `not_my_turn`), 422 `validation_error`, 423 `feature_blocked`, 503 (`provider_unavailable`, `advisor_unavailable`). Lista completa de codigos na spec 01 4.5, mais `client_open` (etapa 4) | 01 | 02, 04 |
| C-14 | Rotas REST | Secao 3 deste documento | 01 implementa; 04 define payload de `/v1/system*` | 02, 04 |
| C-15 | WebSocket | Secao 4 deste documento | 01 | 02 |
| C-16 | Features e defaults | Secao 5 deste documento | 01 | 02, 04 |
| C-17 | Contrato de plugin e host | Painel = ES module unico com `init(context)` e `load()`, `context = {rcp, socket, meta}` (contrato do Pengu). No modo injetor o preload importa `https://draftsage/panel/index.js` antes de qualquer plugin, chama `init` com `context.draftsageHost` (C-09) e `load` no evento `load`; `rcp` e `socket` so existem quando ha plugin ligado (spec 06 D-08). O injetor expoe `window.__draftsageHost` (secao 6). Pengu detectado por `window.Pengu` | 02 dono, 03 implementa | 02, 03 |
| C-18 | Manifesto do painel | `panel\manifest.json`: `{"schema":1,"name":"draftsage-panel","version":"0.1.0","entry":"index.js","api_major":{"min":1,"max":1},"host_api":1,"sha256":"<hash do index.js>","built_at":"...","target":"chrome108"}`. Bundle = so `index.js` + `manifest.json`, sem `assets\` | 02 | 03, 04 |
| C-19 | Pasta do painel no Pengu | `<pasta de plugins do Pengu>\draftsage\` (sem namespace `@autor`, por causa do bug de `meta.name` no Pengu v1.1.6; spec 02 ADR-08). Contem `index.js`, `manifest.json` e `bridge.json` (C-09) | 04 copia, 01 grava `bridge.json` | Pengu, 02 |
| C-20 | `config.toml` | Um arquivo (`%LOCALAPPDATA%\draftsage\config.toml`), pydantic-settings, env `DRAFTSAGE_<SECAO>__<CHAVE>`, `schema_version`. Secao `[system]` e da etapa 4; todas as outras da etapa 1. O setup (Inno) nunca edita o TOML; so o processo do daemon escreve | 01, 04 | 01, 04, 02 via API |
| C-21 | Segredo da Anthropic | Credential Manager via keyring, servico `draftsage`, usuario `anthropic_api_key`; definido por `PUT /v1/secrets/anthropic`; nunca devolvido. O painel so ve `advisor.key` (`configured`/`missing`) | 01 | 02, 04 (limpeza) |
| C-22 | Instancia unica e parada | Mutex `Local\draftsage-daemon` (o setup usa o mesmo em `AppMutex`/`CheckForMutexes`); evento nomeado `Local\draftsage-shutdown`; parada por `POST /v1/shutdown` ou pelo evento, aguardando o `pid` do `bridge.json` por ate 10 s. Segunda instancia de `run` sinaliza a primeira (mostrar tray) e sai com 0 | 01, 04 | 04 |
| C-23 | CLI e codigos de saida | Secao 7 deste documento | 01, 04 | 04 (setup, tray) |
| C-24 | Descoberta do client | Um so componente: `lcu/discovery.py` da etapa 1 implementa a interface `ClientWatch`/`ClientInfo` da spec 04 4.3 (RiotClientInstalls.json + psutil + lockfile + fallback cmdline, polling 5 s ocioso e 1 s com Riot Client aberto). A etapa 4 consome para checar CEF (`libcef.dll`) e kill switch antes de cada sessao | 01 | 04 |
| C-25 | Manifesto de update | `latest-<canal>.json` + `.sig` Ed25519, schema na spec 04 4.5 | 04 | 04 |
| C-26 | Texto de risco das automacoes | Texto canonico na spec 02 secao 8.1, `ack_text_version = 1`. O painel envia `ack_text_version` junto de `ack_risk`; o daemon recusa versao diferente da atual com 409 `risk_ack_required` | 02 (texto), 01 (versao valida) | 01, 02 |
| C-27 | Fatia `matchup` do estado | Nova fatia em `GET /v1/state` e `state.patch`: `{status, champ_select_id, my_position, position_source, manual_ignored, my_champion_id, opponents:[{champion_id, state, p_lane}], p_unknown, primary_opponent:{champion_id, p_lane, pinned}, pin, scope, source, patch, tier, summary:{win_rate, games}, low_sample, runes_options:[{id, label, primary_style_id, sub_style_id, perk_ids, win_rate, games, basis, source, perks, low_sample}], arsenal:{source, start, boots, core_order, situational}, fetched_at, error}`; taxas em fracao 0..1; schema e regras na spec 05 4.2. Entrada nova em `champ_select`: `enemies:[{cell_id, champion_id, pick_intent_id, spell_ids}]` (spec 05 4.1) | 01 (05) | 02 |
| C-28 | Rotas de matchup | `GET /v1/matchup`, `POST /v1/matchup/pin`, `POST /v1/matchup/apply` (corpo e erros na spec 05 4.3; resposta de `apply` igual a `/v1/builds/apply`) | 01 (05) | 02 |
| C-29 | Fontes e cache de matchup | Cadeia Lolalytics a3 (`ep=build-full` + `vs`/`vslane`) -> OP.GG MCP `lol_get_lane_matchup_guide` -> Mobalytics (`vsChampionSlug`) -> build geral (`scope: "general"`); complemento de runas pela OP.GG. Tabelas `matchup_cache` e `lane_prior_cache` (migracao 002), secao `[matchup]` no `config.toml`, feature `matchup`. Breakers `lolalytics_matchup`, `opgg_matchup`, `mobalytics_matchup` em `health.providers` | 01 (05) | 02, 04 (diag) |
| C-30 | Escritas do matchup na LCU | Runas na pagina `[draftsage]` (kind `runes`); item set com uid `draftsage-<champion_id>-<position>-vs-<vs_champion_id>` e titulo `[draftsage] <Campeao> vs <Oponente>` (kind `item_sets`, mescla sem apagar sets do usuario). So por clique; sem import automatico | 01 (05) | LCU, 02 |
| C-31 | `plugins.json` | `%LOCALAPPDATA%\draftsage\plugins.json`: `{"schema":1,"source":"draftsage"\|"pengu","plugins_dir":"<absoluto>","enabled":["<entrada>"]}`. Entrada no formato do Pengu (`x.js`, `x/index.js`, `@autor/x/index.js`). Ausente = nenhum plugin. A pasta `draftsage` nunca e plugin. Vale no proximo carregamento da UX | 01 grava | 03 |
| C-32 | Rotas de plugins | `GET /v1/plugins`, `PUT /v1/plugins/{id}` `{enabled, ack_risk?}` (409 `risk_ack_required` para plugin que automatiza), `PATCH /v1/plugins` `{source}` (spec 06 6.1) | 01 | 02 |
| C-33 | Host `https://plugins/` | Pasta de C-31, so entradas ligadas, resolucao e shims do Pengu 1.1.6, guarda de traversal, ACAO so da origem da UX, `Range` (spec 06 3.3) | 03 | plugins |
| C-34 | Arquivos de plugins | `%LOCALAPPDATA%\draftsage\plugins-datastore.json` (DataStore dos plugins, gravado pelo core via `POST https://draftsage/_plugins/datastore`) e `runtime\plugins-status.json` (`{schema, ts, plugins, loaded, failed}`, via `POST https://draftsage/_plugins/status`, lido pelo daemon) | 03 | 01, 03 |

---

## 3. Rotas REST (`/v1`, Bearer em todas exceto health)

Detalhe de corpo e resposta na spec 01 4.5, exceto `/v1/system*` (spec 04 4.4). Nomes de campo em `snake_case`.

| Metodo e rota | Uso | Quem chama |
|---|---|---|
| `GET /v1/health` (sem auth) | `{name, version, api_version, pid, lcu, started_at}`; `lcu` em `waiting_client\|connecting\|connected` | 02, 03 (opcional), 04 |
| `GET /v1/state` | snapshot com `rev` (spec 01 4.4, mais `advisor.key` e `suggestions.action_type`, secao 4) | 02 |
| `GET/PATCH /v1/config` | config efetiva sem segredos; merge parcial (ex.: fontes de build em `builds.sources`) | 02, 04 |
| `GET /v1/features` | lista `{id, enabled, default_enabled, risk, requires, blocked_reason, ack}` | 02 |
| `PUT /v1/features/{id}` | `{enabled, ack_risk?, ack_text_version?}`; 409 sem ack, 423 KR | 02 |
| `GET /v1/builds` | build normalizada (`BuildModel`) | 02 |
| `POST /v1/builds/apply` | `{champion_id, position, parts:["runes","spells","items"], vs?}` (substitui `/actions/import-build` da spec 02) | 02 |
| `GET /v1/matchup` | dado do confronto `?champion_id&vs&position&tier` (C-28, spec 05 4.3) | 02 |
| `POST /v1/matchup/pin` | `{champion_id\|null, position?}` fixa o oponente e/ou a rota manual (vence `assignedPosition`; `position: null` volta para a da LCU) | 02 |
| `POST /v1/matchup/apply` | `{champion_id, vs, position, parts:["runes","items"], rune_option_id?}` | 02 |
| `POST /v1/actions/hover` | `{champion_id, action_id?, champ_select_id?}`; so hover, nunca `completed` | 02 |
| `POST /v1/suggestions/refresh` | recalcula sugestoes (substitui `GET /suggestions` da spec 02; sugestoes vem no estado) | 02 |
| `POST /v1/advisor/ask` | pergunta ao Claude com fallback | 02 |
| `PUT/DELETE /v1/secrets/anthropic` | grava/remove chave no keyring | 02 |
| `POST /v1/readonly` | kill switch de escritas na LCU | 02, 04 (tray) |
| `POST /v1/token/rotate` | rotaciona token (C-08) | 04 (tray), CLI |
| `GET /v1/diagnostics` | metricas e estado interno | 02 (debug), 04 |
| `POST /v1/shutdown` | parada graciosa | 04 |
| `GET /v1/plugins` | plugins da pasta com toggles, metadados, `automation`, `remote_code` e status da ultima sessao (C-32) | 02 |
| `PUT /v1/plugins/{id}` | `{enabled, ack_risk?}`; 409 sem aceite para plugin que automatiza | 02 |
| `PATCH /v1/plugins` | `{source: "draftsage"\|"pengu"}`; troca a pasta e desliga tudo | 02 |
| `GET /v1/system` | estado de sistema (payload na spec 04 4.4, com `activation.injector` = C-06) | 02, 04 (tray) |
| `POST /v1/system/activate`, `/v1/system/deactivate` | ativa/desativa injetor | 02, 04 |
| `POST /v1/system/update/check`, `/v1/system/update/apply` | atualizacao; `apply` com client aberto responde 409 `client_open` (ou agenda com `apply_on_client_exit`) | 02, 04 |

Removidos da spec 02 sem substituto na v1: `POST /actions/reconnect-lcu` (o daemon reconecta sozinho; a acao "Reconectar" da CommandBar reconecta so a ponte painel -> daemon).

---

## 4. WebSocket `/v1/events`

Protocolo da spec 01 4.7 (o painel adota este, e nao o `auth`/`auth.ok` da proposta original da spec 02):

```
cliente  -> {"type":"hello","token":"...","client":"panel","client_version":"0.1.0","api_version":"1.0.0"}
servidor -> {"type":"welcome","api_version":"1.0.0","rev":42,"seq":0,"state":{...GET /v1/state...}}
servidor -> {"v":1,"type":"<tipo>","seq":1,"rev":43,"ts":"2026-12-21T18:01:00.220Z","data":{...}}
servidor -> {"v":1,"type":"ping","seq":n,"rev":r,"ts":"..."}   (a cada 20 s)
cliente  -> {"type":"pong"}
```

- `hello` em ate 5 s, senao close 1008; token ou `Origin` invalidos: 1008; major de `api_version` diferente: close 4000; fila do cliente estourada: 1013.
- `seq` por conexao, sem buracos; `rev` global. Lacuna de `seq` ou `rev` menor que o local: o painel faz `GET /v1/state` (nao existe mensagem `resync`; WS e so push, spec 01 ADR-13).
- Heartbeat: o servidor manda `ping`; o painel responde `pong` e considera a conexao morta se nao receber nenhuma mensagem em 45 s (fecha e reconecta com backoff). O painel nao envia `ping` proprio.
- Tipos servidor -> cliente: `state.patch` (`data: {slice, value}`, fatias `connection`, `gameflow`, `champ_select`, `features`, `builds`, `suggestions`, `matchup` (C-27), `advisor`, `health`, `mode` e `arena` (AJ-25, secao 5.1)), `suggestion.updated`, `action.executed`, `action.rejected`, `advisor.result`, `config.changed` (`{keys}`), `toast` (`{level, message}`), `daemon.health`, `system.changed` (`data` = `GET /v1/system`), `system.activation` (`{code}` da tabela da secao 7), `ping`.
- Mapeamento da proposta da spec 02: `auth.ok`/`state.snapshot` -> `welcome`; `gameflow.phase`, `champselect.session`, `build.ready`, `feature.changed` -> `state.patch` da fatia correspondente; `suggestions.updated` -> `suggestion.updated`; `build.applied` -> `action.executed`; `log.notice` -> `toast`; `system.update` (spec 04) -> `system.changed`.

Ajustes no estado (spec 01 4.4) pedidos pelo painel:

- `advisor.key`: `"configured" | "missing"`.
- `suggestions`: `{for_action_id, action_type: "pick"|"ban", champ_select_id, items:[{champion_id, score, reason, source: "ranker"|"advisor"}]}`. Nome do campeao: o painel resolve localmente pela LCU (leitura via host), o daemon so manda ids.

---

## 5. Features, ids e defaults

Ids no fio (spec 01 secao 7); o painel mostra rotulos proprios.

| id | Padrao | risk | Observacao |
|---|---|---|---|
| `runes`, `spells`, `item_sets` | ligado | low | import |
| `auto_import` | ligado | low | aplica build ao travar o campeao |
| `pick_ban_suggest` | ligado | low | sugestoes |
| `hover_on_click` | ligado | low | clique na sugestao faz hover |
| `matchup` | ligado | low | card de matchup (spec 05); aplicar so por clique |
| `advisor` | desligado | low | exige chave (`blocked_reason: "no_api_key"`) |
| `auto_accept` | desligado | automation | ack (C-26); bloqueado em KR (`region_kr`); atraso sorteado entre `auto_accept_opts.min_delay_ms` e `max_delay_ms` (padrao 1,5 a 4,5 s), limitado pelo `timer` do ready-check menos `safety_margin_ms` (spec 01 RF-18, revisao 2026-12-22) |
| `auto_ban`, `auto_lock` | desligado | automation | ack; bloqueado em KR |

Fontes de build nao sao features: ficam em `[builds.sources]` (`opgg_mcp`, `lolalytics`, `mobalytics` ligados, `ugg` desligado e sem adaptador na v1) e mudam por `PATCH /v1/config`.

### 5.1 Modos de jogo (AJ-25)

O daemon detecta o modo pela sessao do gameflow (`gameData.queue.id`, `gameMode`, `mapId`) e pela fila da champ select (`queueId`), em `core/modes.py`. Valores conferidos nas gravacoes de 2026-12-22: Arena 1750 / `CHERRY` / mapa 30; ARAM: Desordem 2400 / `KIWI` / mapa 12; ARAM 450; Rift 400, 420, 430, 440, 490 / `CLASSIC` / mapa 11. `gameMode` de outro modo (URF etc.) vira `outro`; fila fora da tabela e sem `gameMode` (sala custom, Practice Tool) vale como Rift.

- Estado: fatia `mode` = `{mode: "rift"|"aram"|"arena"|"outro"|null, queue_id, game_mode, map_id}` (null no lobby); `champ_select.mode` e `champ_select.queue_id`; na Arena `champ_select.partners` = `[{cell_id, champion_id, pick_intent_id}]` (o trio sao as cells `VISIBLE` de `myTeam`; as 18 cells vem em `myTeam` e `theirTeam` vem vazio). Fatia `arena` (null fora da Arena): `{status: waiting|loading|ready|error, champ_select_id, my_champion_id, partners: [{cell_id, champion_id, state: picked|hover|none}], partner_champion_id, duos_for_me, duos_for_partner: [{champion_id, win_rate, games, pick_rate}], augments: [{augment_id, slot, win_rate, pick_rate, games}], items: {start, core, prismatic, situational} | null, source, patch, error}`.
- Ids de campeao <= 0 (o -3 da Arena) sao "sem campeao": a projecao publica 0 e nenhuma fonte e consultada.
- Matriz (funcao fora dela fica inativa no modo, qualquer que seja o toggle):

| Funcao | rift | aram (ARAM, Desordem) | arena | outro |
|---|---|---|---|---|
| `runes`, `spells` | sim | sim (build de ARAM; sem Teleporte 12 nem Golpear 11) | nao | nao |
| `item_sets` | mapa 11 | mapa 12 | mapa 30 (build da Arena, se a fonte tiver) | nao |
| `auto_import` | sim | sim | so item set | nao |
| `matchup` | 1x1 na rota | nao (`unsupported_queue`) | nao | nao |
| `pick_ban_suggest` | por rota | pela composicao e pool (sem rota) | ban pela maior taxa de top 3 da Arena (sem banidos, escolhidos e boas duplas do trio); pick pela dupla com o parceiro | nao |
| `advisor` | sim | sim (`mode` no contexto) | sim (`mode`, `partner_champion_ids`) | nao |
| `hover_on_click` | sim | sim | sim | nao |
| `auto_accept` | sim | sim | sim | sim |
| `auto_ban`, `auto_lock` | sim | nao | sim | nao |

- Toggles por modo: secao `[modes.<rift|aram|arena|outro>]` do config (mesmos ids de funcao, padrao `true`), mudados por `PATCH /v1/config` (`{"modes": {"aram": {"runes": false}}}`). A funcao vale num modo se estiver ligada em `[features]`, na matriz e em `[modes.<modo>]`. `GET /v1/features` traz `modes: {<modo>: {supported, enabled}}` por funcao.
- Fontes por modo (docs/pesquisa/fontes-por-modo.md): ARAM pela cadeia Lolalytics (`build-full`, `queue=aram`, `lane=all`) -> OP.GG MCP (`game_mode=aram`); Arena so Lolalytics (`arena-full` e tier list do HTML). Cache separado por modo (fonte `nome:aram` no cache de builds; a Arena tem cache proprio).

---

## 6. API de host do painel (`window.__draftsageHost`)

Dono: spec 02 (4.3). Implementado pelo preload do injetor (spec 03). Nao existe no modo Pengu (la o painel usa o adapter Pengu).

```ts
interface DraftsageHost {
  kind: "draftsage";
  version: string;            // semver do core/preload
  hostApi: 1;                 // versao deste contrato (inteiro)
  storage: { get(key: string): unknown; set(key: string, v: unknown): void; remove(key: string): void };
  toast?: { success(m: string): void; error(m: string): void };
}

// Contexto do init do painel no injetor (spec 06 D-11): unico caminho para o token.
interface PanelInitContext {
  rcp?: unknown;
  socket?: unknown;
  meta: { name: "draftsage"; version: string };
  draftsageHost: { getBridgeConfig(): Promise<{ baseUrl: string; token: string }> };
}
```

- `window.__draftsageHost` e congelado e nao gravavel, e nao tem `getBridgeConfig` desde a spec 06 (plugins da comunidade enxergam o `window`).
- O preload tambem fornece `window.DataStore` compativel com o Pengu, para os plugins, gravado em `plugins-datastore.json` (C-34) e separado do `storage` do painel.
- Sem plugin ligado, o injetor nao fornece `window.Pengu`, `CommandBar`, `Toast`, `Effect`, `rcp` nem `socket`. Com plugin ligado, a camada de compatibilidade da spec 06 fornece `window.Pengu` (versao `1.1.6`), `rcp`, `socket`, `Toast`, `CommandBar` e no-ops de `Effect`, `openDevTools` e `openPluginsFolder`. O painel continua detectando o host por `__draftsageHost` antes de `window.Pengu`. `Settings.register`, `PluginFS` e `window.__native` nao existem.

---

## 7. CLI e codigos de saida (unificados)

Subcomandos de `draftsage.exe`/`draftsage-cli.exe`:

- Etapa 1: `run [--idle] [--data-dir <p>] [--log-level <n>] [--port <n>]`, `record`, `print-token`, `rotate-token`, `config get|set`, `secrets clear`.
- Etapa 4: `run --first-run`, `run --post-update <ver>`, `activate`, `deactivate`, `remove-boot`, `repair`, `pengu-install`, `pengu-uninstall`, `uninstall-cleanup`, `update`, `diag [--out <zip>]` (padrao `%USERPROFILE%\Desktop\draftsage-diag-<data>.zip`; substitui o `diagnose --out` da spec 01; usa a redacao de `obs/redact.py`).

| Codigo | Significado | Origem |
|---|---|---|
| 0 | Sucesso, encerramento normal, ou outra instancia ja ativa (sinalizada) | 01, 04 |
| 1 | Erro inesperado | 01, 04 |
| 2 | Uso invalido da CLI | 04 |
| 3 | Config invalida | 01 (era 2) |
| 4 | Nenhuma porta livre na faixa | 01 |
| 5 | Migracao de config ou banco falhou | 01 |
| 10 | UAC negado ou cancelado | 04 |
| 11 | Comando elevado falhou | 04 |
| 12 | `draftsage-boot.dll` ausente em `{app}` | 04 |
| 13 | Falha ao gravar ou apagar o ponteiro | 04 |
| 20 | Debugger de terceiros no IFEO | 04 |
| 21 | CEF incompativel ou kill switch | 04 |
| 22 | Client aberto (operacao exige client fechado) | 04 |
| 30 | Update: manifesto ou assinatura invalidos | 04 |
| 31 | Update: download, sha256 ou Authenticode falharam | 04 |
| 40 | Pengu nao encontrado ou versao nao suportada | 04 |

---

## 8. Glossario

| Termo | Significado |
|---|---|
| LCU | League Client Update API: REST + WebSocket local do `LeagueClientUx.exe`, porta e senha no `lockfile` |
| LCUX | `LeagueClientUx.exe` (processo browser CEF) e `LeagueClientUxRender.exe` (renderers) |
| WAMP | Protocolo do WebSocket da LCU (opcodes 5 subscribe, 6 unsubscribe, 8 evento) |
| lockfile | `<pasta do LoL>\lockfile`, `name:pid:port:password:protocol` |
| riotgames.pem | Raiz TLS da LCU; unica CA aceita pelo daemon |
| CEF 108 | Chromium Embedded Framework do client (`108.4.13+ga98cd4c+chromium-108.0.5359.125`) |
| Daemon | Processo Python `draftsage.exe`; dono de toda a logica |
| Ponte / bridge | API local do daemon (`http://127.0.0.1:<porta>/v1`) |
| `bridge.json` | Arquivo de descoberta com porta e token (C-07) |
| Painel | Bundle `index.js` que roda dentro do client |
| Host | Quem carrega o painel: Pengu Loader ou nosso injetor |
| HostAdapter | Camada do painel que abstrai o host |
| Modo Pengu / modo injetor | `[system].mode` = `pengu` ou `injector` |
| IFEO | Image File Execution Options; valor `Debugger` faz o Windows lancar o boot no lugar do LCUX |
| Boot | `draftsage-boot.dll`, alvo do IFEO via rundll32, ordinal 6000 |
| Core | `draftsage-core.dll`, injetado no LCUX e nos renderers; hooks do CEF, scheme `https://draftsage/` |
| Preload | Script do core que roda no frame principal, expoe `__draftsageHost` e importa o painel |
| Ponteiro | `runtime\active`, diretorio da versao do core/painel em uso |
| Kill switch | Local: `runtime\disabled` (injetor) e `read_only` (escritas na LCU). Remoto: `injector_kill_switch` no manifesto de update |
| Circuit breaker | Do boot: `runtime\boot-state.json`. Dos providers: breaker por fonte no daemon |
| Proposal -> Validator -> Executor | Pipeline unico de escrita na LCU no daemon |
| PolicyGuard | Allowlist de escritas na LCU, em codigo |
| Ack de risco | Aceite explicito do texto de risco para ligar automacoes |
| `rev` / `seq` | Revisao global do estado / sequencia por conexao WS |
| OP.GG MCP | Servidor MCP oficial da OP.GG, fonte principal de builds |
| Advisor | Uso do Claude como conselheiro; regra local valida e executa |

---

## 9. Ordem de implementacao e marcos

Dependencias: o daemon funciona sozinho; o painel depende da API do daemon; o injetor depende do contrato do painel estabilizado no Pengu; a ativacao do instalador depende do injetor.

| Marco | Conteudo | Tarefas principais | Criterio de saida |
|---|---|---|---|
| M0. Verificacoes ao vivo | Lockfile, `riotgames.pem`, payloads e spike WAMP; `location.origin`, mixed content/CSP/PNA, `lol-uikit-*` em shadow root; Preact 11 no Chromium 108; spike PyInstaller (httpx2, anthropic, truststore) e tray | 01 T-01, T-05, T-06; 02 T-02, T-03, T-07; 04 T-02, T-03 | V-01 a V-06 fechadas ou com plano B escolhido |
| M1. Daemon headless | Conector LCU, estado, API `/v1` com `bridge.json`, imports (runas, feiticos, item sets), sugestoes deterministicas | 01 T-02 a T-19, T-22 | CA-01 a CA-13 da spec 01 |
| M2. Painel no Pengu | Painel como plugin do Pengu v1.1.6 falando com o daemon | 02 T-01 a T-14, T-20; 01 T-26 | CA-03, 07, 08, 11 da spec 02 |
| M3. Programa unico sem injetor | Setup Inno, launcher, tray, HKCU Run, modo Pengu, diag, uninstall | 04 T-01, T-04, T-07 a T-12, T-17, T-18 | CA-01 a 03, 09, 10, 13, 17, 20 da spec 04 |
| M4. Claude e automacoes opt-in | Advisor, teto de gasto, auto-accept/ban/lock com ack e bloqueio KR | 01 T-20, T-21, T-23; 02 T-12, T-15 | CA-04, 05, 14 a 16 da spec 01; CA-09 da spec 02 |
| M5. Injetor | Boot + core, hooks, scheme, preload, `__draftsageHost` | 03 T-01 a T-16; 02 T-21 | CA-01 a 12 da spec 03; CA-16 da spec 02 |
| M6. Ativacao e atualizacao | `activate`/`deactivate`/`remove-boot`/`repair`, CEF e kill switch, updater Ed25519, pastas versionadas | 04 T-05, T-06, T-13 a T-16 | CA-04 a 08, 11, 12, 14, 15 da spec 04 |
| M7. Release | CI de release, assinatura, VM limpa, AV | 01 T-28; 04 T-19, T-20 | CA-18, 19 da spec 04; CA-24 da spec 01 |

---

## 10. Conflitos encontrados e resolucao

| # | Conflito | Resolucao |
|---|---|---|
| 1 | Prefixo das rotas: `/v1/...` (01) x `/health`, `/state`, `/events` (02) x `/system` (04) | `/v1` em tudo (C-10, secao 3) |
| 2 | `/health`: `{name, api_version:"1.0.0"}` (01) x `{status:"ok", apiVersion:1}` (02); `api_version` int em 04 | Formato da 01; versao semver string, compatibilidade por major (C-11) |
| 3 | camelCase (02) x snake_case (01, 03, 04) | snake_case no fio e em disco; camelCase so na API JS do host (C-00) |
| 4 | Features: `PATCH /features` + `confirmRisk` + 400 `risk_not_confirmed` (02) x `PUT /v1/features/{id}` + `ack_risk` + 409 (01); ids diferentes | Modelo e ids da 01 (secao 5, C-26) |
| 5 | Import/hover: `POST /actions/import-build {buildId}` e hover com `sessionId` (02) x `POST /v1/builds/apply` e hover `{champion_id}` (01) | Rotas da 01; hover ganha `action_id?` e `champ_select_id?` opcionais |
| 6 | WS: `auth`/`auth.ok`, `payload`, ping do cliente, `resync` (02) x `hello`/`welcome`, `data`, ping do servidor, resync por GET (01); nomes de eventos diferentes; `system.update` (04) | Protocolo da 01 com mapeamento (secao 4) |
| 7 | Arquivo de descoberta: `runtime.json` + `token` + `bootstrap.json` em duas pastas (01) x `bridge.json` no plugin (02) x `bridge.json` em LOCALAPPDATA com campos diferentes (03, 04) | Um `bridge.json` (C-07) + copia no plugin do Pengu (C-09) |
| 8 | `getBridgeConfig()`: `{port, token}` (02) x `{baseUrl, token}` (03) | `{baseUrl, token}` (C-09) |
| 9 | Global do host: `window.__draftsageHost {kind:"draftsage", hostApi:1, storage}` (02) x `window.DraftsageHost {kind:"draftsage-injector"\|"pengu", apiVersion semver}` (03) | `window.__draftsageHost` da 02, so no injetor (secao 6) |
| 10 | URL do painel no injetor: `https://plugins/draftsage/index.js` (diagrama da 02) x `https://draftsage/panel/index.js` (03) | `https://draftsage/panel/` (C-17) |
| 11 | CORS: regex com `riot` e `https://plugins` (01) x so `127.0.0.1` (02) | Regex provisoria unica (C-12), a verificar em V-02 |
| 12 | Porta: 48410 (01) x exemplos 47615 (04) e 51234 (03) | 48410-48419 provisorio (C-10) |
| 13 | IFEO e boot: `%ProgramFiles%\draftsage\injector\draftsage-boot.dll` (03) x `C:\ProgramData\draftsage\boot.dll` (04) | ProgramData (motivo na spec 04 ADR-03) com o nome `draftsage-boot.dll` da 03 (nomes distintos dos `core.dll` do Pengu no diagnostico e na comparacao de caminho) (C-02, C-04) |
| 14 | Core em `%LOCALAPPDATA%\...\runtime\core-x\` (03, pasta gravavel pelo usuario, contradiz a propria secao 8.2) x `{app}\versions\x.y.z\` (04) | `{app}\versions\x.y.z\draftsage-core.dll` (C-02) |
| 15 | Ponteiro: `runtime\active` com caminho da DLL (03) x `active` na raiz com diretorio (04) | `runtime\active` com o diretorio (C-05) |
| 16 | Status do injetor: `runtime\injector-status.json` (03) x `state\injector.json` (04), schemas diferentes; 03 manda para `GET /state`, 04 para `GET /system` | `runtime\injector-status.json` com schema unido, exposto em `GET /v1/system` (C-06) |
| 17 | `boot.log`: `logs\boot.log` (03) x raiz (04) | `logs\boot.log` (C-05) |
| 18 | Pasta do plugin no Pengu: `@draftsage\draftsage\` (01) x `draftsage\` (02, 03) x `@draftsage\panel\` (04) | `draftsage\` sem namespace (C-19) |
| 19 | Manifesto do painel: `apiVersion{min,max}`, `hostApi`, `sha256` (02) x `api_version`, `entry`, `min_daemon` (04); 04 previa `assets\` | Formato unido em snake_case, sem assets (C-18) |
| 20 | Codigos de saida: 2 = config invalida, 3 = outra instancia (01) x 2 = uso invalido, segunda instancia sai 0 (04) | Tabela unificada (secao 7) |
| 21 | Executaveis e diagnostico: `draftsage.exe` + `draftsage-cli.exe` e `diagnose` (01) x um exe e `diag` (04) | Dois exes da mesma base e um comando `diag` (C-01, secao 7) |
| 22 | Descoberta do client duplicada: `lcu/discovery.py` (01, polling 2-5 s) x `client_watch/` (04, 5 s/1 s) | Um componente na etapa 1 com a interface da 04 (C-24) |
| 23 | Threads: daemon RNF-01 "sem threads proprias" x tray em thread propria (04) | Excecao para a thread da tray (spec 01 RNF-01 ajustada) |
| 24 | Erro `409 {"error":"client_open"}` (04) fora do formato padrao; HTTP 400 x 422 para validacao | Formato C-13 e 422 |
| 25 | Pengu e injetor ativos juntos (02 Q-09, 03 OQ-08) | Modos exclusivos; `activate` recusa Debugger de terceiros (secao 1) |
| 26 | `npm` (02) x `pnpm install --frozen-lockfile` (04 RNF-09) | `npm ci` com `package-lock.json` |
| 27 | Estado sem status da chave Claude e sugestoes sem `kind`/nome (02) | `advisor.key` e `suggestions.action_type`; nome resolvido no painel (secao 4) |
| 28 | Integridade do core: Authenticode (v1) e ECDSA so na v2 (03) x ECDSA + Authenticode (04) | Ver V-10: sem certificado comercial, exigir Authenticode bloqueia toda injecao; a decidir junto com Q-01 da spec 04 |
| 29 | Plugins de terceiros fora de escopo do injetor (03 secao 1.3) x compatibilidade com plugins do Pengu (pesquisa `plugins-pengu-compat.md`) | Spec 06: plugins da comunidade suportados, todos desligados por padrao, com nonce e entrega do token por capacidade (C-09, C-31 a C-34) |
| 30 | Auto-accept ao vivo (2026-12-22): ready-check real nao aceito; `delay_ms` fixo (01) x pedido de atraso humano variavel | Conector rele ready-check/champ select por GET ao entrar na fase; `lcu.event` sem coalescencia; atraso sorteado `min_delay_ms`..`max_delay_ms` limitado pelo `timer` (01 RF-18); `delay_ms` migra sozinho; painel com min/max em segundos |

---

## 11. Pendencias "a verificar" (consolidadas)

Verificacoes que bloqueiam contratos:

- V-01. FECHADA em 2026-12-22 (spike `spikes/pengu-plugin`, Pengu 1.1.6, client 16.24.848.5056, CEF 108): a pagina `https` consegue `fetch` GET e POST com `Authorization` (com preflight OPTIONS) em `http://127.0.0.1:48410` e abrir `ws://127.0.0.1:48411`, sem flags e sem CSP em meta. Plano B (tunel/TLS local) descartado para a v1.
- V-02. FECHADA em 2026-12-22: `location.origin` = `https://127.0.0.1:<porta do lockfile>` (porta muda a cada sessao); `import.meta.url` do plugin = `https://plugins/<pasta>/index.js`; o `Origin` enviado e o da pagina. O Chromium nao enviou `Access-Control-Request-Private-Network`. Regex de CORS final: `^https://127\.0\.0\.1:\d+$` (o ramo `riot` sai). `fetch` relativo (`/lol-...`) chega na LCU sem auth.
- V-03. PARCIAL em 2026-12-22 (fase Integracao): com `system.mode = "pengu"` o daemon gravou a copia do `bridge.json` em `%LOCALAPPDATA%\PenguLoader\plugins\draftsage\` (pasta padrao, sem config), o painel no Pengu 1.1.6 leu o arquivo por `https://plugins/` com `?ts=` e abriu o WS com o token (log `ws.welcome`, `Origin` `https://127.0.0.1:<porta da LCU>`); o shutdown limpo removeu as duas copias. Falta: descoberta da pasta quando o Pengu nao esta no caminho padrao e no Pengu v1.2 (01 Q-02, 02 Q-13, 04 Q-08).
- V-04. Porta 48410-48419 sem colisao conhecida (01 Q-03). Em 2026-12-22 a 48410 estava livre nesta maquina com o client aberto; nao vale como prova geral.
- V-05. PARCIAL em 2026-12-22 (`spikes/lcu_read.py`, so GET): respondem `current-summoner`, `gameflow-phase`, `lol-perks/v1/pages` e `currentpage`, `lol-item-sets/v1/item-sets/{summonerId}/sets`, `riotclient/region-locale` (usar este para regiao/KR; `lol-platform-config/.../LoginDataPacket/platformId` da 404). `POST /riotclient/kill-and-restart-ux` recarrega a UI (util para dev). Escritas verificadas em 2026-12-22 (`spikes/lcu_write.py`, sala custom Practice Tool, sem lock):
  - `POST /lol-lobby/v2/lobby` custom exige `queueId` no topo do payload (3140 Practice Tool, 3100 blind, 3110 draft); sem ele: 500 `INVALID_LOBBY` ("queue id -1 NOT enabled"). `POST /lol-lobby/v1/lobby/custom/start-champ-select` 200; `POST /lol-lobby/v1/lobby/custom/cancel-champ-select` 204 desfaz a sala inteira.
  - `PATCH /lol-champ-select/v1/session/actions/{id}` `{championId}` 204 = hover (readback `completed:false`). `PATCH /lol-champ-select/v1/session/my-selection` `{spell1Id, spell2Id}` 204. `GET .../pickable-champion-ids`, `.../session/timer` 200.
  - `POST /lol-perks/v1/pages` falha com 400 "Max pages reached" quando `ownedPageCount` esta cheio (conta de teste: 10/10). Estrategia do daemon: reaproveitar uma pagina dedicada via `PUT /lol-perks/v1/pages/{id}` (201, verificado) ou a pagina atual; nunca apagar pagina do usuario sem toggle explicito.
  - `PUT /lol-item-sets/v1/item-sets/{summonerId}/sets` 201 com o documento inteiro (sobrescreve tudo: sempre ler, mesclar e gravar).
  - Lock (`completed:true` / `.../actions/{id}/complete`) nao testado de proposito (abriria o jogo); a verificar.
  - Atualizacao 2026-12-22 (fase Nucleo, `daemon/tests/live/test_live_writes.py`): as mesmas escritas feitas pelo daemon (API -> pipeline -> PolicyGuard) numa sala Practice Tool: hover (readback `completed:false`; o `id` da action no Practice Tool e 0), `my-selection`, `PUT` de item sets mesclado, `PUT /lol-perks/v1/pages/{id}` em pagina `[draftsage]` + `PUT /lol-perks/v1/currentpage` (201, corpo = id da pagina); conta 10/10 sem pagina propria recusa com `no_rune_page_slot` sem apagar nada (`GET /lol-perks/v1/inventory` traz `canAddCustomPage`). Tudo restaurado e fase `None` no fim.
  - Atualizacao 2026-12-22 (fase Integracao, daemon real + painel no Pengu): `POST /v1/actions/hover` mandou `PATCH .../actions/0` `{championId}` 204, readback `completed:false`, e o painel mostrou as sugestoes e a build do campeao em hover. `GET /lol-champion-mastery/v1/local-player/champion-mastery` 200 (lista com `championId` e `championPoints`), usada para o pool do ranqueador. Observado: depois de `cancel-champ-select` a fase volta a `None`, mas apos `POST /riotclient/kill-and-restart-ux` o client mostrou `Reconnect` com um `gameId` de Practice Tool (`queueId` 3140, `gameClient.running=false`), sem processo do jogo; o estado tambem apareceu no inicio da sessao (de rodadas anteriores) e sumiu sozinho em alguns minutos. Nao foi feito reconnect nem quit. Hipotese a verificar: no Practice Tool o servidor cria a partida mesmo com o champ select cancelado pelo client; nos testes ao vivo, evitar reiniciar a UI depois de cancelar a sala.
  Endpoints de escrita da LCU no patch atual (actions `completed`, `my-selection`, perks, item sets) e rotas de dodge/quit para a lista negra; endpoint de regiao (KR) e de fila (`queueId` 420) (01 Q-12, Q-13).
- V-06. PARCIAL em 2026-12-22: `websockets` 17.1 com subprotocolo `wamp`, Basic auth no header e `[5,"OnJsonApiEvent"]` recebe todos os eventos `[8, topic, {uri, eventType, data}]`; maior evento visto 143 KB (`/lol-champ-select/v1/all-grid-champions`), entao `max_size=None` ou >= 1 MB. Atualizacao 2026-12-22 (fase LCU do daemon): websockets 17.4 virou o cliente WAMP primario (spec 01 ADR-04 revisada; httpx2[ws] nao sera usado); keepalive verificado (LCU responde ping a cada 2 s por 20 s); maior evento confirmado em 143.506 bytes, `max_size` fica em 8 MiB. API: uvicorn 0.58.0 com `ws="websockets-sansio"` (valores aceitos: `auto`, `none`, `websockets`, `websockets-sansio`, `wsproto`), coberto por teste (01 ADR-12 fechada).
- V-07. IAT do LCUX resolvida no momento da injecao e sem `GetProcAddress` nos 4 exports; sandbox do Chromium desligado no client (03 OQ-04, OQ-13).
- V-08. PARCIAL em 2026-12-22: Preact 11.3.0 + signals rodam no Chromium 108 do client (painel flutuante em shadow root renderiza estado, sugestoes, build e toggles vindos do daemon real); o client troca o no do painel por um clone sem shadow root logo apos montar (corrigido no `ui/mount.ts`). Falta: `lol-uikit-*` dentro de shadow root e seletores atuais do champ select e de Settings (02 Q-04 a Q-07).
- V-09. PyInstaller com httpx2/anthropic/truststore; truststore nao pode afetar o contexto TLS da LCU; Python 3.13 com wheels Windows (01 Q-06, 04 T-02).
- V-10. Politica de integridade do core sem certificado comercial: Authenticode, assinatura ECDSA propria ja na v1 ou checagem de caminho `{app}\versions\` (03 RF-05, 04 Q-01).

Demais pendencias (nao bloqueiam contratos):

- SDK: API exata do `mcp` 2.4.0 e nomes das tools da OP.GG; `models.retrieve` no `anthropic` 2.24.0; `fallbacks` com `messages.parse`; modelo padrao `claude-opus-5-5` x `claude-opus-5-6` (01 Q-08 a Q-10).
- Ferramentas: gerador Pydantic do swagger do hasagi-types (01 Q-07); `json-schema-to-typescript` 16.0.0 e `openapi-typescript` 7.13.0 no npm; versao do msw 3.0.13 e suporte a WS (02 Q-15); typescript 5.x exato para o script do OpenAPI.
- Licenca do `cef-headers` (03 OQ-12). (`riotgames.pem` fechado em 2026-12-22: MIT, de `Leastrio/Shaco`, valida a LCU; spec 01 ADR-05.)
- Termos de Lolalytics, Mobalytics, OP.GG MCP; pagina atual da politica LCU da Riot (01 Q-16).
- Teto de gasto e retencao do SQLite (01 Q-11, Q-14).
- Injetor: politica para CEF 108.x desconhecido, reparent seguro, smoke automatizado, toolset MSVC/CMake (03 OQ-05, OQ-06, OQ-09 a OQ-11).
- Instalador: certificado para pessoa fisica no Brasil, open source ou uso pessoal, tray pystray x Win32, PyInstaller x Nuitka, uninstall multiusuario, `ExecAsOriginalUser` no uninstaller, chave Ed25519, URL do canal beta, conta sem admin, `BrazilianPortuguese.isl`, `WinVerifyTrust` via pywin32 ou ctypes (04 Q-01 a Q-04, Q-06, Q-07, Q-09, Q-11 a Q-14).
- Caminho exato de `platformdirs.user_data_dir` no Windows (01 T-01).
