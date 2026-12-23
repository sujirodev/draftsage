# Spec 02: Painel (UI JS/TS dentro do client)

Versao da spec: 0.1 (2026-12-21). Etapa 2 de 4 do draftsage.

Insumos: `docs/decisao-de-stack.md`, `docs/pesquisa/boas-praticas.md`, `docs/pesquisa/injetor.md`, `docs/pesquisa/riscos-e-politicas.md`, `docs/pesquisa/projetos-existentes.md`, mais os relatorios de arquitetura e de boas praticas desta etapa (versoes de npm conferidas em 2026-12-21). O que nao foi verificado esta marcado como **a verificar**.

Contratos entre etapas: `docs/specs/00-visao-geral.md` e a fonte unica da verdade. Ele substitui a proposta de contrato painel <-> daemon da secao 4.1 (rotas com prefixo `/v1`, `snake_case`, WS `hello`/`welcome`, ids de features da spec 01) e fixa a URL do painel no injetor e o formato do manifesto. Onde esta spec divergir dele, vale o 00.

Convencoes: RF = requisito funcional, RNF = requisito nao funcional, ADR = registro de decisao, CA = criterio de aceite. "Host" e quem carrega o painel dentro do client: o Pengu Loader (fase 1) ou o nosso injetor (etapa 03).

---

## 1. Objetivo e escopo

### Objetivo

Entregar a interface do draftsage dentro do League Client (LeagueClientUx, CEF 108), como um unico ES module `index.js` que:

- mostra o estado do daemon (etapa 01), a fase do gameflow e as sugestoes de pick/ban e build no champ select;
- permite ligar e desligar cada funcao do daemon, com aviso de risco nas automacoes;
- envia ao daemon comandos explicitos do usuario (importar build, fazer hover num campeao sugerido);
- roda sem rebuild em dois hosts: Pengu Loader v1.1.6 (primeiro) e o nosso injetor (depois), pela mesma API.

### Escopo

- Plugin ES module com `init(context)` e `load()` no contrato do Pengu.
- Camada `HostAdapter` com duas implementacoes (Pengu e draftsage).
- Cliente da ponte com o daemon (REST + WebSocket), com descoberta de porta, token, reconexao e validacao de mensagens.
- Store reativo unico (signals) e roteamento de telas guiado pela fase do gameflow.
- Pontos de montagem: champ select (sugestoes, build, banner de risco), secao propria em Settings, indicador de status, acoes na CommandBar, Toasts.
- Build (Vite 8, lib mode, target chrome108), testes, fixtures de DOM e de eventos, smoke em Chromium 108.
- Artefatos para o instalador: `dist/index.js` + `dist/manifest.json`.

### Fora de escopo

- Qualquer logica de automacao ou decisao (fica no daemon). O painel nao chama Claude, nao busca builds em sites e nao decide pick/ban.
- Qualquer coisa durante a partida (fase `InProgress`): nenhuma view, nenhum overlay, nada no processo do jogo.
- Lobby reveal, desanonimizacao de jogadores, dodge ou auto-dodge.
- Execucao de codigo ou CSS recebido pela rede (o padrao `injectedPlugins` do league-client-mcp nao e copiado).
- Hooks diretos em componentes Ember (estilo pengu-upl, AGPL) no MVP.
- Temas, efeitos de janela (`Effect`), skins, alteracoes visuais fora dos nossos paineis.
- macOS.
- Busca de dados do u.gg pelo Chromium do client (fonte desligada; ver riscos-e-politicas.md).

---

## 2. Requisitos

### Funcionais

| ID | Requisito |
|---|---|
| RF-01 | O modulo exporta `init(context)` e `load()`. `init` so captura o host e registra `rcp.preInit/postInit`; nao faz rede nem DOM e retorna em menos de 50 ms. |
| RF-02 | O painel detecta o host em runtime (Pengu v1.1.x, Pengu v1.2, draftsage) e usa somente a interface `HostAdapter`. |
| RF-03 | O painel carrega no maximo uma vez por renderer. Se `window.__draftsagePanelLoaded` ja existir, a segunda carga sai sem efeitos e loga o motivo. |
| RF-04 | O painel descobre porta e token do daemon via `HostAdapter.getBridgeConfig()` e, como fallback, por varredura da faixa de portas com `GET /v1/health` (00-visao-geral C-09). |
| RF-05 | O painel autentica no REST com `Authorization: Bearer <token>` e no WS com a primeira mensagem `{type:"hello", token, client, client_version, api_version}`; nao envia nenhuma outra mensagem antes de `welcome` (00-visao-geral secao 4). |
| RF-06 | Ao conectar, o painel le `GET /v1/health` e recusa daemon com `name` diferente de `draftsage` ou major de `api_version` fora da faixa suportada, exibindo aviso "versao incompativel". |
| RF-07 | Ao conectar ou reconectar, o painel usa o `state` do `welcome` (ou `GET /v1/state`) e depois aplica eventos do WS `/v1/events` em ordem de `seq`; se detectar lacuna de `seq` ou `rev` menor, refaz `GET /v1/state`. |
| RF-08 | O WS reconecta com backoff exponencial com jitter (base 1 s, teto 30 s), zerado no `open`; responde `pong` ao `ping` do daemon (20 s) e, sem nenhuma mensagem em 45 s, fecha e reconecta (00-visao-geral secao 4). |
| RF-09 | O status do daemon (`connecting`, `online`, `offline`, `unauthorized`, `incompatible`) fica sempre visivel num indicador discreto fora da partida. |
| RF-10 | O roteamento de telas usa `gameflowPhase` (Lobby, Matchmaking, ReadyCheck, ChampSelect, InProgress, EndOfGame etc.); em `InProgress` todas as views do painel sao desmontadas. |
| RF-11 | No champ select, o painel mostra a lista de sugestoes de pick e de ban vindas do daemon, com campeao, motivo e origem (`ia` ou `regra`). |
| RF-12 | Clicar numa sugestao envia `POST /v1/actions/hover {champion_id, action_id, champ_select_id}` ao daemon. O painel nunca envia lock nem `completed:true`. |
| RF-13 | No champ select, o painel mostra a build pronta (runas, feiticos, item set, fonte, patch, amostra) e o botao "Importar", que envia `POST /v1/builds/apply`. |
| RF-14 | Quando o toggle de import automatico estiver ligado, o painel so exibe o resultado (`action.executed`) e permite desfazer se o daemon expuser essa acao (a verificar com etapa 01). |
| RF-15 | A tela de Settings do client ganha uma secao "draftsage" com: toggles por funcao, selecao de fontes de build, status do daemon, status da chave Claude (`configurada`/`ausente`, nunca o valor) e versao. |
| RF-16 | Ligar `auto_accept`, `auto_ban` ou `auto_lock` exige confirmacao explicita num dialogo com o texto de risco (secao 8). Cancelar mantem desligado. |
| RF-17 | Mudar um toggle faz atualizacao otimista e `PUT /v1/features/{id}` (com `ack_risk` e `ack_text_version` nas automacoes); se o daemon recusar ou nao responder em 5 s, reverte e mostra Toast de erro. |
| RF-18 | Com `CommandBar` disponivel, o painel registra acoes "draftsage: Ativar/Desativar <funcao>" e "draftsage: Reconectar ao daemon". |
| RF-19 | Preferencias de UI (painel recolhido, aba ativa, posicao) ficam no storage do host com prefixo `draftsage/`. Nada em `localStorage` ou IndexedDB. |
| RF-20 | O painel le fase e sessao do champ select via `host.observeLcu` para reatividade imediata da UI, mas qualquer escrita no LCU passa pelo daemon (ADR-07). |
| RF-21 | O painel reinjeta suas views quando o client recria o DOM (MutationObserver unico com throttle por rAF), de forma idempotente. |
| RF-22 | Se uma ancora de DOM nao for encontrada em 10 s apos a fase correspondente, o painel usa o modo de fallback (painel flutuante proprio) e loga `anchor.missing` com o id do slot. |
| RF-23 | Daemon offline: o painel mostra o estado offline, desabilita acoes que dependem dele e continua tentando reconectar; nada quebra no client. |
| RF-24 | Mensagens do daemon fora do schema sao descartadas com log (sem token) e contadas num contador visivel em modo debug. |
| RF-25 | Em contas da regiao KR, as automacoes aparecem bloqueadas no painel conforme flag enviada pelo daemon (`blocked_reason` em `GET /v1/features`). |

