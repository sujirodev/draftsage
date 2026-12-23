# Boas praticas por stack

Pesquisa de 2026-12-21. Versoes de pacotes conferidas no PyPI nessa data.

## 1. Plugin Pengu Loader

**Versao alvo.** A ultima estavel e a v1.1.6 (2024-12-02). A v1.2 (Settings, `context.fs`, JSON gravavel, `window.os`) so existe em pre-release (v1.2.0-dev.328.1, 2026-07-31), embora a docs ja a descreva. Mirar na API da v1.1.x (`init`/`load`, `context.rcp`, `context.socket`, `DataStore`, `CommandBar`, `Toast`, `Effect`) e detectar o resto em runtime (`typeof window.Settings !== 'undefined'`).

**Estrutura.**
- Pasta propria e com namespace: `plugins/@<autor>/draftsage/index.js`. Plugin de arquivo unico nao recebe `meta`/`fs`.
- ES module, UTF-8 sem BOM, `index.js` unico gerado pelo build.
- Partir do template `advanced-ts-vite` (HMR via `vite-plugin-mkcert` em https://localhost) com deps atualizadas (vite 6). Ajustar `config.penguPath` no package.json para o build cair direto em `plugins/<nome>`. Seguir o guia de Asset Handling, senao os paths do bundle quebram.
- Tipos: copiar `packages/types` do pengu-rust para um `.d.ts` local (`@pengujs/types` da 404 no npm).

**Ciclo de vida.**
- `init(context)` e aguardado antes das RCPs do client, com teto de 15 s somando todos os plugins. Ali so registrar `rcp.preInit`/`postInit`. Rede, DOM e conexao com o daemon vao para `load()` ou depois de `rcp.whenReady`.
- Hooks rcp nao funcionam depois que o RCP alvo carregou. Nao fazer hook em `rcp-fe-common-libs`.

**Dados da LCU no plugin.**
- `fetch('/lol-...')` relativo, ja autenticado.
- `context.socket.observe('/lol-champ-select/v1/session', cb)` em vez de abrir outro WebSocket WAMP.
- O plugin e so UI: a fonte da verdade e o daemon Python. Nao duplicar logica de automacao no plugin.

**Ponte com o daemon.**
- `http://127.0.0.1:<porta>` e `ws://127.0.0.1:<porta>` funcionam dentro do LCUX sem desligar web security (comprovado pelo Rose e pelo league-client-mcp).
- Porta fixa com faixa de fallback e endpoint de descoberta (`/health` ou `/port`).
- Reconectar com backoff exponencial: o daemon pode subir depois do client.
- Nao exigir `isecure_mode` (`--disable-web-security`) nem `use_riotclient`.

**UI resiliente.**
- Um unico `MutationObserver` com throttle via `requestAnimationFrame` que reinjeta paineis quando o client recria o DOM (ideia do InjectorManager do sona). Ids e prefixo de classe proprios.
- Seletores de DOM quebram em patch; manter uma secao de "manutencao de dia de patch" (como o league-lean).

**Persistencia e configuracao.**
- So `DataStore` com chave prefixada (`draftsage/...`). `localStorage` e IndexedDB se perdem porque a porta da origem muda a cada launch.
- A configuracao principal fica no daemon. O plugin guarda so preferencias de UI.
- Toggles via `CommandBar.addAction` (nome dinamico "Ativar/Desativar X"), `Settings.register` quando houver v1.2, ou secao propria na tela de Settings como o Relay. Status com `Toast`.

**Depuracao.** DevTools com Ctrl+Shift+I. Evitar Ctrl+Shift+R repetido (vaza memoria segundo a FAQ); preferir `restartClient()`.

Fontes: [design.md](https://github.com/PenguLoader/PenguLoader/blob/2026/docs/design.md), [javascript-plugin](https://github.com/PenguLoader/docs/blob/main/docs/guide/javascript-plugin.md), [lcu-request](https://github.com/PenguLoader/docs/blob/main/docs/guide/lcu-request.md), [npm-typescript](https://github.com/PenguLoader/docs/blob/main/docs/guide/npm-typescript.md), [pengu-v1.2](https://github.com/PenguLoader/docs/blob/main/docs/guide/pengu-v1.2.md), [faqs](https://github.com/PenguLoader/docs/blob/main/docs/guide/faqs.md), [rcp](https://github.com/PenguLoader/docs/blob/main/docs/runtime-api/rcp.md), [socket](https://github.com/PenguLoader/docs/blob/main/docs/runtime-api/socket.md), [data-store](https://github.com/PenguLoader/docs/blob/main/docs/runtime-api/data-store.md), [command-bar](https://github.com/PenguLoader/docs/blob/main/docs/runtime-api/command-bar.md), [settings](https://github.com/PenguLoader/docs/blob/main/docs/runtime-api/settings.md), [templates](https://github.com/PenguLoader/templates), [sona](https://github.com/WJZ-P/sona), [league-client-mcp](https://github.com/rumi-chan/league-client-mcp), [Relay](https://github.com/lologrignola/Relay).

## 2. LCU (League Client API)

**Autenticacao.**
- Lockfile em `<pasta do LoL>\lockfile`, formato `name:pid:port:password:protocol`. Fallback: `--app-port` e `--remoting-auth-token` na linha de comando do `LeagueClientUx.exe` (psutil). Instalacao localizavel em `C:\ProgramData\Riot Games\RiotClientInstalls.json`.
- REST em `https://127.0.0.1:{port}` com Basic `riot:{password}`. Preferir um `ssl.SSLContext` que confia so no `riotgames.pem` (padrao do Irelia) em vez de `verify=False`.
- Porta e senha mudam a cada inicializacao: tratar client fechado/reiniciado como estado normal.

**WebSocket (WAMP 1.0).**
- `wss://127.0.0.1:{port}`, mesmo header Authorization, subprotocolo `wamp`.
- Assinar so topicos especificos: `[5, "OnJsonApiEvent_lol-gameflow_v1_gameflow-phase"]`, `..._lol-matchmaking_v1_ready-check`, `..._lol-champ-select_v1_session`, `..._lol-perks_v1_pages`. Opcode 6 cancela. Eventos chegam como `[8, nome, {data, eventType, uri}]`.
- Nao assinar o topico amplo e o especifico ao mesmo tempo (eventos duplicados).
- Reconectar com backoff.

**Endpoints do escopo** (schema hasagi 16.21 + lol-cli; confirmar no client na primeira execucao):

| Funcao | Endpoint |
|---|---|
| Ready check | `GET /lol-matchmaking/v1/ready-check`, `POST .../ready-check/accept` e `/decline` |
| Fase | `GET /lol-gameflow/v1/gameflow-phase`, `GET /lol-gameflow/v1/session` |
| Champ select | `GET /lol-champ-select/v1/session`; hover `PATCH /session/actions/{id}` com `{championId}`; lock com `{championId, completed:true}` |
| Validacao de pick/ban | `GET /lol-champ-select/v1/pickable-champion-ids`, `/bannable-champion-ids` |
| Feiticos | `PATCH /lol-champ-select/v1/session/my-selection` com `{spell1Id, spell2Id}` |
| Runas | `GET /lol-perks/v1/inventory`, `POST/PUT/DELETE /lol-perks/v1/pages[/{id}]`, `PUT /lol-perks/v1/currentpage`, `PUT /lol-perks/v1/pages/validate` |
| Item sets | `GET/PUT /lol-item-sets/v1/item-sets/{summonerId}/sets` (summonerId de `GET /lol-summoner/v1/current-summoner`) |

**Regras de uso.**
- Champ select: agir so na action do `localPlayerCellId` com `isInProgress=true`, checando pickable/bannable e bans/picks ja travados. O `POST /actions/{id}/complete` responde 204 mas, segundo o lol-cli, nao trava mais: usar `PATCH` com `completed:true`.
- Padrao e sugerir ou fazer hover; lock automatico so se o usuario ligar. Usar `timer.adjustedTimeLeftInPhase` para agir perto do fim do prazo.
- Runas: checar `canAddCustomPage`; sem espaco, sobrescrever com `PUT` uma pagina criada pela ferramenta (prefixo no nome) e depois `PUT /currentpage`.
- Item sets: o `PUT` recebe a lista inteira. Fazer GET, mesclar por `uid` ou prefixo de titulo proprio, PUT. Nunca apagar sets do usuario.
- Intervalo minimo entre requests (o lol-cli usa 50 ms).
- Nao processar nomes de jogadores na champ select da Ranked Solo/Duo e nao implementar dodge.
- Gerar modelos a partir do `swagger.json` do hasagi-types e revalidar a cada patch. Explorar payloads com Needlework.Net ou LeagueClientDebugger.

Fontes: [hasagi-types swagger.json](https://raw.githubusercontent.com/dysolix/hasagi-types/main/swagger.json), [lcu-and-riotclient-api](https://github.com/KebsCS/lcu-and-riotclient-api), [hextechdocs WebSocket](https://hextechdocs.dev/getting-started-with-the-lcu-websocket/), [lol-cli](https://github.com/zkiller1236/lol-cli), [Needlework.Net](https://github.com/BlossomiShymae/Needlework.Net), [LeagueClientDebugger](https://github.com/KebsCS/LeagueClientDebugger), [Irelia TLS](https://docs.rs/crate/irelia/0.11.2/source/src/tls/rustls.rs), [riot-api-libraries LCU](https://riot-api-libraries.readthedocs.io/en/latest/lcu.html).

## 3. Daemon Python

**Projeto.**
- Python 3.12+ (websockets, FastAPI, uvicorn e pydantic-settings pedem >=3.11; PyInstaller 6.22.3 suporta <3.16). Fixar em `.python-version`.
- uv 0.14.0: `uv init --app` (layout `src/`), `uv.lock` versionado, grupo dev, tudo via `uv run`.

**Async e rede.**
- Um unico event loop: `uvicorn.Server(config).serve()` junto com as tasks LCU num `asyncio.TaskGroup` (ou lifespan do FastAPI). Sem threads; cancelamento limpo no shutdown.
- HTTP: httpx2 2.18.1 (o `anthropic` 2.24.0 ja depende dele, evita duas stacks HTTP) com `AsyncClient` de longa vida. aiohttp 3.14.5 e alternativa.
- WAMP: websockets 17.4, `websockets.asyncio.client.connect(uri, ssl=ctx, subprotocols=['wamp'], additional_headers=...)` e `async for ws in connect(...)` para reconexao automatica com backoff.
- Descoberta do client com psutil 7.2.2.
- Retry com tenacity 9.2.1 so nos scrapers.

**Servidor local (bridge).**
- FastAPI 0.168.4 + uvicorn 0.58.0, `host='127.0.0.1'` fixo (nunca 0.0.0.0).
- REST para comandos e estado, um WebSocket para push de eventos.
- Token: `secrets.token_urlsafe(32)` no primeiro start, gravado em `platformdirs.user_config_dir`; comparar com `hmac.compare_digest`. REST com `Authorization: Bearer`; WS com token na primeira mensagem ou query, rejeitando com `WebSocketException(code=status.WS_1008_POLICY_VIOLATION)` antes do `accept()`.
- `CORSMiddleware` com `allow_origin_regex` restrito a origem do client (nunca `*`) e `TrustedHostMiddleware(allowed_hosts=['127.0.0.1','localhost'])` contra DNS rebinding.

**Configuracao.**
- pydantic-settings 2.16.4 com `TomlConfigSettingsSource` (`toml_file=['config.default.toml', user_path]`), `env_prefix='DRAFTSAGE_'`, `env_nested_delimiter='__'`.
- Submodelo `Features` com toggles; automacoes que removem decisao comecam em `False`.
- Mudancas vindas do plugin reescrevem so o TOML do usuario e emitem evento de config alterada.
- `ANTHROPIC_API_KEY` no ambiente ou no Windows Credential Manager (keyring 25.7.0), como `SecretStr`. Nunca logar headers nem a senha do lockfile.

**Logs.** stdlib logging (ou structlog 26.1.0) com `RotatingFileHandler` em `platformdirs.user_log_dir` e filtro que redige tokens.

**Testes e qualidade.**
- pytest 9.2.0, pytest-asyncio 1.5.0, pytest-cov 7.1.0.
- Mock do REST: respx 0.23.1 ou pytest-httpx 0.36.2, mas confirmar que interceptam httpx2; senao usar `MockTransport` ou servidor fake.
- Servidor WAMP fake com `websockets.asyncio.server` reproduzindo fixtures JSON gravadas de sessoes reais.
- FastAPI TestClient para endpoints e auth do WS. Claude mockado por injecao; teste opcional `-m live`.
- ruff 0.17.8 e mypy 2.5.0 em CI (GitHub Actions `windows-latest` com `astral-sh/setup-uv`).

**Empacotamento.**
- PyInstaller 6.22.3 em `onedir` (onefile extrai para `%TEMP%\_MEIxxxx`, sobe mais devagar e tem mais relatos de falso positivo). Nuitka 4.4.4 `--standalone` como alternativa.
- Assinar o .exe e testar no Defender/VirusTotal. Nao rodar como administrador.
- Iniciar no logon (HKCU Run ou Task Scheduler) em modo ocioso, conectando quando o `LeagueClientUx.exe` aparecer. Instancia unica por lock ou porta.

Fontes: [uv init](https://docs.astral.sh/uv/concepts/projects/init/), [websockets client](https://websockets.readthedocs.io/en/stable/reference/asyncio/client.html), [pydantic-settings](https://raw.githubusercontent.com/pydantic/pydantic-settings/main/docs/index.md), [FastAPI WebSockets](https://fastapi.tiangolo.com/advanced/websockets/), [PyInstaller operating mode](https://pyinstaller.org/en/stable/operating-mode.html), [PyInstaller vs Nuitka](https://dev.to/weisshufer/from-pyinstaller-to-nuitka-convert-python-to-exe-without-false-positives-19jf), [httpx2](https://pypi.org/project/httpx2/), [anthropic no PyPI](https://pypi.org/pypi/anthropic/json), [hextechdocs FAQ](https://hextechdocs.dev/lcu-api-faq/).

## 4. Claude (Anthropic API)

- SDK oficial `anthropic` 2.24.0, `AsyncAnthropic()` reutilizado (le `ANTHROPIC_API_KEY` sozinho).
- Modelo padrao `claude-opus-5-5`; `claude-sonnet-5-5` ou `claude-haiku-5-5` quando latencia ou custo pesarem (o champ select tem timer).
- Saida estruturada com `client.messages.parse(output_format=ModeloPydantic)`.
- Tools com `strict: True` e `additionalProperties: false`; `tool_choice` auto (forcar `any`/`tool` da 400 no Opus 5.5 e Sonnet 5.5).
- `output_config={'effort': 'low'|'medium'}` explicito (default do Opus 5.5 e medium). Sem `budget_tokens`, sem `thinking` desligado e sem prefill (400).
- Prompt caching: system e tools estaveis com `cache_control` ephemeral; dados variaveis (estado do champ select) no final. Conferir `usage.cache_read_input_tokens`.
- Timeout curto por request (`with_options(timeout=...)`) e fallback deterministico: o LLM sugere, a regra local valida contra pickable/bannable IDs e decide.
- Tratar `stop_reason == 'refusal'` e erros tipados (`RateLimitError`, `APIConnectionError`, `APIStatusError`). Limite de uso por causa do custo.
- Mandar ao Claude so resumos numericos (top 2-3 paginas de runa com WR e n, feiticos, itens core, counters), nunca paginas cruas dos sites.
- Opcao: plugar o MCP oficial da OP.GG como ferramenta na chamada ao Claude.

Fontes: [anthropic-sdk-python](https://github.com/anthropics/anthropic-sdk-python), [PyPI anthropic](https://pypi.org/pypi/anthropic/json), skill claude-api do Claude Code (modelos, `messages.parse`, strict tools, caching, effort).

## 5. Fontes de builds

**Estado de cada fonte (testado em 2026-12-21).**

| Fonte | Acesso | Situacao |
|---|---|---|
| OP.GG MCP | `https://mcp-api.op.gg/mcp` (Streamable HTTP) | Canal oficial da OP.GG. Limites e termos nao verificados. |
| OP.GG JSON | `lol-api-champion.op.gg/api/{region}/champions/{ranked}/{id}/{pos}?tier=emerald_plus&target_champion={id}` | 200, nao documentado. Termos (2024) proibem scraping. |
| Lolalytics | `a1.lolalytics.com/mega/?ep=rune\|build-itemset\|counter\|tier&v=1&patch=16.24&c={slug}&lane=...` | 200 JSON. `c` e o slug (`aatrox`); `cid` numerico deu 4042. |
| Mobalytics | GraphQL `mobalytics.gg/api/lol/graphql/v1/query` | 200 para `{__typename}`. |
| u.gg | `stats2.u.gg/lol/1.5/overview/{patch}/ranked_solo_5x5/{id}/1.5.0.json` | 403 Cloudflare para cliente HTTP fora do navegador. Indice de versoes em static.bigbrain.gg responde. |
| Blitz | `league-champion-aggregate.iesdev.com` | Morto. |
| MetaSRC | so HTML | Sem API. |
| Data Dragon / CommunityDragon | `ddragon.leagueoflegends.com/api/versions.json` (16.24.1), `raw.communitydragon.org/latest/...` | 200. Normalizacao de IDs. |

**Praticas.**
- Interface unica de provider, por exemplo `BuildProvider.get_build(champ_id, position, tier, patch, vs_champ_id=None) -> BuildModel`, com saida normalizada (perks com primary/sub style e 9 ids, 2 feiticos, itens por fase, ordem de skills). Cada provider liga/desliga em config.
- IDs sempre via CommunityDragon/Data Dragon por patch. A arvore da runa sai de `perkstyles.json`, nao de tabela fixa.
- Patch atual por DDragon `versions.json` ou OP.GG `/api/meta/versions`; fallback para o patch anterior quando o novo tem pouca amostra.
- Cache em disco por (fonte, patch, campeao, posicao, tier, adversario) com TTL de horas e pre-busca no inicio do champ select.
- Requests serializados, rate limit baixo, timeout 5-10 s, retry so em GET, User-Agent identificavel, circuit breaker por fonte. Falha de validacao Pydantic desliga a fonte e cai na proxima.
- Testes de contrato com fixtures salvas por patch (como a auditoria do LeagueAkari).
- Matchup: OP.GG `target_champion` ou `/counters/{targetId}`; Lolalytics `ep=counter`. Descartar amostras pequenas antes de mandar ao Claude.
- Casos especiais: Kha'Zix (evolucoes), Viktor (`skill_evolves`), Jayce (sem R), ordem de skills com 15 niveis, rotas proprias de ARAM/Arena/URF.
- u.gg: se for usar, buscar no Chromium do client via plugin e repassar ao daemon. Nao tentar burlar o Cloudflare no Python.

Fontes: [opgg-mcp](https://github.com/opgginc/opgg-mcp), [LeagueAkari cliente OP.GG](https://github.com/Hanxven/LeagueAkari/blob/HEAD/src/shared/http-api-axios-helper/opgg/index.ts), [auditoria OP.GG](https://github.com/Hanxven/LeagueAkari/blob/HEAD/docs/champion-data/opgg-audit-2026-11-15.md), [league-lean endpoints](https://github.com/Nicetyone/league-lean/blob/HEAD/lib/endpoints.js), [RunePlugin.js](https://github.com/Yimikami/pengu-plugins/blob/HEAD/RunePlugin.js), [uggo ugg-api](https://github.com/kade-robertson/uggo/blob/HEAD/crates/ugg-api/src/lib.rs), [puppy Mobalytics](https://github.com/imranmaj/puppy/blob/HEAD/puppy/apis/data/mobalytics/fetcher.py), [CommunityDragon perkstyles](https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/default/v1/perkstyles.json), [Data Dragon versions](https://ddragon.leagueoflegends.com/api/versions.json).
