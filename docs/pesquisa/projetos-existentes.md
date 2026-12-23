# Projetos existentes

Pesquisa feita em 2026-12-21 com gh API, WebSearch e WebFetch. Todos os repositorios abaixo foram verificados (existem). Estrelas e ultimo commit sao os valores da verificacao. A busca de repos do gh bateu no rate limit no meio da pesquisa, entao pode haver projetos relevantes que ficaram de fora.

Legenda do veredito:

- **dependencia**: entra no projeto como runtime ou biblioteca.
- **base**: copiamos codigo ou template (so licencas permissivas).
- **referencia**: estudamos ideias, sem copiar codigo (licenca restritiva, sem licenca, parado ou fora da stack).
- **descartar**: arquivado ou parado, so leitura historica.

## Runtime da UI (Pengu Loader)

| Projeto | Veredito | Estrelas | Ultimo commit | Licenca | O que reaproveitar |
|---|---|---|---|---|---|
| [PenguLoader/PenguLoader](https://github.com/PenguLoader/PenguLoader) | dependencia | 806 | 2026-12-17 | MIT | Runtime do plugin, sem fork. Estavel v1.1.6 (2024-12-02); pre-releases v1.2.0-dev.328.1 e v1.1.6-main-ready.325.1 (2026-07-31). Ler `docs/design.md` no branch `2026` e `packages/preload/src/preload/rcp/socket.ts`. |
| [PenguLoader/docs](https://github.com/PenguLoader/docs) | referencia | 6 | 2026-09-26 | nao declarada | Docs oficiais (pengu.lol): runtime-api, lcu-request, npm-typescript, asset-handling, policy, faqs. Parte descreve a v1.2, ainda pre-release. |
| [PenguLoader/templates](https://github.com/PenguLoader/templates) | base | 2 | 2024-05-26 | MIT | Copiar `advanced-ts-vite` como base do plugin e atualizar deps (os templates usam vite ^4). |
| [PenguLoader/pengu-rust](https://github.com/PenguLoader/pengu-rust) | base | 4 | 2026-12-07 | MIT | Copiar `packages/types` (@pengujs/types) como `.d.ts` local; o pacote da 404 no npm. |
| [PenguLoader/awesome-pengu](https://github.com/PenguLoader/awesome-pengu) | referencia | 33 | 2026-11-06 | nenhuma | Catalogo de plugins. O link do MTZ Plugins da 404. |
| [nomi-san/balance-buff-viewer](https://github.com/nomi-san/balance-buff-viewer) | base | 45 | 2026-12-09 | MIT | Exemplo do mantenedor do Pengu: build Vite+TS e injecao de UI no champ select. |

## Plugins Pengu com escopo parecido

| Projeto | Veredito | Estrelas | Ultimo commit | Licenca | O que reaproveitar |
|---|---|---|---|---|---|
| [Nicetyone/league-lean](https://github.com/Nicetyone/league-lean) | base | 20 | 2026-05-06 | MIT (LICENSE lido; o GitHub classifica como "other") | Padrao `lib/registry` (feature com `start()` que devolve `stop()`), sidebar no champ select, `lib/endpoints.js` unico, providers por fonte com fallback, lista documentada de endpoints LCU. Parado desde 2026-05. |
| [rumi-chan/league-client-mcp](https://github.com/rumi-chan/league-client-mcp) | base | 20 | 2026-03-27 | MIT | Arquitetura mais proxima da nossa: plugin Pengu + processo local via `ws://127.0.0.1:8080`. Copiar o cliente WS de `lol-plugin/src/index.ts` (backoff exponencial, request/response) e trocar o lado Node pelo daemon Python. |
| [justinjd00/lumen](https://github.com/justinjd00/lumen) | base (trechos) | 3 | 2026-11-29 | MIT | UX de sugestao: "Smart Pick" sugere ate 3 campeoes com motivo, o clique so faz hover e o lock fica com o usuario. Registro na CommandBar. |
| [lologrignola/Relay](https://github.com/lologrignola/Relay) | base (trechos) | 0 | 2026-08-24 | MIT | Integracao com a tela de Settings nativa do client (alternativa ao Settings API da v1.2). Sem tracao. |
| [WJZ-P/sona](https://github.com/WJZ-P/sona) | referencia | 1245 | 2026-12-17 | AGPL-3.0 | Plugin mais completo (v1.16.1). Estudar `InjectorManager` (MutationObserver + rAF que reinjeta UI), features ligadas pelo store, painel OP.GG, `pengu.d.ts`. Nao copiar codigo (AGPL). |
| [dumpsabfuck/auto-champion-select](https://github.com/dumpsabfuck/auto-champion-select) (ex controlado/auto-champion-select) | referencia | 21 | 2026-09-07 | GPL-3.0-or-later (package.json) | Logica de actions e timers do champ select, componentes de dropdown e prioridade, i18n pt-BR. Nao copiar codigo. |
| [Yimikami/pengu-plugins](https://github.com/Yimikami/pengu-plugins) | referencia | 13 | 2026-10-01 | nenhuma | `RunePlugin.js`: retry so em GET, indices server/tier do u.gg, mapa runa para arvore. Sem licenca, nao copiar. |
| [spookier/Rose](https://github.com/spookier/Rose) | referencia tecnica | 0 | 2026-12-12 | MIT | Bridge Python para Pengu: websockets em 127.0.0.1 (portas 50000-50099), descoberta por `GET /bridge-port`, validacao de Origin/Host em `utils/core/security.py`, watchdog de event loop. E fork de Alban1911/Rose. O produto e skin changer (viola ToS): nunca usar como dependencia. |

## LCU e apps externos

| Projeto | Veredito | Estrelas | Ultimo commit | Licenca | O que reaproveitar |
|---|---|---|---|---|---|
| [LeagueAkari/LeagueAkari](https://github.com/LeagueAkari/LeagueAkari) (Hanxven/LeagueAkari redireciona) | referencia (portar com atribuicao) | 5023 | 2026-12-20 | MIT | Modulos `src/main/shards` (auto-gameflow, auto-select, auto-champ-config). Cliente OP.GG tipado em `src/shared/http-api-axios-helper/opgg/index.ts` e auditoria `docs/champion-data/opgg-audit-2026-11-15.md`. App Electron, nao serve como dependencia. |
| [sousa-andre/lcu-driver](https://github.com/sousa-andre/lcu-driver) | dependencia ou referencia (ver conflito) | 124 | 2024-11-30 | MIT | PyPI 3.0.2. Descoberta via lockfile/processo, REST e WAMP. Issues abertas #42, #44, #45 (event loop, fechamento, queda ao entrar em partida). |
| [zkiller1236/lol-cli](https://github.com/zkiller1236/lol-cli) | base (revisar antes) | 0 | 2026-12-18 | MIT | Conector Python recente: `lcu/connection.py` (lockfile com fallback para linha de comando, httpx async, 50 ms entre requests), `lcu/events.py` (WAMP com dispatch por URI), `api/champselect.py`, `api/perks.py`. Sem tracao. |
| [369gabriel/tiamat](https://github.com/369gabriel/tiamat) | referencia | 96 | 2026-12-10 | GPL-3.0 | Fluxo Python de gameflow e champ select (requests + psutil). Nao copiar codigo. |
| [dysolix/hasagi-types](https://github.com/dysolix/hasagi-types) | dependencia de dev | 11 | 2026-10-27 | MIT | `swagger.json` da LCU (16.21) para gerar modelos Pydantic e tipos TS. hasagi-core (MIT, 22 estrelas) so referencia. |
| [KebsCS/lcu-and-riotclient-api](https://github.com/KebsCS/lcu-and-riotclient-api) | referencia | 171 | 2026-10-18 | nenhuma | Docs de endpoints (lcu.kebs.dev), swagger 26.20. |
| [KebsCS/LeagueClientDebugger](https://github.com/KebsCS/LeagueClientDebugger) | ferramenta de dev | 134 | 2026-10-19 | nenhuma | Inspecionar trafego do client para descobrir payloads. |
| [BlossomiShymae/Needlework.Net](https://github.com/BlossomiShymae/Needlework.Net) | ferramenta de dev | 164 | 2026-05-25 | MIT | Explorer da LCU com console REST e visualizador de eventos WS. |
| [Pupix/lcu-connector](https://github.com/Pupix/lcu-connector) | referencia | 116 | 2026-09-22 | MIT | Algoritmo de descoberta (lib Node). |
| [junlarsen/league-connect](https://github.com/junlarsen/league-connect) | referencia | 166 | 2024-08-31 | MIT | WAMP subscribe e HTTP/2 (Node). Parado. |
| [elliejs/Willump](https://github.com/elliejs/Willump) | referencia | 81 | 2023-11-25 | MIT | Alternativa ao lcu-driver. Abandonado. |
| [AlsoSylv/Irelia](https://docs.rs/crate/irelia/0.11.2/source/src/tls/rustls.rs) | referencia | 32 | 2026-11-04 | MIT | Ideia de TLS com `riotgames.pem` como unica raiz em vez de `verify=False`. |
| [KebsCS/KBotExt](https://github.com/KebsCS/KBotExt) | referencia | 465 | 2024-12-13 | nenhuma | So endpoints. |
| [Ch1nYu/arampilot](https://github.com/Ch1nYu/arampilot) | referencia | 1 | 2026-12-21 | MIT | UX de ARAM (banco, reroll) sem simular input. Rust, projeto novo. |
| [wuTims/ban-teemo](https://github.com/wuTims/ban-teemo) | referencia | 0 | 2026-02-03 | AGPL-3.0 | Unico exemplo encontrado de LLM em draft (sem LCU confirmado). So ideias de prompt. |

## Builds e dados

| Projeto | Veredito | Estrelas | Ultimo commit | Licenca | O que reaproveitar |
|---|---|---|---|---|---|
| [opgginc/opgg-mcp](https://github.com/opgginc/opgg-mcp) | dependencia | 111 | 2026-12-10 | MIT | MCP remoto oficial em `https://mcp-api.op.gg/mcp` (`lol_get_champion_analysis`, `lol_get_lane_matchup_guide` etc.). Limites e termos do endpoint nao verificados. |
| CommunityDragon / Data Dragon | dependencia | - | - | - | Normalizacao de IDs (champion-summary, perkstyles, summoner-spells, items). Responderam 200. |
| [imranmaj/puppy](https://github.com/imranmaj/puppy) | base | 4 | 2025-08-07 | MIT | Estrutura de fetcher por fonte em Python e query GraphQL do Mobalytics. |
| [kade-robertson/uggo](https://github.com/kade-robertson/uggo) | referencia | 9 | 2026-12-11 | MIT | Esquema da API do u.gg (`crates/ugg-api/src/lib.rs`) para portar a Pydantic. Fonte instavel. |
| [cangzhang/champ-r](https://github.com/cangzhang/champ-r) (= cangzhang/ChampR) | referencia | 1672 | 2026-04-17 | LGPL-2.1 | Arquitetura coletor + servidor + cliente LCU. Nao reaproveitar codigo. |
| [xPerSki/lolalytics-api](https://github.com/xPerSki/lolalytics-api) | descartar | 4 | 2025-07-16 | MIT | Melhor chamar direto `a1.lolalytics.com/mega/`. |
| [meraki-analytics/lolstaticdata](https://github.com/meraki-analytics/lolstaticdata) | descartar | 106 | 2025-11-12 | MIT | DDragon/CDragon cobrem o mesmo. |

## Claude

| Projeto | Veredito | Estrelas | Ultimo commit | Licenca | O que reaproveitar |
|---|---|---|---|---|---|
| [anthropics/anthropic-sdk-python](https://github.com/anthropics/anthropic-sdk-python) | dependencia | 4206 | 2026-12-21 | Apache-2.0 | PyPI `anthropic` 2.24.0 (requires-python >=3.10, depende de httpx2). `AsyncAnthropic`, `messages.parse`, tools strict, prompt caching. |

Nenhum projeto open source encontrado liga o champ select da LCU a um LLM. A camada Claude sera escrita do zero.

## Descartados ou so leitura

| Projeto | Motivo | Estrelas | Ultimo commit | Licenca |
|---|---|---|---|---|
| [Zzaphkiel/Seraphine](https://github.com/Zzaphkiel/Seraphine) | Arquivado | 3092 | 2025-03-09 | nenhuma detectada (README cita GPLv3 e proibe uso comercial) |
| [HextechDocs/lcu-explorer](https://github.com/HextechDocs/lcu-explorer) | Arquivado; usar Needlework.Net | 138 | 2024-08-10 | nenhuma |
| [pipe01/legendary-rune-maker](https://github.com/pipe01/legendary-rune-maker) | Parado | 85 | 2022-12-08 | MPL-2.0 |
| [stirante/RuneChanger](https://github.com/stirante/RuneChanger) | Parado e GPL | 84 | 2023-04-14 | GPL-3.0 |

## Conflitos entre as pesquisas

- **Licenca do auto-champion-select**: duas pesquisas disseram "sem licenca"; a verificacao achou GPL-3.0-or-later no package.json. Vale GPL: nao copiar.
- **Licenca do league-lean**: a pesquisa de builds disse "sem licenca verificada"; a verificacao leu o LICENSE e e MIT. Vale MIT.
- **lcu-driver**: a pesquisa python-lcu e a verificacao recomendam como dependencia inicial; as pesquisas lcu-api e python-stack recomendam conector proprio (httpx2 + websockets), porque esta parado desde 2024-11 e acopla aiohttp e o proprio loop. Decisao em `docs/decisao-de-stack.md`.
- **Rose**: uma pesquisa usou spookier/Rose como referencia do bridge, outra mandou evitar (Alban1911/Rose, skin changer). A verificacao mostra que spookier e fork de Alban1911. Usar so a ideia tecnica do bridge.
- **Origem do plugin**: a pesquisa do Pengu diz que a pagina roda em `https://127.0.0.1:<porta aleatoria>`; a de Python stack fala em `https://riot:<porta>`. Confirmar no primeiro teste (DevTools, `location.origin`) antes de fixar o regex de CORS.
- **Linguagem do arampilot**: pesquisa disse "nao verificada"; verificacao diz Rust.