### Nao funcionais

| ID | Requisito |
|---|---|
| RNF-01 | Compatibilidade: roda no Chromium 108.0.5359.125 (libcef 108.4.13). Build com `target` e `cssTarget` `chrome108`; nenhuma API acima do 108 sem guarda (lista em 5.3). |
| RNF-02 | Artefato unico: um `index.js` ESM, sem chunks, sem `.css` separado, sem assets por URL. |
| RNF-03 | Tamanho: `index.js` minificado ate 80 KB (gzip ate 30 KB). Meta, nao medida; revisar apos a tarefa T-07. |
| RNF-04 | Custo no client: `init` < 50 ms; `load` ate a primeira pintura do indicador < 300 ms apos o evento `load` (com daemon online); MutationObserver com no maximo 1 varredura por frame. |
| RNF-05 | Isolamento: todo CSS do painel vive dentro de shadow roots proprios; ids e classes globais com prefixo `draftsage-`; nenhum estilo global alterado. |
| RNF-06 | Resiliencia: excecoes em qualquer slot ou hook sao capturadas e logadas; a falha de um slot nao derruba os outros nem o client. |
| RNF-07 | Seguranca: o token nunca aparece em log, `console`, DOM, URL ou DataStore; o painel nunca faz `eval`, `new Function`, `innerHTML` com dado remoto ou `import()` de URL recebida. |
| RNF-08 | Independencia de host: o mesmo `index.js` (mesmo hash) roda no Pengu e no nosso injetor. |
| RNF-09 | Manutencao de patch: todos os seletores de DOM do client num unico arquivo (`dom/selectors.ts`), com fixtures HTML por patch. |
| RNF-10 | Acessibilidade minima: elementos interativos focaveis por teclado, `aria-label` nos botoes de icone, contraste do texto proprio >= 4.5:1. |
| RNF-11 | i18n: textos em pt-BR por padrao, com tabela de strings em `i18n/` para permitir en-US depois. |
| RNF-12 | Licencas: so codigo MIT/Apache copiado, com atribuicao em `THIRD_PARTY_NOTICES.md`; nenhum asset da Riot embutido no bundle. |

---

## 3. Arquitetura

### 3.1 Diagrama

```
 LeagueClientUxRender.exe (Chromium 108, pagina https://127.0.0.1:<porta>/index.html)
 +--------------------------------------------------------------------------------+
 |  Host: Pengu preload v1.1.x/v1.2   OU   preload do injetor draftsage (etapa 03) |
 |    import('https://plugins/draftsage/index.js' ou 'https://draftsage/panel/index.js')
 |                                                                                |
 |  +------------------------------ painel (index.js) -------------------------+  |
 |  |                                                                          |  |
 |  |  host/adapter.ts  <--- detecta Pengu | draftsage                          |  |
 |  |     | observeLcu / lcuFetch / storage / commandBar / toast /            |  |
 |  |     | getBridgeConfig                                                    |  |
 |  |     v                                                                    |  |
 |  |  state/store.ts (signals) <---------- bridge/client.ts (REST + WS) ------+--+---> daemon (etapa 01)
 |  |     |   daemonStatus, phase,              |  valida com bridge/schema.ts |  |    http/ws 127.0.0.1:<porta>
 |  |     |   champSelect, suggestions,         |  backoff, heartbeat, acks    |  |
 |  |     |   build, features, uiPrefs          |                              |  |
 |  |     v                                                                    |  |
 |  |  router/screens.ts (tela ativa = f(phase))                               |  |
 |  |     v                                                                    |  |
 |  |  dom/injector.ts (1 MutationObserver + rAF, slots idempotentes)          |  |
 |  |     | dom/selectors.ts (ancoras por patch)                               |  |
 |  |     v                                                                    |  |
 |  |  ui/mount.ts -> shadowRoot + adoptedStyleSheets -> Preact                |  |
 |  |     ui/champ-select/*  ui/settings/*  ui/status/*  ui/commandbar.ts      |  |
 |  +--------------------------------------------------------------------------+  |
 |        ^ leitura (socket.observe WAMP do client, fetch relativo)                |
 |        | LCU (somente leitura a partir do painel)                               |
 +--------------------------------------------------------------------------------+
```

### 3.2 Componentes e responsabilidades

| Modulo | Responsabilidade |
|---|---|
| `src/index.ts` | Entrypoint. `init(ctx)`: guarda de carga dupla, cria o `HostAdapter`, registra `rcp.postInit('rcp-fe-lol-settings')` se for usar o fallback estilo Relay (fase 2). `load()`: inicia store, bridge, router e injector. |
| `src/host/adapter.ts` | Interface `HostAdapter` e `detectHost()`. |
| `src/host/pengu.ts` | Implementacao para Pengu: `context.socket`, `context.rcp`, `window.DataStore`, `window.CommandBar`, `window.Toast`, `window.Settings` (v1.2, opcional), `bridge.json` via `import.meta.url`. |
| `src/host/draftsage.ts` | Implementacao para o nosso injetor: mapeia `window.__draftsageHost` (contrato da secao 4.3). |
| `src/bridge/discovery.ts` | Obtem `{baseUrl, token}` do host; fallback por faixa de portas com `GET /v1/health`. |
| `src/bridge/client.ts` | REST (fetch, Bearer, timeout por AbortController, retry so em GET) e WS (`/v1/events`, `hello` na 1a mensagem, backoff com jitter, ping/pong, correlacao por `id`, controle de `seq`). Estados expostos como signal. Inspirado em rumi-chan/league-client-mcp (MIT), sem o eval remoto. |
| `src/bridge/schema.ts` | Schemas valibot das mensagens WS e respostas REST; tipos gerados do OpenAPI em `src/bridge/openapi.d.ts`. |
| `src/state/store.ts` | Signals globais e funcoes de atualizacao (aplicar snapshot, aplicar evento, toggle otimista com rollback). |
| `src/router/screens.ts` | Deriva a tela ativa de `phase` e liga/desliga slots no injector. |
| `src/dom/injector.ts` | Registro de slots `{id, screen, findAnchor(), mount(root), unmount()}`; um MutationObserver em `#lol-uikit-layer-manager-wrapper` (fallback `body`) com throttle por `requestAnimationFrame`. |
| `src/dom/selectors.ts` | Todos os seletores do client, com o patch em que foram capturados. |
| `src/ui/mount.ts` | Cria elemento host `<div id="draftsage-<slot>">`, `attachShadow({mode:'open'})`, aplica CSS via `adoptedStyleSheets`, renderiza Preact. |
| `src/ui/uikit.tsx` | Wrappers tipados para `lol-uikit-*` (propriedades vs atributos, eventos), com fallback CSS se o elemento nao estiver registrado. |
| `src/ui/champ-select/` | `SuggestionsPanel`, `BuildPanel`, `RiskBanner`. |
| `src/ui/settings/` | `SettingsSection` (toggles, fontes, status), `RiskDialog`. |
| `src/ui/status/` | `StatusPill` (indicador online/offline) e painel flutuante de fallback. |
| `src/ui/commandbar.ts` | Acoes de CommandBar. |
| `src/i18n/` | Tabela de strings pt-BR. |
| `src/log.ts` | Logger com prefixo `[draftsage]`, niveis, redacao de token. |

### 3.3 Fluxo de dados

1. Host importa `index.js` e chama `init(ctx)`. O painel marca `window.__draftsagePanelLoaded = {version, host}` e cria o adapter.
2. Evento `load` do window chama `load()`. O store comeca com `daemonStatus = connecting`.
3. `host.observeLcu('/lol-gameflow/v1/gameflow-phase')` e `host.observeLcu('/lol-champ-select/v1/session')` alimentam `phase` e `champSelect` (leitura). Uma leitura inicial com `host.lcuFetch('/lol-gameflow/v1/gameflow-phase')` cobre eventos anteriores ao `observe`.
4. `discovery` obtem `{baseUrl, token}`; `client` faz `GET /v1/health`, checa o major de `api_version`, abre o WS, envia `hello`, recebe `welcome` com o snapshot.
5. Eventos do WS (`state.patch`, `suggestion.updated`, `action.executed` etc., lista em 00-visao-geral secao 4) atualizam o store.
6. `router` reage a `phase` e ativa slots; `injector` acha ancoras e monta as views; as views leem signals.
7. Acao do usuario (clique em sugestao, Importar, toggle) vira chamada REST ao daemon; o resultado volta como resposta e como evento WS.
8. `phase = InProgress`: router desmonta tudo; bridge continua conectada (so recebe estado).

### 3.4 ADRs

**ADR-01: Preact 11 + @preact/signals, com nucleo TS sem framework**
- Decisao: UI em Preact 11.3.0 + @preact/signals 2.12.0; bridge, store, host e injector sem dependencia de framework (o store usa `@preact/signals-core` via `@preact/signals`).
- Motivo: poucos KB, JSX tipado para telas com estado, um store para varios pontos de montagem, stack de teste madura (@testing-library/preact 3.2.6, peer preact >=10).
- Rejeitadas: SolidJS (latest 2.0.6, mas vite-plugin-solid 2.11.17 so declara peer `solid-js ^1.7.2`; suporte a 2.x so em 3.0.0-next; migracao garantida); Lit 3.3.3 (estado compartilhado exigiria `@lit-labs/signals` 0.3.0, labs; risco de `customElements.define` duplicado com carga dupla); vanilla (custo alto para telas com estado).
- Consequencia: Preact 11 e major recente; compatibilidade com Chromium 108 **a verificar** no smoke da T-07. Plano B sem mudar o nucleo: Preact 10.x (versao exata a verificar no npm).

**ADR-02: Contrato de host = contrato de plugin do Pengu, atras de `HostAdapter`**
- Decisao: o painel e um plugin Pengu normal; o nosso injetor reproduz o mesmo contrato (`import()`, `init({rcp, socket, meta})`, `load`). O painel so fala com `HostAdapter`.
- Motivo: o loader do Pengu (rel116 e feat/app-hub `loader.ts`) faz exatamente isso; o mesmo arquivo roda nos dois hosts (RNF-08).
- Rejeitadas: build separado por host (dois artefatos, dois testes); API propria sem compatibilidade Pengu (impede a fase 1).

**ADR-03: Vite 8 em lib mode, target chrome108, CSS inline**
- Decisao: vite 8.4.5, `build.lib` com `formats:['es']`, `fileName:'index'`, um chunk, `build.target:'chrome108'`, `build.cssTarget:'chrome108'`, `modulePreload:false`, `publicDir:false`, opcoes de bundler em `build.rolldownOptions`, CSS importado com `?inline` e aplicado com `adoptedStyleSheets`.
- Motivo: o default do Vite 8 e chrome111 (`ESBUILD_BASELINE_WIDELY_AVAILABLE_TARGET`), acima do client; lib mode emite `.css` separado que dependeria do shim do Pengu, ausente no nosso injetor.
- Conflito com `decisao-de-stack.md` (que cita vite 6 e o template `advanced-ts-vite` com vite ^4): prevalece Vite 8, porque e o atual e o template esta parado desde 2024-05. Do template aproveitamos so a ideia do dev loop HTTPS/HMR e o `config.penguPath`. Nao usar `vite-plugin-css-injected-by-js` (dependencia a mais; `?inline` resolve).
- Rejeitadas: manter Vite 6 (versao velha sem motivo); esbuild extra para minificar (nao vem mais com o Vite 8).

**ADR-04: Shadow DOM por ponto de montagem + reutilizar `lol-uikit-*`**
- Decisao: cada slot tem seu shadow root; usamos `lol-uikit-flat-button`, `lol-uikit-flat-checkbox`, `lol-uikit-flat-input`, `lol-uikit-scrollable` e as variaveis de fonte do client (`--font-display`, `--font-body`), via wrappers com fallback CSS.
- Motivo: isolamento de CSS nos dois sentidos e visual nativo sem redistribuir assets.
- Risco: os uikit podem depender de CSS global e renderizar errado dentro do nosso shadow (**a verificar** na T-09). Se falhar, o wrapper usa o nosso CSS proprio, sem uikit.

**ADR-05: Roteamento guiado por estado, DOM so para ancoragem**
- Decisao: a tela ativa vem de `gameflowPhase`; o DOM serve so para achar o ponto de montagem, com um MutationObserver unico e rAF.
- Motivo: a fase e estavel entre patches; seletores nao (padrao do balance-buff-viewer, MIT, do mantenedor do Pengu).
- Rejeitadas: hooks em componentes Ember (API privada, quebra por patch; pengu-upl e AGPL); polling de DOM por intervalo.

**ADR-06: Settings em camadas**
- Decisao: MVP injeta uma secao propria por DOM na tela de Settings (slot `settings-section`), sem hooks privados. Fase 2: se `window.Settings` existir (Pengu v1.2), usar `Settings.register`. O fallback estilo Relay (`rcp.postInit('rcp-fe-lol-settings')` + `rcp-fe-ember-libs`, campos privados como `_modalManager._registeredCategoryGroups`) fica atras de flag desligada e try/catch.
- Motivo: degradacao silenciosa; o caminho Relay usa campos privados.
- Fallback final: CommandBar + painel flutuante.

**ADR-07: Daemon e a fonte da verdade; LCU so leitura no painel**
- Decisao: config, toggles, sugestoes e builds vem do daemon. O painel le `phase` e `session` direto do LCU via host para a UI reagir no mesmo frame, mas toda escrita no LCU (hover, runas, feiticos, item set) passa pelo daemon, que aplica as regras de validacao.
- Motivo: uma regra unica de validacao, auditavel; o daemon funciona sem o painel (principio 1 da decisao de stack).
- Conflito: estado divergente entre LCU e daemon. Resolucao: o painel usa o LCU so para decidir qual tela mostrar e para destacar a acao em progresso; sugestoes exibidas sempre carregam `sessionId`/`actionId` do daemon e sao escondidas se nao baterem com a sessao lida do LCU.
- Rejeitada: painel so com WS do daemon (atraso extra e um ponto de falha a mais para trocar de tela).

**ADR-08: Pasta do plugin sem namespace**
- Decisao: `plugins/draftsage/index.js`, nao `plugins/@<autor>/draftsage/index.js`. Arquivos proprios resolvidos com `import.meta.url`, nunca com `meta.name`.
- Motivo: no v1.1.6 `meta.name` vem de `entry.substring(0, entry.indexOf('/'))`, entao `@autor/draftsage/index.js` vira `@autor`.
- Conflito com `boas-praticas.md` secao 1 (recomendava namespace): prevalece esta decisao enquanto o alvo for v1.1.6. Plugin de arquivo unico (`plugins/draftsage.js`) nao e usado porque nao recebe `meta`.

**ADR-09: Token e porta via `HostAdapter.getBridgeConfig()`**
- Decisao proposta (depende da etapa 01 e 03):
  - Modo Pengu: o daemon grava `bridge.json` (copia do C-07 do 00-visao-geral) na pasta do plugin; o painel le com `fetch(new URL('./bridge.json?ts=' + Date.now(), import.meta.url), {cache:'no-store'})`. Risco aceito e documentado: qualquer outro plugin do Pengu ou script na pagina do client consegue ler esse arquivo.
  - Modo injetor: o preload entrega `{baseUrl, token}` (lido pelo core de `https://draftsage/_bridge/config`) (`window.__draftsageHost.getBridgeConfig()`), sem arquivo acessivel por URL.
- Motivo: `https://plugins/` serve arquivos nao-JS com `Cache-Control: max-age=31536000, immutable` (rel116 `assets.cc`), entao sem cache-busting o token rotacionado fica velho.
- Rejeitadas: token por query no WS (vaza em logs); `context.fs` (so v1.2 pre-release); endpoint de pareamento sem confirmacao (qualquer pagina obteria o token). Pareamento com confirmacao do usuario fica como opcao em aberto (Q-01).

**ADR-10: TypeScript 7 so para typecheck, Biome para lint**
- Decisao: typescript 7.1.2 com `tsc --noEmit`; Biome 2.6.11 para lint/format; transpilacao fica no Vite.
- Conflito: openapi-typescript 7.13.0 pede typescript ^5.x e typescript-eslint 8.77.0 pede <6.1.0. Resolucao: geracao de tipos do OpenAPI roda como script isolado (`npx -p typescript@5 -p openapi-typescript@7.13.0 ...`, versao 5.x exata **a verificar**) e o resultado (`openapi.d.ts`) e versionado; nao usamos typescript-eslint. Se o tsc 7 falhar com os tipos do Preact ou do Pengu, fixar typescript 6.0.3.

**ADR-11: Validacao de mensagens com valibot**
- Decisao: valibot 1.6.0 (menor que zod) para validar tudo que vem do daemon.
- Rejeitada: zod 4.6.7 (maior, sem ganho aqui); sem validacao (daemon e painel evoluem em ritmos diferentes).

---

## 4. Contratos com as outras etapas

### 4.1 Painel <-> daemon (etapa 01)

**Substituida por 00-visao-geral secoes 2 a 5.** O texto abaixo e a proposta original desta etapa, mantida so como historico; o mapeamento de cada rota e evento para o contrato final esta no 00 (secoes 3 e 4). Nao implementar a partir dela.

Versao do contrato: `apiVersion = 1`. O painel aceita `1 <= apiVersion < 2`. Mudanca incompativel incrementa `apiVersion`.

**Base**: `http://127.0.0.1:<porta>` e `ws://127.0.0.1:<porta>/events`. Porta: definida pela etapa 01 (proposta: porta fixa com faixa de 10 portas de fallback; valores **a definir** na spec 01). O painel nunca usa `localhost` nem outro host.

**CORS e Origin** (exigencia ao daemon): aceitar `Origin` que case com `^https://127\.0\.0\.1:\d+$` (origem da pagina do LCUX segundo o `design.md` do Pengu; **a verificar** com `location.origin` no client aberto). `TrustedHost` com `127.0.0.1` e `localhost`. O painel nao depende de `--disable-web-security`. Mixed content (`http`/`ws` a partir de pagina `https`) funcionar no CEF 108 sem flags e relatado por Rose e league-client-mcp, mas **a verificar** aqui (T-03); se falhar, o daemon precisa de TLS local e o contrato muda para `https`/`wss`.

**Erros REST**: JSON `{ "error": { "code": "string", "message": "string" } }`, com HTTP 400 (validacao), 401 (token), 409 (conflito de estado, ex.: acao fora de hora), 423 (funcao bloqueada, ex.: KR), 503 (LCU indisponivel).

#### REST

| Metodo e path | Auth | Request | Response 200 |
|---|---|---|---|
| `GET /health` | nao | - | `{"status":"ok","version":"0.1.0","apiVersion":1,"lcu":"connected"\|"disconnected"}` |
| `GET /state` | sim | - | `StateSnapshot` (abaixo) |
| `GET /features` | sim | - | `Features` |
| `PATCH /features` | sim | `{"autoAccept":true}` (parcial; inclui `"confirmRisk":true` ao ligar automacao) | `Features` atualizado |
| `GET /suggestions?phase=ChampSelect` | sim | - | `Suggestions` |
| `POST /actions/hover` | sim | `{"championId":266,"actionId":3,"sessionId":"..."}` | `{"ok":true}` |
| `POST /actions/import-build` | sim | `{"buildId":"...","parts":["runes","spells","itemSet"]}` | `{"ok":true,"applied":["runes","spells","itemSet"]}` |
| `POST /actions/reconnect-lcu` | sim | - | `{"ok":true}` |

`PATCH /features` ligando `autoAccept` ou `autoPickBan.*` sem `confirmRisk:true` deve responder 400 `risk_not_confirmed`. Isso garante que o aviso foi mostrado (RF-16).

#### Schemas (TypeScript, fonte: OpenAPI do daemon; aqui como referencia)

```ts
type FeatureFlag = { enabled: boolean; blockedReason?: "region_kr" | "no_api_key" | string };

type Features = {
  autoAccept: FeatureFlag;                       // default false
  autoPickBan: { ban: FeatureFlag; lock: FeatureFlag };  // default false
  importRunes: FeatureFlag;                      // default true
  importSpells: FeatureFlag;                     // default true
  importItemSets: FeatureFlag;                   // default true
  autoImportOnLock: FeatureFlag;                 // default: definido na spec 01
  suggestions: FeatureFlag;                      // default true
  claudeAdvisor: FeatureFlag;                    // default: definido na spec 01
  sources: { opggMcp: boolean; lolalytics: boolean; mobalytics: boolean; ugg: boolean }; // ugg false
};

type StateSnapshot = {
  seq: number;
  daemon: { version: string; apiVersion: number; claudeKey: "configured" | "missing" };
  lcu: { status: "connected" | "disconnected"; region?: string; patch?: string };
  gameflowPhase: string;
  champSelect: ChampSelectSummary | null;
  features: Features;
  suggestions: Suggestions | null;
  build: Build | null;
};

type ChampSelectSummary = {
  sessionId: string; localCellId: number; myChampionId: number; assignedPosition: string;
  inProgressAction: { id: number; type: "pick" | "ban"; isMine: boolean } | null;
  timerMsLeft: number;
};

type Suggestion = {
  championId: number; championName: string; kind: "pick" | "ban";
  reason: string; origin: "ia" | "regra"; score?: number;
};
type Suggestions = { sessionId: string; actionId: number | null; items: Suggestion[]; generatedAt: string };

type Build = {
  buildId: string; championId: number; position: string; vsChampionId?: number;
  source: "opggMcp" | "lolalytics" | "mobalytics" | "ugg"; patch: string; sampleSize?: number;
  runes: { primaryStyleId: number; subStyleId: number; perkIds: number[] };  // 9 ids
  spells: [number, number];
  itemSet: { title: string; blocks: { type: string; items: number[] }[] };
};
```

Os nomes de campos sao a proposta desta etapa; a spec 01 e a dona do OpenAPI e pode ajusta-los. O painel gera `openapi.d.ts` a partir de `GET /openapi.json` do daemon (so em dev).

#### WebSocket `/events`

Envelope (daemon -> painel): `{"type":"string","seq":12,"ts":"2026-12-21T18:00:00Z","id":"opcional","payload":{}}`.

Handshake:

```
painel -> {"type":"auth","token":"<token>"}
daemon -> {"type":"auth.ok","seq":0,"ts":"...","payload":{"apiVersion":1}}
falha  -> close 1008 (policy violation)
```

Tipos daemon -> painel:

| type | payload |
|---|---|
| `auth.ok` | `{apiVersion}` |
| `state.snapshot` | `StateSnapshot` (enviado apos auth) |
| `gameflow.phase` | `{phase}` |
| `champselect.session` | `ChampSelectSummary \| null` |
| `suggestions.updated` | `Suggestions` |
| `build.ready` | `Build` |
| `build.applied` | `{buildId, applied: string[]}` |
| `feature.changed` | `Features` |
| `config.changed` | `{keys: string[]}` |
| `log.notice` | `{level:"info"\|"warn"\|"error", code, message}` (vira Toast) |
| `pong` | `{}` |
| `ack` / `error` | `{id}` / `{id, code, message}` |

Tipos painel -> daemon: `auth`, `ping` (`{"type":"ping","id":"p-17"}`), `resync` (pede `state.snapshot`). Comandos de acao vao por REST, nao pelo WS.

Regras: `seq` cresce por conexao; lacuna -> `resync`. Mensagem invalida -> descartada (RF-24). O painel nunca executa conteudo recebido.

### 4.2 Painel <-> LCU (somente leitura)

| Uso | Via |
|---|---|
| Fase | `host.observeLcu('/lol-gameflow/v1/gameflow-phase')` + `host.lcuFetch` inicial |
| Sessao do champ select | `host.observeLcu('/lol-champ-select/v1/session')` |

Evento do host: `{data, uri, eventType}` (mesma forma no v1.1.6 e no app-hub; timing difere). Escritas no LCU: proibidas no painel (ADR-07).

Modo replay (AJ-05, spec 01 4.11): com a fatia `replay` presente no estado do daemon, a fase vem so do daemon (a fase da LCU real e ignorada), o painel fica visivel em qualquer fase e mostra o selo "REPLAY <cenario> t=mm:ss" com Pausar/Continuar e Reiniciar (`POST /v1/dev/replay/*`).

### 4.3 Painel <-> injetor (etapa 03)

O preload do injetor deve:

1. Servir `index.js` como ES module em `https://draftsage/panel/index.js` (spec 03 ADR-005 e 00-visao-geral C-17), com `Content-Type: text/javascript` e `Cache-Control: no-store`.
2. Fazer `const m = await import(url)`, depois `await m.init?.(ctx)` antes de liberar `rcp-fe-common-libs` (teto de tempo como o Pengu, 15 s), e registrar `m.load ?? m.default` no evento `load` do window (com polyfill se `load` ja ocorreu).
3. Fornecer `ctx`:

```ts
type PluginInitContext = {
  rcp: { preInit(name: string, cb: (p: any) => any): void; postInit(name: string, cb: (p: any) => any): void;
         whenReady(name: string): Promise<any>; get(name: string): any };
  socket: { observe(api: string, cb: (e: { data: any; uri: string; eventType: string }) => void): { disconnect(): void } };
  meta: { name: string; version?: string };
};
```

4. Expor `window.__draftsageHost`:

```ts
interface DraftsageHost {
  kind: "draftsage";
  version: string;                                  // semver do injetor
  hostApi: 1;                                       // versao deste contrato
  getBridgeConfig(): Promise<{ baseUrl: string; token: string }>;   // 00-visao-geral C-09
  storage: { get(key: string): unknown; set(key: string, v: unknown): void; remove(key: string): void }; // persistente
  toast?: { success(m: string): void; error(m: string): void };
}
```

5. Nao expor `window.Pengu` (evita que o painel ou outros plugins confundam os hosts). Se o Pengu e o injetor estiverem ativos juntos, vale a guarda `window.__draftsagePanelLoaded` (RF-03); prioridade de host decidida em 00-visao-geral secao 1: modos `pengu` e `injector` sao exclusivos e o daemon remove a pasta do plugin ao ativar o injetor.

Deteccao no painel, em ordem: `window.__draftsageHost?.kind === 'draftsage'` -> draftsage; `typeof window.Pengu === 'object'` -> pengu (`window.Settings` presente -> recursos v1.2); senao, erro logado e saida.

### 4.4 Painel <-> instalador (etapa 04)

Artefatos em `painel/dist/`:

```
dist/index.js
dist/manifest.json
```

```json
{
  "name": "draftsage-panel",
  "version": "0.1.0",
  "schema": 1,
  "entry": "index.js",
  "api_major": { "min": 1, "max": 1 },
  "host_api": 1,
  "sha256": "<hash do index.js>",
  "built_at": "2026-12-21T00:00:00Z",
  "target": "chrome108"
}
```

Destinos:

- Modo Pengu: `<pasta de plugins do Pengu>\draftsage\index.js` (+ `manifest.json`; `bridge.json` escrito pelo daemon). Pasta de plugins do Pengu: **a verificar** pela etapa 04 (depende da instalacao do Pengu).
- Modo injetor: `C:\Program Files\draftsage\versions\<x.y.z>\panel\` (00-visao-geral C-02 e C-18, formato do manifesto unificado com a spec 04), servida em `https://draftsage/panel/`.
- Desinstalacao: remover a pasta `draftsage`; chaves `draftsage/*` do DataStore so podem ser removidas com o client aberto (`DataStore.remove`); o painel expoe a acao "Limpar preferencias" para isso (o instalador avisa).

---

## 5. Stack e dependencias

### 5.1 Runtime (vai no bundle)

| Pacote | Versao | Uso | Fonte |
|---|---|---|---|
| preact | 11.3.0 | UI | https://www.npmjs.com/package/preact/v/11.3.0 |
| @preact/signals | 2.12.0 | Estado reativo (>= 2.11.4 exigido pelo Preact 11.1+) | https://www.npmjs.com/package/@preact/signals/v/2.12.0 |
| valibot | 1.6.0 | Validacao de mensagens | https://www.npmjs.com/package/valibot/v/1.6.0 |

### 5.2 Desenvolvimento

| Pacote | Versao | Uso | Fonte |
|---|---|---|---|
| Node.js | 26.15.1 LTS (local 26.13.0) | Toolchain | https://nodejs.org/dist/index.json |
| vite | 8.4.5 | Bundler lib mode | https://www.npmjs.com/package/vite/v/8.4.5 |
| @preact/preset-vite | 2.10.6 | JSX/Preact no Vite (peer vite 8.x) | https://www.npmjs.com/package/@preact/preset-vite |
| typescript | 7.1.2 (fallback 6.0.3) | `tsc --noEmit` | https://www.npmjs.com/package/typescript/v/7.1.2 |
| @biomejs/biome | 2.6.11 | Lint e format | https://www.npmjs.com/package/@biomejs/biome/v/2.6.11 |
| vite-plugin-mkcert | 2.1.0 | HTTPS do dev server | https://www.npmjs.com/package/vite-plugin-mkcert/v/2.1.0 |
| vitest | 5.1.2 | Testes | https://www.npmjs.com/package/vitest/v/5.1.2 |
| happy-dom | 21.0.4 | DOM de teste (jsdom 31.3.0 alternativa) | https://www.npmjs.com/package/happy-dom/v/21.0.4 |
| @testing-library/preact | 3.2.6 | Testes de componente | https://www.npmjs.com/package/@testing-library/preact/v/3.2.6 |
| msw | 3.0.13 | Fake REST/WS do daemon (alternativa: servidor `ws` local) | npm, conferido pelo relatorio de arquitetura; link exato **a verificar** |
| playwright-core | 1.28.1 | Smoke no Chromium 108.0.5359.29 | https://www.npmjs.com/package/playwright-core/v/1.28.1 |
| @playwright/test | 1.66.1 | E2E opcional via CDP no client real | https://www.npmjs.com/package/@playwright/test/v/1.66.1 |
| openapi-typescript | 7.13.0 | Gerar tipos do OpenAPI (script isolado, typescript ^5) | https://www.npmjs.com/package/openapi-typescript/v/7.13.0 |

Gerenciador de pacotes: npm com `package-lock.json` versionado (pnpm e usado pelo Pengu, mas nao ha motivo para dois gerenciadores no projeto; trocar e barato).

Tipos do host: copiar `packages/types/index.d.ts` do branch `feat/app-hub` do PenguLoader (`@pengujs/types` 0.1.0, commit 960219f, MIT) para `painel/types/pengu.d.ts`, com cabecalho de atribuicao. O pacote da 404 no npm.

Host fase 1: Pengu Loader v1.1.6 (estavel, 2024-12-02). v1.2.0-dev.328.1 e pre-release: recursos detectados em runtime.

### 5.3 Restricoes do Chromium 108

Sem polyfill no build (Vite/Oxc so reduz sintaxe). Proibido usar sem guarda (fonte: MDN BCD 8.1.14):

- JS: `Array.prototype.toSorted/toReversed/toSpliced/with` (110), `Object.groupBy` (117), `Promise.withResolvers` (119), `Array.fromAsync` (121), metodos de `Set` e Iterator helpers (122), `AbortSignal.any` (116), `using` (134). `AbortSignal.timeout` existe (103), mas aborta com `AbortError`, nao `TimeoutError`: tratar os dois.
- CSS: nesting (112/120), `color-mix` (111), `@scope` (118), `text-wrap: balance` (114), `popover` (114), anchor positioning (125), `:state()` (125), View Transitions (111). Permitidos: `:has`, container queries, `@layer`, `adoptedStyleSheets` (73).
- `tsconfig`: `lib: ["ES2022","DOM","DOM.Iterable"]`, `target: "ES2022"`, `isolatedModules`, `verbatimModuleSyntax`, `jsx: "react-jsx"`, `jsxImportSource: "preact"`, `strict`.
- Biome: regra custom ou grep no CI (`scripts/check-forbidden-apis.mjs`) para os nomes acima.

---

## 6. Estrutura de pastas

```
draftsage/
  painel/
    package.json
    package-lock.json
    tsconfig.json
    biome.json
    vite.config.ts            # lib ESM, chrome108, saida em dist/ e opcional em PENGU_PLUGINS_DIR
    vite.dev.config.ts        # dev server https + HMR
    THIRD_PARTY_NOTICES.md
    types/
      pengu.d.ts              # copiado do PenguLoader packages/types (MIT)
      draftsage-host.d.ts      # contrato 4.3
    dev/
      index.dev.js            # loader de dev: importa https://localhost:<porta>/src/index.ts
    scripts/
      gen-openapi.mjs         # gera src/bridge/openapi.d.ts do daemon
      write-manifest.mjs      # dist/manifest.json com sha256
      check-forbidden-apis.mjs
      install-dev.mjs         # copia dist para a pasta de plugins do Pengu
    src/
      index.ts
      log.ts
      host/
        adapter.ts
        pengu.ts
        draftsage.ts
      bridge/
        discovery.ts
        client.ts
        schema.ts
        openapi.d.ts          # gerado, versionado
      state/
        store.ts
      router/
        screens.ts
      dom/
        injector.ts
        selectors.ts
      ui/
        mount.ts
        uikit.tsx
        theme.css
        status/StatusPill.tsx
        status/FloatingPanel.tsx
        champ-select/SuggestionsPanel.tsx
        champ-select/BuildPanel.tsx
        champ-select/RiskBanner.tsx
        settings/SettingsSection.tsx
        settings/RiskDialog.tsx
        commandbar.ts
      i18n/
        pt-BR.ts
    tests/
      unit/                   # store, router, client (fake WS), discovery, schema
      components/             # Preact + happy-dom
      dom-fixtures/
        <patch>/champ-select.html
        <patch>/settings.html
      contract/               # fixtures JSON compartilhadas com daemon/tests/fixtures
      smoke-chromium108/      # pagina falsa com window.Pengu fake + bundle final
      e2e-cdp/                # opcional, so dev
    dist/                     # gerado: index.js, manifest.json
```

Nota: `decisao-de-stack.md` usa `plugin/`; esta spec renomeia para `painel/` para casar com o nome da etapa. Ajustar a decisao de stack ao criar a pasta.

---

## 7. Configuracao, toggles e defaults

### 7.1 Toggles (donos: daemon; o painel so exibe e envia)

As chaves abaixo sao rotulos desta proposta; os ids reais no fio sao os da spec 01 (`auto_accept`, `auto_ban`, `auto_lock`, `runes`, `spells`, `item_sets`, `auto_import`, `pick_ban_suggest`, `hover_on_click`, `advisor`) e as fontes ficam em `builds.sources` via `PATCH /v1/config` (00-visao-geral secao 5). Defaults: `auto_import` ligado, `advisor` desligado.

| Funcao | Chave | Default | UI |
|---|---|---|---|
| Auto-accept | `autoAccept` | desligado | toggle + RiskDialog obrigatorio ao ligar |
| Auto-ban | `autoPickBan.ban` | desligado | toggle + RiskDialog |
| Auto-lock | `autoPickBan.lock` | desligado | toggle + RiskDialog |
| Import de runas | `importRunes` | ligado | toggle |
| Import de feiticos | `importSpells` | ligado | toggle |
| Import de item sets | `importItemSets` | ligado | toggle |
| Sugestoes de pick/ban | `suggestions` | ligado | toggle |
| Advisor Claude | `claudeAdvisor` | definido na spec 01 | toggle; mostra "chave ausente" se `claudeKey=missing` |
| Fonte OP.GG MCP | `sources.opggMcp` | ligado | checkbox |
| Fonte Lolalytics | `sources.lolalytics` | ligado | checkbox |
| Fonte Mobalytics | `sources.mobalytics` | ligado | checkbox |
| Fonte u.gg | `sources.ugg` | desligado | checkbox com nota de risco de ToS |

Por modo de jogo (AJ-25, 00-visao-geral secao 5.1): a aba Funcoes tem a tabela "Por modo" (linhas = funcoes, colunas Rift, ARAM, Arena e Outro). Cada caixa grava `PATCH /v1/config` com `{"modes": {"<modo>": {"<funcao>": bool}}}`; a caixa vem desabilitada quando a funcao nao se aplica ao modo (`features[].modes[<modo>].supported`). Na champ select o painel mostra o modo (fatia `champ_select.mode`, sem ela `mode.mode`) e so os cards do modo:

- Rift: sugestoes, matchup e build (como antes).
- ARAM: sugestoes e build de ARAM (titulo "Build de ARAM", sem rota); sem card de matchup.
- Arena: sugestoes (bans pela taxa de top 3, picks pela dupla), card "Arena" (fatia `arena`: parceiros do trio com lock ou hover, duplas para voce, duplas para o seu duo, augments e itens; "sem dados" quando a fonte falha); sem matchup e sem card de build.
- Outro: so as sugestoes (vazias) e o aviso de modo sem funcoes alem do aceite.

### 7.2 Preferencias de UI (dono: painel, storage do host)

| Chave | Default |
|---|---|
| `draftsage/ui.champSelect.collapsed` | `false` |
| `draftsage/ui.champSelect.tab` | `"suggestions"` |
| `draftsage/ui.floating.position` | `{"x":24,"y":96}` |
| `draftsage/ui.debug` | `false` |
| `draftsage/ui.lang` | `"pt-BR"` |

### 7.3 Build e dev

| Variavel | Uso |
|---|---|
| `PENGU_PLUGINS_DIR` | se definida, `npm run build` tambem copia para `<dir>/draftsage/` |
| `DRAFTSAGE_DEV_PORT` | porta do dev server https (default 5173) |
| `DRAFTSAGE_DAEMON_URL` | so em testes/dev, sobrescreve a descoberta |

Constantes no codigo: backoff base 1 s, teto 30 s, jitter 0 a 30%; sem ping proprio (responde ao `ping` do daemon), timeout de silencio 45 s; timeout REST 5 s (GET com 2 retries), ancora timeout 10 s.

---

## 8. Seguranca, riscos e politicas

### 8.1 Politicas aplicadas no painel

- Nenhuma view, overlay ou chamada de acao em `InProgress`; o painel nao toca no processo do jogo.
- Nada de lobby reveal: o painel nao exibe nomes de jogadores do champ select (o `ChampSelectSummary` nem traz nomes); nada de dodge.
- Clique em sugestao so faz hover (via daemon). Lock automatico so se o usuario ligar `autoPickBan.lock` no daemon.
- Automacoes desligadas por padrao; ligar exige RiskDialog com o texto:

> "Esta funcao age na sua conta sem voce clicar. A politica do Pengu Loader e os termos da Riot citam automacao (auto-accept, auto-ban, auto-pick) como motivo de banimento, qualquer que seja a ferramenta. Use por sua conta e risco. Voce pode desligar a qualquer momento."

  com botoes "Cancelar" (foco padrao) e "Entendo o risco, ligar".
- Contas KR: automacoes exibidas como bloqueadas (`blockedReason`).
- O uso de qualquer mod de UI no client viola a letra dos ToS da Riot (secao 7.1 item 11, "unauthorized third party programs, including mods"); a secao "Sobre" do painel diz isso de forma clara.

### 8.2 Seguranca tecnica

| Ameaca | Mitigacao |
|---|---|
| Outra pagina/site acionando o daemon | Token Bearer, CORS restrito a `https://127.0.0.1:<porta>`, TrustedHost no daemon |
| Vazamento do token | Nunca em log, DOM, URL, DataStore; logger com redacao; `bridge.json` com cache-busting |
| `bridge.json` legivel por outros plugins do Pengu | Risco aceito no modo Pengu (ADR-09); no modo injetor o token vem por nativo |
| Codigo remoto | Sem `eval`, `new Function`, `import()` dinamico de URL externa, `innerHTML` com dado remoto; Preact escapa texto por padrao; checagem no CI |
| Mensagem maliciosa/malformada do daemon ou de processo que ocupe a porta | Validacao valibot; `GET /v1/health` precisa responder `name:"draftsage"` e `api_version` com major valido; auth obrigatorio |
| Porta de debug aberta | E2E via CDP so em build de dev; o painel nao abre nem exige `debug_port` |
| Carga dupla | Guarda `window.__draftsagePanelLoaded` |

### 8.3 Riscos de produto

| Risco | Impacto | Mitigacao |
|---|---|---|
| Patch muda DOM do champ select/Settings | Views nao aparecem | Roteamento por fase, `selectors.ts` unico, fallback flutuante, fixtures por patch |
| Pengu nao atualiza / CEF muda de major | Painel nao carrega | Daemon funciona sozinho; injetor proprio (etapa 03) |
| Preact 11 com API acima do Chromium 108 | Erro em runtime | Smoke em Chromium 108 (T-07); plano B Preact 10 |
| `lol-uikit-*` quebrado dentro do shadow | Visual errado | Fallback CSS proprio |
| Mixed content bloqueado | Sem ponte | Testar na T-03; plano B TLS local no daemon |
| Diferenca de timing do `socket.observe` entre v1.1.6 e app-hub | Fase perdida no inicio | `lcuFetch` inicial antes do observe |

---

## 9. Testes e criterios de aceite

### 9.1 Estrategia

1. **Unidade** (vitest + happy-dom): store (snapshot, eventos, `seq`, rollback otimista), router (todas as fases), client (fake WS: auth, backoff, heartbeat, lacuna de `seq`, 1008), discovery (bridge.json, faixa de portas), schema (mensagens validas/invalidas), host detect.
2. **Componentes** (@testing-library/preact): SuggestionsPanel, BuildPanel, SettingsSection, RiskDialog, StatusPill, com store fake.
3. **DOM fixtures**: HTML do champ select e Settings capturado no client real por patch (DevTools); testes de `selectors.ts` e `injector.ts` (achar ancora, reinjetar apos remover o no, idempotencia).
4. **Contrato**: fixtures JSON em `tests/contract/` iguais as de `daemon/tests/fixtures` (eventos WS e respostas REST); teste que todas passam no schema valibot. Mudanca de contrato quebra os dois lados.
5. **Smoke Chromium 108**: `playwright-core` 1.28.1 abre pagina `https` local com `window.Pengu`/`rcp`/`socket` falsos, carrega `dist/index.js`, simula fases, verifica que nao ha erro no console.
6. **E2E opcional**: `@playwright/test` 1.66.1 com `chromium.connectOverCDP` no client real com `debug_port` do Pengu (so maquina de dev).
7. **Estaticos**: `tsc --noEmit`, Biome, `check-forbidden-apis`, checagem do dist (um arquivo JS, sem `import(` de chunk, sem `.css`).

### 9.2 Criterios de aceite

| ID | Criterio | Como verificar |
|---|---|---|
| CA-01 | `dist/` contem so `index.js` e `manifest.json`; `index.js` sem imports externos | script de checagem no CI |
| CA-02 | Bundle passa no smoke Chromium 108 sem erro de console | teste smoke |
| CA-03 | Com Pengu v1.1.6 e client aberto, o StatusPill aparece e mostra `online` em ate 3 s apos o daemon subir | manual, roteiro em `tests/e2e-cdp/README.md` |
| CA-04 | Daemon desligado: StatusPill `offline`, client sem erro; ao subir o daemon, reconecta sozinho em ate 31 s | manual + unit de backoff |
| CA-05 | Token errado: estado `unauthorized`, sem loop de reconexao agressivo (backoff no teto) | unit |
| CA-06 | `api_version` `"2.0.0"` no `/v1/health`: estado `incompatible` e aviso | unit |
| CA-07 | No champ select, lista de sugestoes aparece; clique envia `POST /v1/actions/hover` com `champion_id` e `action_id`; nenhum request com lock | unit + manual com fake daemon |
| CA-08 | Botao Importar envia `POST /v1/builds/apply` e mostra resultado | componente + manual |
| CA-09 | Ligar auto-accept abre RiskDialog; Cancelar nao envia `PUT`; Confirmar envia `PUT /v1/features/auto_accept` com `ack_risk:true` e `ack_text_version` | componente |
| CA-10 | Toggle recusado pelo daemon reverte em ate 5 s com Toast de erro | unit |
| CA-11 | Em `InProgress` nenhum elemento `#draftsage-*` existe no DOM | unit do router + manual |
| CA-12 | Remover o no ancora via DevTools faz a view voltar no proximo frame, sem duplicar | fixture + manual |
| CA-13 | Carregar o modulo duas vezes nao cria views duplicadas | unit |
| CA-14 | Mensagem WS invalida e descartada e contada; UI continua | unit |
| CA-15 | Busca no bundle e nos logs de teste nao encontra o token de teste | teste que injeta token conhecido e faz grep na saida |
| CA-16 | Mesmo `index.js` (mesmo sha256) roda com host fake Pengu e host fake draftsage | smoke parametrizado |
| CA-17 | Preferencias de UI persistem entre reinicios do client via DataStore, nada em `localStorage` | manual + unit do adapter |
| CA-18 | Secao Settings mostra status da chave Claude sem exibir valor | componente |

---

## 10. Plano de implementacao

Estimativas para uma pessoa, em horas (h). Total aproximado: 95 h.

| # | Tarefa | Depende de | Est. |
|---|---|---|---|
| T-01 | Esqueleto `painel/`: package.json, tsconfig, Biome, Vite 8 lib (chrome108, `?inline`), Preact, script de checagem do dist | - | 4 h |
| T-02 | Copiar `pengu.d.ts` com atribuicao; `draftsage-host.d.ts`; `index.ts` vazio com `init`/`load` e log; instalar no Pengu v1.1.6 e ver o log no DevTools | T-01 | 3 h |
| T-03 | Verificacoes no client aberto: `location.origin`, `fetch`/`WebSocket` para `127.0.0.1` a partir da pagina (servidor de teste), CSP, `lol-uikit-*` dentro de shadow root, captura do HTML de champ select e Settings como fixtures | T-02 | 4 h |
| T-04 | `host/adapter.ts`, `host/pengu.ts`, `host/draftsage.ts` (fake), deteccao e testes | T-02 | 5 h |
| T-05 | `bridge/schema.ts` (valibot) e fixtures de contrato iniciais alinhadas com a spec 01 | spec 01 | 4 h |
| T-06 | `bridge/discovery.ts` + `bridge/client.ts` (REST, WS, auth, backoff, heartbeat, seq) com fake WS | T-04, T-05 | 10 h |
| T-07 | Smoke Chromium 108 (playwright-core 1.28.1) com host fake; validar Preact 11 + signals no 108 (decide ADR-01 plano B) | T-01 | 4 h |
| T-08 | `state/store.ts` e `router/screens.ts` com testes | T-06 | 5 h |
| T-09 | `dom/injector.ts`, `dom/selectors.ts`, `ui/mount.ts`, `ui/uikit.tsx` com testes de fixture | T-03, T-08 | 8 h |
| T-10 | `StatusPill` e `FloatingPanel` (fallback) | T-09 | 4 h |
| T-11 | CommandBar e Toasts | T-08 | 3 h |
| T-12 | `SettingsSection` + `RiskDialog` (secao por DOM) | T-09 | 8 h |
| T-13 | `SuggestionsPanel` (hover via daemon) | T-09, fatia `suggestions` do estado do daemon | 6 h |
| T-14 | `BuildPanel` (Importar, resultado `action.executed`) | T-09, daemon `/v1/builds/apply` | 6 h |
| T-15 | `RiskBanner` no champ select quando automacao ligada | T-12 | 2 h |
| T-16 | Dev loop: dev server https (mkcert) + `dev/index.dev.js` + `install-dev.mjs` | T-01 | 3 h |
| T-17 | `gen-openapi.mjs` e troca dos tipos manuais pelos gerados | daemon com OpenAPI | 3 h |
| T-18 | `write-manifest.mjs`, `THIRD_PARTY_NOTICES.md`, artefato final para o instalador | T-01 | 2 h |
| T-19 | `Settings.register` quando `window.Settings` existir (Pengu v1.2) | T-12 | 3 h |
| T-20 | Roteiro manual de aceite no client real (CA-03, 04, 11, 12, 17) e ajustes | todos | 6 h |
| T-21 | Validacao com o host real do injetor (etapa 03) | spec/impl 03 | 4 h |

Ordem de MVP: T-01 a T-11, T-13, T-14, T-20 (painel funcional no Pengu). Depois T-12, T-15, T-16 a T-19, T-21.

---

## 11. Questoes em aberto

Fechadas pelo 00-visao-geral: Q-01 (C-09), Q-08 (o injetor nao oferece `Settings.register` na v1, secao 6), Q-09 (modos exclusivos, secao 1), Q-10 (`https://draftsage/panel/`, C-17), Q-11 (porta 48410-48419 provisoria e campos da spec 01), Q-12 (`auto_import` ligado, `advisor` desligado, sem "desfazer" na v1). Q-02, Q-03 e Q-13 viraram V-02, V-01 e V-03 no 00.

| ID | Questao | Dono | Como fechar |
|---|---|---|---|
| Q-01 | Entrega do token no modo Pengu: `bridge.json` na pasta do plugin (proposta, risco aceito) ou pareamento com confirmacao do usuario | 01 + 02 | Decisao conjunta na spec 01 |
| Q-02 | Origem real da pagina do LCUX (`https://127.0.0.1:<porta>` segundo design.md) | 02 | T-03, `location.origin` |
| Q-03 | `http`/`ws` para 127.0.0.1 a partir da pagina `https` no CEF 108 sem flags (mixed content, CSP connect-src) | 02 | T-03; se falhar, TLS local no daemon |
| Q-04 | Preact 11.3.0 e @preact/signals 2.12.0 funcionam no Chromium 108 | 02 | T-07; plano B Preact 10 (versao a verificar) |
| Q-05 | TypeScript 7.1.2 com tipos do Preact e do Pengu | 02 | T-01; fallback 6.0.3 |
| Q-06 | Seletores e ancoras atuais de champ select e Settings | 02 | T-03 (client estava fechado na pesquisa) |
| Q-07 | `lol-uikit-*` renderizam corretamente dentro do nosso shadow root | 02 | T-03 |
| Q-08 | Nosso injetor oferece equivalente a `Settings.register`? | 03 | Spec 03 |
| Q-09 | Prioridade de host com Pengu e injetor ativos ao mesmo tempo | 03 + 04 | Spec 03/04 |
| Q-10 | Nome do scheme/host sintetico do injetor (`https://plugins/` ou outro) e se ele serve so `index.js` | 03 | Spec 03 |
| Q-11 | Porta e faixa de fallback do daemon; nomes finais dos campos do OpenAPI | 01 | Spec 01 |
| Q-12 | Defaults de `autoImportOnLock` e `claudeAdvisor`; existencia de acao "desfazer import" | 01 | Spec 01 |
| Q-13 | Pasta de plugins do Pengu numa instalacao padrao do usuario | 04 | Spec 04 |
| Q-14 | Uso de fontes e elementos visuais do client: so referenciar o que ja esta carregado, sem redistribuir; confirmar que nao ha asset da Riot no bundle | 02 | CA-01 + revisao |
| Q-15 | Versao do msw 3.0.13 e se o suporte a WebSocket cobre o fake do daemon; senao, servidor `ws` local | 02 | T-06 |
