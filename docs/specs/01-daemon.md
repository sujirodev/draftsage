# Spec 01: Daemon Python (draftsage)

Versao da spec: 1.0 (2026-12-21). Etapa 1 de 4 (daemon, painel, injetor, instalador).

Insumos: `docs/decisao-de-stack.md`, `docs/pesquisa/boas-praticas.md`, `docs/pesquisa/riscos-e-politicas.md`, `docs/pesquisa/projetos-existentes.md`, `docs/pesquisa/injetor.md`, relatorio de arquitetura e relatorio de boas praticas desta rodada. Versoes de pacotes conferidas de novo no PyPI em 2026-12-21 (`https://pypi.org/pypi/<pacote>/json`) durante a escrita desta spec.

Contratos entre etapas: `docs/specs/00-visao-geral.md` e a fonte unica da verdade (porta, token, `bridge.json`, rotas, WS, caminhos, codigos de saida). Onde esta spec divergir dele, vale o 00.

Convencao: o que esta marcado **a verificar** nao foi confirmado ao vivo e nao pode ser tratado como fato na implementacao ate a tarefa de verificacao correspondente (secao 10) fechar.

---

## 1. Objetivo e escopo

### 1.1 Objetivo

O daemon e um processo Python local, sem privilegio de administrador, que:

1. conecta na LCU (League Client Update API) do client aberto via REST + WebSocket WAMP 1.0, descobrindo porta e senha pelo lockfile;
2. mantem um estado unico e versionado da sessao (conexao, fase do gameflow, champ select resumido);
3. executa funcoes com liga/desliga: import de runas, feiticos e item sets, sugestoes de pick/ban (ligadas por padrao); auto-accept, auto-ban e auto-lock (desligados por padrao, so com aceite explicito de risco);
4. busca builds e runas por campeao, posicao e matchup em fontes externas (OP.GG MCP principal, Lolalytics, Mobalytics; u.gg desligado);
5. usa o Claude (SDK `anthropic`) como conselheiro: o Claude sugere, a regra local valida e executa; sem chave ou com erro, cai no ranqueador deterministico;
6. expoe uma API local (FastAPI) em `127.0.0.1` com token para o painel (etapa 2), igual no modo Pengu e no modo injetor.

O daemon e dono de toda a logica e funciona sozinho: se o painel ou o injetor quebrarem num patch do client, as funcoes continuam (principio 1 do `decisao-de-stack.md`).

### 1.2 Escopo

- Conector LCU proprio (descoberta, REST, WAMP, reconexao, PolicyGuard).
- Nucleo de dominio: supervisor, event bus, store de estado, registry de features, pipeline Proposta -> Validador -> Executor.
- Providers de build com cache e circuit breaker; dados estaticos (Data Dragon / CommunityDragon).
- Servico Claude com fallback deterministico e teto de gasto.
- API local REST + WebSocket, contratos exportados (OpenAPI e JSON Schema).
- Persistencia (TOML, keyring, SQLite), logs, diagnostico.
- CLI (`run`, `record`, `diag`, `print-token`, `config get|set`, `rotate-token`).
- Testes (unidade, contrato, integracao com FakeLcu) e build PyInstaller onedir consumido pela etapa 4.

### 1.3 Fora de escopo

- Qualquer automacao ou leitura dentro da partida; qualquer acesso ao processo `League of Legends.exe` ou a memoria do jogo.
- Lobby reveal, desanonimizacao de jogadores, leitura de nomes na champ select de Ranked Solo/Duo, dodge (manual ou automatico), quit de champ select.
- Simulacao de input (mouse/teclado).
- UI (etapa 2), injecao no client (etapa 3), instalador, IFEO, auto-start, atualizacao e desinstalacao (etapa 4). O daemon so oferece flags e endpoints para elas.
- Burlar Cloudflare do u.gg ou qualquer protecao de site.
- Bandeja do sistema (tray): fica para a etapa 4 ou versao posterior; o daemon so expoe `POST /v1/shutdown` e evento nomeado.
- macOS e Linux.

---

## 2. Requisitos

### 2.1 Requisitos funcionais

**Conexao LCU**

- RF-01. Descobrir o client por psutil (processo `LeagueClientUx.exe`) e lockfile `<pasta do LoL>\lockfile` no formato `name:pid:port:password:protocol`; fallback para os argumentos `--app-port` e `--remoting-auth-token` da linha de comando do processo; localizar a instalacao por `C:\ProgramData\Riot Games\RiotClientInstalls.json`.
- RF-02. Manter a maquina de estados `AGUARDANDO_CLIENT -> CONECTANDO -> CONECTADO -> AGUARDANDO_CLIENT`, com polling de 5 s ocioso e 1 s com Riot Client aberto (`lcu/discovery.py` implementa a interface `ClientWatch`/`ClientInfo` da spec 04, ver 00-visao-geral C-24) e backoff exponencial com jitter (teto 60 s) em falhas.
- RF-03. Fazer REST em `https://127.0.0.1:{port}` com Basic `riot:{password}` e TLS que confia somente no `riotgames.pem` (nunca `verify=False`).
- RF-04. Abrir WAMP em `wss://127.0.0.1:{port}` com subprotocolo `wamp`, assinar so topicos especificos (opcode 5), cancelar com opcode 6, despachar eventos opcode 8 `[8, topico, {data, eventType, uri}]`. Topicos minimos: `OnJsonApiEvent_lol-gameflow_v1_gameflow-phase`, `OnJsonApiEvent_lol-matchmaking_v1_ready-check`, `OnJsonApiEvent_lol-champ-select_v1_session`, `OnJsonApiEvent_lol-perks_v1_pages`.
- RF-05. A cada (re)conexao, ressincronizar por GET (`/lol-gameflow/v1/gameflow-phase`, `/lol-matchmaking/v1/ready-check`, `/lol-champ-select/v1/session`, `/lol-summoner/v1/current-summoner`) antes de confiar nos eventos.
- RF-06. Toda escrita na LCU passa pelo `LcuGateway` com `PolicyGuard` (allowlist de metodo + rota, bloqueios da secao 8). Escrita fora da allowlist retorna erro `policy_blocked` e gera auditoria.

**Estado e eventos**

- RF-07. Manter `StateStore` com snapshot imutavel e `rev` monotono, com as fatias `connection`, `gameflow`, `champ_select`, `features`, `builds`, `suggestions`, `advisor`, `health`.
- RF-08. Projetar a sessao de champ select numa fatia enxuta (secao 4.4); o payload cru da LCU nunca sai do daemon.

**Features**

- RF-09. Cada feature tem toggle proprio persistido no TOML do usuario. Padroes na secao 7.
- RF-10. Features `risk=automation` (`auto_accept`, `auto_ban`, `auto_lock`) so ligam com `ack_risk=true` na API, que grava data, versao do texto de aviso e a feature no SQLite. Sem ack: HTTP 409 `risk_ack_required`.
- RF-11. Bloquear features `risk=automation` quando a regiao detectada for KR (`blocked_reason="region_kr"`). Deteccao de regiao: **a verificar** (secao 11).
- RF-12. Import de runas: criar ou sobrescrever uma pagina propria (prefixo de nome `[draftsage]`), checar `canAddCustomPage` em `GET /lol-perks/v1/inventory`; sem espaco, sobrescrever com `PUT` a pagina propria; depois `PUT /lol-perks/v1/currentpage`. Nunca apagar paginas do usuario. Nota historica: paginas e item sets com o prefixo antigo `[lol-agent]` (nome anterior do projeto) tambem contam como proprios e sao renomeados para `[draftsage]` quando reutilizados.
- RF-13. Import de feiticos: `PATCH /lol-champ-select/v1/session/my-selection` com `{spell1Id, spell2Id}`, respeitando preferencia de ordem (Flash em D ou F) configuravel.
- RF-14. Import de item sets: `GET` dos sets do `summonerId`, mesclar por `uid` ou prefixo de titulo proprio, `PUT` da lista inteira. Nunca apagar sets do usuario.
- RF-15. Import automatico ao travar o campeao (toggle `auto_import`, ligado), idempotente por `champSelectId + championId + parte`. Import manual por `POST /v1/builds/apply` sempre disponivel.
- RF-16. Sugestoes de pick/ban: ate 3 campeoes com motivo visivel, calculadas pelo ranqueador deterministico (pool do usuario + counters) e opcionalmente refinadas pelo Claude. Sempre filtradas por pickable/bannable.
- RF-17. Hover: `POST /v1/actions/hover` faz `PATCH /lol-champ-select/v1/session/actions/{id}` com `{championId}` sem `completed`. Hover nunca vira lock.
- RF-18. Auto-accept (desligado por padrao): ao receber ready-check `InProgress` com `playerResponse: "None"`, aguardar um atraso sorteado (uniforme) entre `min_delay_ms` e `min(max_delay_ms, 12000 - timer*1000 - safety_margin_ms)` e `POST /lol-matchmaking/v1/ready-check/accept`; `timer` e o campo do evento (segundos ja passados de um ready-check de ~12 s), entao o aceite nunca passa do limite. Antes de enviar, confere que o ready-check ainda esta pendente (o jogador pode ter aceito). Revisao 2026-12-22 (teste ao vivo): o ready-check real nao chegou ao pipeline; correcoes: (a) ao entrar nas fases `ReadyCheck` e `ChampSelect` o conector rele o recurso por GET (`lcu.phase_fetch`) e repassa como evento, entao a automacao nao depende so do evento WAMP do recurso; (b) `lcu.event` deixou de coalescer ("ultimo vence" apagava estados intermediarios do ready-check se as features atrasassem); (c) cada decisao gera log (`auto_accept.ready_check`, `auto_accept.scheduled`, `auto_accept.skipped`, `pick_ban_auto.*`, `lcu.phase`). Replay: `tests/fake_lcu/replay.py` toca gravacoes reais no FakeLcu; cenario anonimizado em `tests/scenarios/real_queue_ready_check.jsonl`.
- RF-19. Auto-ban e auto-lock (desligados por padrao): agir so na action do `localPlayerCellId` com `isInProgress=true`, campeao pickable/bannable e nao travado por outro, perto do fim do prazo (`timer.adjustedTimeLeftInPhase` menos margem configuravel), com `PATCH .../actions/{id}` `{championId, completed:true}`. Nunca usar `POST .../complete`.
- RF-18b. Aceite de convites de amigos marcados (AJ-26, desligado por padrao, automacao com ack e bloqueio KR): o daemon assina `/lol-lobby/v2/received-invitations` (lista inteira em cada `Update`) e reavalia ao entrar em `None`/`Lobby` (o convite pode chegar no fim de partida e continuar pendente). Aceita so convite `Pending` com `canAcceptInvitation`, de puuid em `features.auto_accept_invites_opts.friends`, fila em `allowed_queues` (vazio = qualquer), apos atraso sorteado entre `min_delay_ms` e `max_delay_ms`; no aceite confere de novo fase e convite e, sem `allow_leave_party`, recusa se `/lol-lobby/v2/lobby` tiver outras pessoas. Um `invitationId` nunca e aceito duas vezes (a lista oscila no aceite). Decisao na fatia `invites` (`last`: outcome `scheduled`, `waiting`, `skipped`, `accepted` ou `rejected`, motivo, fase, atraso) e `toast`. Amigos: `GET /v1/invites/friends` (le `/lol-chat/v1/friends`) e `PUT /v1/invites/friends/{puuid}` `{auto_accept}`.
- RF-20. Todo efeito na LCU passa pelo pipeline `Proposal -> Validator -> Executor` e gera evento `action.executed` ou `action.rejected` com motivo.

**Builds**

- RF-21. `BuildProvider.get_build(champ_id, position, tier, patch, vs_champ_id=None) -> BuildModel` normalizado, cadeia OP.GG MCP -> Lolalytics -> Mobalytics; u.gg implementado atras de toggle desligado ou nao implementado na v1 (ADR-09).
- RF-22. Circuit breaker por fonte; falha de validacao Pydantic abre o breaker.
- RF-23. Cache LRU em memoria + SQLite com TTL por `(fonte, patch, campeao, posicao, tier, adversario)`; pre-busca ao entrar em `ChampSelect`.
- RF-24. Dados estaticos por patch (versao via `https://ddragon.leagueoflegends.com/api/versions.json`; perkstyles, campeoes, feiticos e itens via CommunityDragon/DDragon), mapeamento de ids e slugs.
- RF-25. Marcar amostra pequena e cair para o patch anterior quando o atual tiver amostra abaixo do minimo configurado.

**Claude**

- RF-26. Advisor com `AsyncAnthropic`, `messages.parse` e modelo Pydantic de saida; prompt so com resumos numericos; deadline derivado do timer; teto de gasto diario; tratamento de `refusal` e erros tipados; fallback deterministico em qualquer falha.
- RF-27. `POST /v1/advisor/ask` aceita pergunta livre opcional e devolve explicacao + proposta; a proposta segue o pipeline de validacao.
- RF-28. Chave da Anthropic lida do Windows Credential Manager (keyring) ou de `ANTHROPIC_API_KEY`; definida pelo painel via `PUT /v1/secrets/anthropic` (gravada so no keyring, nunca devolvida).

**API local**

- RF-29. FastAPI em `127.0.0.1`, prefixo `/v1`, REST + um WebSocket `/v1/events` (secao 4).
- RF-30. `GET /v1/health` sem autenticacao, demais rotas com Bearer.
- RF-31. Gravar `%LOCALAPPDATA%\draftsage\bridge.json` e, no modo Pengu, a copia na pasta do plugin (secao 4.6; 00-visao-geral C-07 e C-09).

**Operacao**

- RF-32. Instancia unica (mutex nomeado do Windows `Local\draftsage-daemon`; fallback lock de arquivo). Segunda instancia sinaliza a primeira (mostrar tray) e sai com codigo 0 (00-visao-geral C-22).
- RF-33. Modo ocioso (`--idle`): sobe API e descoberta, sem uso de CPU relevante enquanto o client esta fechado.
- RF-34. Kill switch global `read_only` (config): bloqueia toda escrita na LCU no `PolicyGuard`, acionavel pela API.
- RF-35. CLI `draftsage record` grava sessao real (REST snapshots + eventos WAMP) redigida como fixture JSONL.
- RF-36. `GET /v1/diagnostics` e `draftsage diag --out <zip>` (comando unico com a etapa 4, 00-visao-geral secao 7) com pacote redigido (logs, config sem segredos, metricas, versoes).
- RF-37. Migracoes de config (`schema_version` no TOML) e de SQLite (`PRAGMA user_version`) aplicadas no start.

### 2.2 Requisitos nao funcionais

- RNF-01. Um processo, um event loop asyncio, sem threads proprias (so `asyncio.to_thread` para sqlite3/keyring/psutil/arquivo). Excecao: a thread da tray da etapa 4, que fala com o loop por `call_soon_threadsafe`.
- RNF-02. Latencia: evento WAMP de champ select refletido em `state.patch` no WS do painel em ate 250 ms p95 (debounce de 100 ms incluso), medido com FakeLcu.
- RNF-03. Sugestao deterministica disponivel em ate 500 ms apos entrar em champ select com cache quente; resposta do Claude limitada por deadline (padrao 8 s, nunca mais que `adjustedTimeLeftInPhase - 5 s`).
- RNF-04. Memoria residente ociosa abaixo de 150 MB; CPU ociosa abaixo de 1% medio (meta, medir no binario PyInstaller).
- RNF-05. Start do binario ate a API responder `GET /v1/health` em ate 3 s (meta, medir).
- RNF-06. Falha isolada: excecao em uma feature, provider ou no advisor nao derruba conector nem API (reinicio com backoff pelo supervisor).
- RNF-07. Nenhuma escrita na LCU com todos os toggles desligados (garantido por teste de cenario).
- RNF-08. Segredos nunca em log, nem em traceback, nem no pacote de diagnostico.
- RNF-09. Bind somente em `127.0.0.1`; nunca `0.0.0.0`.
- RNF-10. Retry automatico so em GET idempotente; nunca em POST/PATCH/PUT/DELETE da LCU.
- RNF-11. Limite de 1 request a cada 50 ms na LCU.
- RNF-12. Compatibilidade: Windows 11 x64, Python 3.13 (ADR-11), PyInstaller 6.22.3 onedir.
- RNF-13. Qualidade: ruff e mypy sem erros, cobertura de linha >= 80% em `core/`, `lcu/gateway.py`, `features/actions.py`, `rules/` (meta), CI em `windows-latest`.
- RNF-14. Contratos versionados: `api_version` semver; mudanca incompativel exige `/v2` ou bump major.
- RNF-15. Logs em portugues para mensagens ao usuario; chaves de log e codigos de erro em ingles estavel.
- RNF-16. Rodar como usuario comum (sem admin).

---

## 3. Arquitetura

### 3.1 Visao geral

Monolito modular assincrono (opcao B do relatorio de arquitetura): nucleo de dominio independente do transporte, supervisor de servicos, event bus tipado em processo, store de estado versionado e FastAPI como adaptador de entrada.

```
                         +-----------------------------------------------+
  LeagueClientUx.exe     |                 draftsage daemon              |
  (LCU)                  |                (1 processo, 1 loop)           |
  +---------+  REST      |  +-----------+     +-------------------------+ |
  | lockfile|<---------->|  | lcu/      |     | core/                   | |
  | :port   |  WAMP wss  |  | discovery |---->| Supervisor (TaskGroup)  | |
  | riot pem|<---------->|  | http      |     |   reinicio + backoff    | |
  +---------+            |  | wamp      |     |                         | |
                         |  | gateway+  |<-+  | EventBus (filas limit.) | |
                         |  | Policy    |  |  | StateStore (rev, snap)  | |
                         |  | Guard     |  |  +-----------+-------------+ |
                         |  +-----+-----+  |              |               |
                         |        | eventos|              | eventos       |
                         |        v        |              v               |
                         |  +------------------------------------------+  |
                         |  | features/  Registry (toggles, ack, KR)    |  |
                         |  |  auto_accept  pick_ban_suggest  runes ... |  |
                         |  |        | Proposal                         |  |
                         |  |        v                                  |  |
                         |  |  Validator --> Executor --(LcuGateway)----+  |
                         |  +----^-------------------^------------------+  |
                         |       |                   |                     |
                         |  +----+------+     +------+------+              |
  OP.GG MCP, Lolalytics, |  | builds/   |     | llm/        |  Anthropic   |
  Mobalytics, DDragon,   |<-| chain     |     | advisor     |------------->| API
  CommunityDragon  <-----|  | cache     |     | rules/ranker|              |
                         |  +-----------+     +-------------+              |
                         |                                                 |
                         |  storage/ SQLite (cache, auditoria, uso, acks)  |
                         |  config/  TOML + keyring    obs/ logs, metricas |
                         |                                                 |
                         |  api/ FastAPI 127.0.0.1:/v1  (REST + WS events) |
                         +----------------------^--------------------------+
                                                | Bearer token
                                   +------------+-------------+
                                   | Painel (etapa 2)          |
                                   | Pengu plugin ou injetor   |
                                   +---------------------------+
```

### 3.2 Componentes e responsabilidades

| Componente | Responsabilidade |
|---|---|
| `__main__.py` | CLI, parse de flags, bootstrap de logging, instancia unica, `asyncio.run(main())` |
| `core/supervisor.py` | `asyncio.TaskGroup`; cada servico roda num laco de reinicio isolado com backoff exponencial + jitter; shutdown gracioso por `POST /v1/shutdown`, evento nomeado `Local\draftsage-shutdown` ou Ctrl+C |
| `core/bus.py` | Pub/sub tipado; fila limitada por assinante; coalescencia "ultimo vence" para topicos de estado; topicos de comando/auditoria sem descarte |
| `core/state.py` | Reducers puros `(snapshot, evento) -> snapshot`, `rev` monotono, emissao de `state.patch` com a fatia alterada |
| `core/clock.py` | `Clock` real e fake (timers, deadlines, testes) |
| `core/instance.py` | Mutex nomeado, `bridge.json` (00-visao-geral C-07) |
| `config/` | pydantic-settings (TOML padrao + usuario + env `DRAFTSAGE_`), escrita atomica, migracoes; `secrets.py` com keyring |
| `lcu/discovery.py` | psutil + lockfile + argv + `RiotClientInstalls.json` |
| `lcu/http.py` | `LcuHttp` sobre `httpx2.AsyncClient`, TLS `riotgames.pem`, Basic auth, rate limit 50 ms, retry so em GET |
| `lcu/wamp.py` | Cliente WAMP 1.0 atras da interface `LcuEvents` (ADR-04) |
| `lcu/gateway.py` | `LcuGateway` (unico caminho de escrita) + `PolicyGuard` |
| `lcu/projections.py` | Payload LCU -> fatias do estado |
| `lcu/models/` | Modelos Pydantic gerados do `swagger.json` do hasagi-types, so dos endpoints usados |
| `features/` | Protocolo `Feature`, `Registry`, `actions.py` (Proposal, Validator, Executor, idempotencia, auditoria) e cada feature |
| `builds/` | `BuildProvider`, adaptadores por fonte, `chain.py` (breaker + merger), `static_data.py`, `cache.py` |
| `llm/` | `advisor.py`, `prompts.py`, `schemas.py`, controle de gasto |
| `rules/ranker.py` | Ranqueador deterministico (fallback e validador de sanidade) |
| `storage/db.py` | SQLite WAL, migracoes, acesso via `asyncio.to_thread` |
| `api/` | App FastAPI, rotas, WS, seguranca |
| `obs/` | structlog, redacao, metricas em memoria, watchdog de atraso do loop |
| `contracts/` | Exportacao de `openapi.json` e `events.schema.json` |

### 3.3 Fluxo de dados

**Conexao.** `discovery` encontra lockfile -> `Supervisor` cria `LcuSession(port, password)` -> `LcuHttp` faz GETs de ressincronizacao -> publica `lcu.connection{state:"connected"}` e eventos sinteticos de estado -> `LcuEvents` abre WAMP e assina topicos -> cada opcode 8 vira evento tipado no bus. Fechamento do WAMP ou erro de conexao REST -> `lcu.connection{state:"waiting_client"}` -> volta a descoberta (a porta e a senha mudam por launch, entao nunca se reconecta na URI antiga).

**Champ select (caminho principal).**

```
WAMP [8, champ-select session] -> bus lcu.champselect (coalescido 100 ms)
  -> StateStore.reduce -> state.patch{champ_select} -> WS painel
  -> features (inscritas):
       pick_ban_suggest -> rules.ranker (+ llm.advisor opcional) -> suggestion.updated
       runes/spells/item_sets (se campeao travado e auto_import) -> builds.chain -> Proposal
       pick_ban_auto (se ligado e ack) -> Proposal
  -> Validator (toggle, fase, minha action, pickable/bannable, timer, idempotencia, read_only)
       ok  -> Executor -> LcuGateway -> PolicyGuard -> LcuHttp -> action.executed
       nao -> action.rejected{reason}
```

**Comando do painel.** `POST /v1/actions/hover` -> cria `Proposal(origin="user")` -> mesmo `Validator`/`Executor` -> resposta HTTP com resultado + evento WS.

### 3.4 Modelo de concorrencia

- `main()` abre `asyncio.TaskGroup` com o `Supervisor`, que inicia os servicos: `lcu`, `features`, `builds_prefetch`, `advisor` (lazy), `api` (uvicorn), `metrics_watchdog`.
- Cada servico implementa `async def run(ctx) -> None`. O supervisor envolve em `while not stopping: try: await svc.run(ctx) except Exception: log; await backoff()`. Excecao num servico nunca cancela o grupo.
- uvicorn roda via `uvicorn.Server(config).serve()` no mesmo loop. Como `serve()` instala handlers de sinal e re-emite o sinal ao terminar, o shutdown programatico usa `server.should_exit = True` e o supervisor cancela os demais servicos explicitamente; o binario PyInstaller nao tem console, entao o caminho normal de parada e `POST /v1/shutdown` ou o evento nomeado.
- Deadlines com `asyncio.timeout()`. Chamadas sincronas (sqlite3, keyring, psutil, IO de arquivo) com `asyncio.to_thread`.
- Watchdog mede atraso do loop a cada 1 s e publica em `daemon.health` se passar de 200 ms.

### 3.5 Decisoes (ADR curtas)

**ADR-01. Monolito modular asyncio com nucleo hexagonal.**
Decisao: opcao B. Alternativas rejeitadas: A (FastAPI no centro, lifespan dono de tudo) porque acopla dominio ao servidor web, nao isola falhas e dificulta trocar o transporte do painel; C (multiprocesso) porque a carga e I/O-bound, aumenta IPC, executaveis para o antivirus analisar e exige `freeze_support` no PyInstaller.

**ADR-02. Conector LCU proprio, sem lcu-driver.**
Decisao: conector proprio (lockfile/psutil, Basic, TLS, WAMP opcodes 5/6/8). Rejeitado: lcu-driver 3.0.2 (parado desde 2024-11, issues #42/#44/#45, traz aiohttp e loop proprio). Contingencia: se o conector atrasar, lcu-driver entra temporariamente atras da interface `LcuClient`/`LcuEvents`.

**ADR-03. Uma stack HTTP: httpx2.**
Decisao: `httpx2` 2.18.1 (import `httpx2`) para LCU REST, providers e testes. O `anthropic` 2.24.0 exige `httpx2<3,>=2.0.0` e o `mcp` 2.4.0 exige `httpx2>=2.10.0` (conferido no PyPI). Rejeitado: `httpx` 0.29.0 (pacote diferente, import `httpx`; misturar duplica stack e quebra mocks); aiohttp (segunda stack).

**ADR-04. Cliente WAMP: websockets 17.4 como primario (revisado em 2026-12-22), httpx2[ws] fora.**
Decisao original: httpx2[ws] primario e websockets 17.4 como plano B atras de `LcuEvents`. Revisao: o spike V-06 (`spikes/lcu_write.py`) e a T-06/T-08 provaram ao vivo que `websockets.asyncio.client.connect` funciona contra a LCU (subprotocolo `wamp`, Basic no header `Authorization`, `ssl` com o contexto do `riotgames.pem`, `[5,"OnJsonApiEvent"]` e opcode 8); httpx2[ws] nao foi testado e nao entra. Implementacao: `lcu/wamp.py` (`WampClient`), com `proxy=None`, `compression=None`, `max_size=lcu.wamp_max_message_bytes` (8 MiB; maior evento real medido 143.506 bytes em `/lol-champ-select/v1/all-grid-champions`) e `ping_interval=ping_timeout=lcu.wamp_keepalive_s`. Keepalive verificado: a LCU responde ping (20 s de escuta com ping a cada 2 s sem queda, `tests/live`). A reconexao automatica do websockets nao e usada (porta muda por launch); quem reconecta e o servico `lcu` (`lcu/connector.py`). Consequencia nos testes: o FakeLcu sobe num uvicorn real em `127.0.0.1` com porta efemera (protocolo `http` no lockfile), em vez de `ASGIWebSocketTransport`.

**ADR-05. TLS da LCU com `riotgames.pem` como unica raiz.**
`ssl.create_default_context(cafile=riotgames.pem)`, `check_hostname=False` (certificado folha emitido para `rclient`, nao para `127.0.0.1`), `verify_mode=CERT_REQUIRED` e `verify_flags &= ~ssl.VERIFY_X509_STRICT`. Rejeitado: `verify=False` (MITM local). O `riotgames.pem` e empacotado em `lcu/riotgames.pem` (fechado em 2026-12-22, Q-15): copia de `Leastrio/Shaco` (MIT, `src/riotgames.pem`, commit `82e5937`), identica byte a byte (SHA-256 `0206a897...b1c7`, LF) as de `AlsoSylv/Irelia` (MIT) e `RiotGames/leaguedirector` e, normalizando CRLF, a de `static.developer.riotgames.com/docs/lol/riotgames.pem`; raiz "LoL Game Engineering Certificate Authority", valida ate 2043. Conferido ao vivo: valida o certificado servido pela LCU (TLS 1.3, folha `CN=rclient`). O Python 3.13 liga `VERIFY_X509_STRICT` no contexto padrao e recusa essa raiz ("Missing Authority Key Identifier"); desligar so essa flag mantem a cadeia validada contra o pem (o contexto padrao do sistema continua recusando, teste `live`).

**ADR-06. Pipeline unico Proposal -> Validator -> Executor.**
Features, painel e Claude nunca escrevem na LCU direto. Cumpre "Claude sugere, regra local valida e executa" e concentra idempotencia e auditoria. Rejeitado: cada feature chamar `LcuHttp` (regras espalhadas, dificil provar RNF-07).

**ADR-07. PolicyGuard com allowlist em codigo.**
A lista de escritas permitidas e codigo, documentada em `docs/endpoints-lcu.md`; mudanca exige PR. Rejeitado: allowlist em config (usuario ou atacante local poderia ampliar).

**ADR-08. Event bus proprio em processo.**
Fila limitada por assinante (padrao 256). Topicos de estado: coalescencia "ultimo vence" + debounce 100 ms, descarta o mais antigo e conta em metrica. Topicos de comando/auditoria (`action.*`, `config.changed`, `feature.changed`): nunca descartados; se a fila encher, o publicador aguarda (backpressure) com timeout de 1 s e loga erro. Rejeitado: lib externa de pub/sub (nenhuma necessidade alem de asyncio.Queue).

**ADR-09. Fontes de build.**
Ordem OP.GG MCP -> Lolalytics -> Mobalytics. OP.GG MCP via SDK `mcp` 2.4.0 como cliente local (Streamable HTTP em `https://mcp-api.op.gg/mcp`), porque os termos da OP.GG proibem scraping e o MCP e o canal oficial. Rejeitados: OP.GG JSON interno (termos); u.gg (403 Cloudflare fora do navegador, nao burlar): adaptador nao implementado na v1, apenas o toggle `ugg=false` reservado. Alternativa adiada: plugar o OP.GG MCP como `mcp_servers` do proprio Claude (beta), avaliada na Q-08.

**ADR-10. Claude como conselheiro, nunca decisor.**
`AsyncAnthropic` unico; `client.with_options(timeout=..., max_retries=1).messages.parse(model=cfg, output_format=Modelo, output_config={"effort": "low"}, ...)`; ler `parsed_output`; checar `stop_reason == "refusal"`. Sem `thinking` desligado, sem `budget_tokens`, sem prefill, sem `tool_choice` any/tool (400 no Opus 5.5 segundo a pesquisa). Modelo sempre da config (padrao `claude-opus-5-5`, ADR do `decisao-de-stack.md`), validado no start com `client.models.retrieve` (**a verificar** nome exato do metodo no SDK 2.24.0). Conflito: o relatorio de boas praticas indica que o SDK atual ja lista `claude-opus-5-6`; decisao: manter padrao `claude-opus-5-5` e registrar troca como Q-10. Tempo total de uma chamada pode chegar a `timeout x (max_retries+1)`; o deadline externo com `asyncio.timeout()` corta tudo.

**ADR-11. Python 3.13.**
Conflito: `decisao-de-stack.md` diz 3.12+; varios pacotes exigem >=3.11 (httpx2, mcp, fastapi, uvicorn, websockets, pydantic-settings, platformdirs, respx2); PyInstaller 6.22.3 exige `<3.16`. Decisao: fixar 3.13 em `.python-version` (dentro de todos os intervalos). Wheels Windows de `pydantic-core`, `psutil`, `wsproto`: **a verificar** na T-01 (`uv sync` limpo + build PyInstaller de fumaca). 3.12 fica como fallback.

**ADR-12. Servidor ASGI: uvicorn com `ws="wsproto"`.**
Como httpx2[ws] ja traz `wsproto` 1.3.2, o servidor usa o mesmo, evitando `websockets` no binario se ADR-04 se confirmar. Se ADR-04 cair para websockets, trocar para `ws="websockets"`. Revisado em 2026-12-22 (T-12): como o WAMP usa websockets 17.4 (ADR-04), a API usa `ws="websockets-sansio"` (conferido em `uvicorn/config.py` 0.58.0) e o socket e aberto pelo daemon (`bind_socket`, faixa 48410-48419) e passado a `Server.serve(sockets=...)`.

**ADR-13. Comandos so por REST; WS so push.**
Conflito: boas praticas sugerem request/response opcional no WS (`{id, method, params}`). Decisao: nao implementar na v1; um so caminho de comando facilita auth, idempotencia, OpenAPI e tipos gerados. Rejeitado tambem: comandos so via WS.

**ADR-14. Mocks HTTP nos testes: `httpx2.MockTransport` primeiro, `respx2` 2.0.0 opcional.**
Resolve a pendencia "respx/pytest-httpx com httpx2" do `decisao-de-stack.md`. Conferido no PyPI: `respx` 0.23.1 e `pytest-httpx` 0.36.2 dependem de `httpx`; `pytest-httpx2` 1.0.0 depende de `respx` (nao de httpx2), entao nao serve; `respx2` 2.0.0 depende de `httpx2`; `httpx2-respx` 1.2.2 e `httpx2-pytest` 2.0.0 tambem dependem de `httpx2`. Escolha unica: `respx2` (rotas declarativas para providers). Rejeitados: `httpx2-respx` e `httpx2-pytest` (redundantes; manter um so).

**ADR-15. Persistencia.**
Config em TOML (padrao embutido + arquivo do usuario) via pydantic-settings, escrita atomica (temp + `os.replace`). Segredo no Credential Manager via keyring. SQLite com stdlib `sqlite3` em WAL via `asyncio.to_thread` (rejeitado `aiosqlite` para reduzir dependencia; volume e pequeno). Rejeitado: JSON solto para cache (sem TTL/consulta).

**ADR-16. Token da API persistente com rotacao manual.**
Conflito: arquitetura fala em "geracao/rotacao", boas praticas em gravar no primeiro start. Decisao: `secrets.token_urlsafe(32)` gerado no primeiro start, gravado em `%LOCALAPPDATA%\draftsage\token` (ACL padrao do perfil do usuario), reaproveitado nos starts seguintes para o painel nao perder pareamento; `draftsage rotate-token` e `POST /v1/token/rotate` geram novo e regravam `token` e `bridge.json`.

**ADR-17. Observabilidade local.**
structlog 26.1.0 com JSON em arquivo rotativo e console legivel em dev; redacao antes de qualquer renderer. OpenTelemetry nao incluido como dependencia direta (fastapi e anthropic ja trazem `opentelemetry-api`, no-op sem SDK). Rejeitado: telemetria remota.

---

## 4. Contratos com as outras etapas

### 4.1 Versionamento

- `api_version` semver, inicia em `1.0.0`. Prefixo de rota `/v1`. Mudanca incompativel: novo prefixo.
- Envelope WS com `v: 1`.
- Artefatos gerados no CI e versionados no repo:
  - `daemon/contracts/openapi.json` (FastAPI `app.openapi()`);
  - `daemon/contracts/events.schema.json` (Pydantic `TypeAdapter(WsEnvelope).json_schema()`).
- O painel gera tipos TS com `openapi-typescript` 7.13.0 e `json-schema-to-typescript` 16.0.0 (versoes vindas do relatorio de arquitetura; **a verificar** no npm pela etapa 2).

### 4.2 Descoberta e health (painel, injetor, instalador)

- Bind: `127.0.0.1` somente.
- Porta preferida provisoria `48410`, faixa de fallback `48410-48419` (**provisorio**, Q-03). Se todas ocupadas: sai com codigo 4.
- `GET /v1/health` (sem auth):

```json
{"name": "draftsage", "version": "0.1.0", "api_version": "1.0.0", "pid": 12345,
 "lcu": "connected", "started_at": "2026-12-21T18:00:00Z"}
```

  O painel varre a faixa ate achar `name == "draftsage"`.

- Descoberta: `%LOCALAPPDATA%\draftsage\bridge.json` (sobrescrito a cada start, removido no shutdown limpo), schema em 00-visao-geral C-07. Substitui o `runtime.json` das versoes anteriores desta spec e contem o token (C-08).

### 4.3 Autenticacao e seguranca do transporte

- REST: `Authorization: Bearer <token>`; comparacao com `hmac.compare_digest`. Falha: 401 `unauthorized`.
- WS: token na primeira mensagem `hello` (nao em query string, para nao ir a logs). Validacao de `Origin` antes do `accept()`; origem invalida ou token invalido: fecha com 1008.
- `TrustedHostMiddleware(allowed_hosts=["127.0.0.1", "localhost"])`.
- `CORSMiddleware(allow_origin_regex=<regex>, allow_headers=["Authorization","Content-Type"], allow_methods=["GET","POST","PUT","PATCH"])`. Regex provisorio: `^https://(127\.0\.0\.1|riot)(:\d+)?$` (00-visao-geral C-12; `https://plugins` saiu porque o `Origin` e o da pagina, nao o do modulo) (**a verificar**: origem real do painel no Pengu e no injetor, Q-01). Se o Chromium 108 do client exigir Private Network Access, responder `Access-Control-Allow-Private-Network: true` no preflight (**a verificar**, Q-01).

### 4.4 Modelo de estado (`GET /v1/state` e `welcome.state`)

```json
{
  "rev": 42,
  "connection": {"state": "connected", "since": "2026-12-21T18:00:05Z", "region": "BR", "patch": "16.24"},
  "gameflow": {"phase": "ChampSelect"},
  "champ_select": {
    "id": "a1b2c3",
    "queue_kind": "ranked_solo_duo",
    "local_cell_id": 2,
    "my_position": "middle",
    "my_action": {"id": 7, "type": "pick", "is_in_progress": true, "champion_id": 0},
    "timer": {"phase": "BAN_PICK", "adjusted_time_left_ms": 23000, "received_at": "2026-12-21T18:01:00.120Z"},
    "my_champion_id": 0,
    "ally_champion_ids": [157, 0, 0, 0],
    "enemy_champion_ids": [238, 0, 0, 0, 0],
    "banned_champion_ids": [555, 39],
    "pickable_ids_count": 160,
    "locked": false
  },
  "features": [{"id": "runes", "enabled": true}],
  "builds": {"current": null, "status": "idle"},
  "suggestions": {"for_action_id": 7, "items": [{"champion_id": 103, "score": 0.81, "reason": "counter de Yasuo com 53,1% em 4.210 partidas", "source": "ranker"}]},
  "advisor": {"status": "ready", "model": "claude-opus-5-5", "spend_today_usd": 0.12, "cap_usd": 1.0},
  "health": {"lcu": "ok", "providers": {"opgg_mcp": "closed", "lolalytics": "closed", "mobalytics": "open"}, "loop_lag_ms": 3}
}
```

Acrescimos definidos no 00-visao-geral secao 4: `advisor.key` (`configured|missing`) e, em `suggestions`, `action_type` (`pick|ban`) e `champ_select_id`; `items[].source` em `ranker|advisor`. `champ_select.ally_pick_intent_ids`: campeoes que os aliados declararam (`championPickIntent`), fora das sugestoes de ban e de pick (revisao do lote 1).

Modos de jogo (AJ-25, 00-visao-geral secao 5.1): fatia `mode` (`{mode, queue_id, game_mode, map_id}`, pela sessao do gameflow, topico `OnJsonApiEvent_lol-gameflow_v1_session`), `champ_select.mode`, `champ_select.queue_id`, `champ_select.partners` (Arena) e fatia `arena`. Fora do Rift `my_position` e a rota do matchup ficam nulos; ids de campeao <= 0 viram 0. `builds.current` ganha `mode` (`rift|aram`) e `position` nulo no ARAM. `GET /v1/builds` e `POST /v1/builds/apply` aceitam `mode` (`rift|aram`; sem ele, o modo da champ select atual); Arena e `outro` respondem 409 `unsupported_mode`.

Regras: nada de nomes, `puuid`, `summonerId` ou `gameName` no estado; em `queue_kind == "ranked_solo_duo"` o daemon nao le nomes da sessao. `connection.state` em `waiting_client | connecting | connected`. `phase` e o valor cru do gameflow (`None`, `Lobby`, `Matchmaking`, `ReadyCheck`, `ChampSelect`, `InProgress`, `Reconnect`, `EndOfGame` etc.).

### 4.5 REST `/v1` (todas com Bearer, exceto health)

| Metodo e rota | Corpo | Resposta | Erros |
|---|---|---|---|
| `GET /v1/health` | - | 4.2 | - |
| `GET /v1/state` | - | estado 4.4 | - |
| `GET /v1/config` | - | config efetiva sem segredos | - |
| `PATCH /v1/config` | merge parcial (JSON) | config efetiva | 422 `validation_error` |
| `GET /v1/features` | - | `[{id, enabled, default_enabled, risk, requires, blocked_reason, ack}]` | - |
| `PUT /v1/features/{id}` | `{enabled, ack_risk?, ack_text_version?}` | feature | 409 `risk_ack_required`, 423 `feature_blocked` (KR), 404 |
| `GET /v1/builds?champion_id&position&vs&tier` | - | `BuildResponse` | 503 `provider_unavailable` |
| `POST /v1/builds/apply` | `{champion_id, position, parts: ["runes","spells","items"], vs?}` | `{results: [{part, status, reason?}]}` | 409 `lcu_disconnected`, 403 `policy_blocked` |
| `POST /v1/actions/hover` | `{champion_id, action_id?, champ_select_id?}` (ids opcionais: se nao baterem com a sessao atual, `not_my_turn`) | `{status, action_id}` | `not_my_turn`, `champion_not_pickable`, `policy_blocked` |
| `POST /v1/suggestions/refresh` | - | `{suggestions}` | `lcu_disconnected` |
| `POST /v1/advisor/ask` | `{question?}` | `{explanation, proposal?, model, latency_ms, fallback_used}` | 503 `advisor_unavailable` |
| `PUT /v1/secrets/anthropic` | `{api_key}` | `{stored: true}` | 422 |
| `DELETE /v1/secrets/anthropic` | - | `{stored: false}` | - |
| `POST /v1/readonly` | `{enabled}` | `{read_only}` | - |
| `POST /v1/token/rotate` | - | `{rotated: true}` (novo token so no `bridge.json`, nao na resposta) | - |
| `GET /v1/diagnostics` | - | metricas, versoes, supervisor, breakers | - |
| `POST /v1/shutdown` | `{reason?}` | 202 | - |
| `GET /v1/system`, `POST /v1/system/activate`, `/deactivate`, `/update/check`, `/update/apply` | payload definido na spec 04 4.4 | idem | 409 `client_open` |

Tabela consolidada com as rotas da etapa 4: 00-visao-geral secao 3.

Erro padrao:

```json
{"error": {"code": "not_my_turn", "message": "Nao e a sua vez de escolher.", "details": {"action_id": 7}}}
```

Codigos estaveis: `unauthorized`, `validation_error`, `lcu_disconnected`, `client_open` (etapa 4), `policy_blocked`, `risk_ack_required`, `feature_disabled`, `feature_blocked`, `not_my_turn`, `champion_not_pickable`, `champion_not_bannable`, `already_locked`, `provider_unavailable`, `advisor_unavailable`, `spend_cap_reached`, `read_only`, `internal`.

`BuildModel` normalizado:

```json
{
  "champion_id": 103, "position": "middle", "patch": "16.24", "tier": "emerald_plus", "vs_champion_id": 157,
  "runes": {"primary_style_id": 8100, "sub_style_id": 8300, "perk_ids": [8112, 8139, 8138, 8135, 8345, 8347, 5008, 5008, 5001]},
  "spells": [4, 14],
  "items": {"start": [1056, 2003], "core": [6655, 3020, 4645], "situational": [3157, 3089]},
  "skill_order": ["Q","W","E","Q","Q","R","Q","W","Q","W","R","W","W","E","E"],
  "stats": {"games": 4210, "win_rate": 0.531, "pick_rate": 0.084},
  "source": "opgg_mcp", "low_sample": false, "fetched_at": "2026-12-21T17:55:00Z"
}
```

(ids do exemplo sao ilustrativos; os reais vem de CommunityDragon.)

### 4.6 Entrega do token ao painel (bootstrap)

Decidido em 00-visao-geral C-07 a C-09 (substitui o `bootstrap.json` desta spec):

- Modo injetor: o core le `%LOCALAPPDATA%\draftsage\bridge.json` e entrega `{baseUrl, token}` ao painel por `window.__draftsageHost.getBridgeConfig()`.
- Modo Pengu: o daemon grava copia do `bridge.json` em `<pasta de plugins do Pengu>\draftsage\bridge.json` (sem namespace `@autor`) enquanto `[system].mode == "pengu"`; o painel le com `fetch` relativo a `import.meta.url` e cache-busting. Caminho da pasta de plugins configuravel (`panel.pengu_plugins_dir`); descoberta automatica: **a verificar** (Q-02).
- O token fica legivel no perfil do usuario (mesma fronteira de confianca do lockfile da LCU). Aceitacao formal: Q-02.

### 4.7 WebSocket `/v1/events`

Sequencia:

```
cliente -> {"type":"hello","token":"...","client":"panel","client_version":"0.1.0","api_version":"1.0.0"}
servidor -> {"type":"welcome","api_version":"1.0.0","rev":42,"seq":0,"state":{...estado 4.4...}}
servidor -> {"v":1,"type":"state.patch","seq":1,"rev":43,"ts":"2026-12-21T18:01:00.220Z","data":{"slice":"champ_select","value":{...}}}
servidor -> {"v":1,"type":"suggestion.updated","seq":2,"rev":44,"ts":"...","data":{...}}
servidor -> {"v":1,"type":"ping","seq":3,"rev":44,"ts":"..."}     (a cada 20 s)
cliente  -> {"type":"pong"}
```

- `hello` deve chegar em ate 5 s; senao fecha 1008. `api_version` com major diferente: fecha 4000 `incompatible_api`.
- Tipos de envelope: `state.patch`, `suggestion.updated`, `action.executed`, `action.rejected`, `advisor.result`, `config.changed`, `toast`, `daemon.health`, `system.changed`, `system.activation`, `ping` (lista canonica e mapeamento da proposta da spec 02 em 00-visao-geral secao 4).
- `seq` por conexao, comeca em 1, sem buracos; `rev` e global do store. Gap em `seq` ou `rev` menor que o local: o painel faz `GET /v1/state`.
- Fila por cliente limitada (128); estouro: o servidor fecha com 1013 e o painel reconecta e refaz snapshot.
- `action.rejected.data`: `{proposal_id, kind, reason_code, message}`; `toast.data`: `{level: "info|warn|error", message}`.

### 4.8 Contrato com o injetor (etapa 3)

- O daemon nao depende do injetor.
- Insumos esperados da etapa 3: origem real da pagina do painel (para o regex de CORS) e leitura do `bridge.json` pelo core (00-visao-geral C-09).
- O daemon nao recebe `--riotclient-app-port`/`--riotclient-auth-token` capturados pelo injetor; usa a LCU so pelo lockfile.
- Opcional futuro: aviso de "client aberto" pelo injetor via `POST /v1/hints/client-started` (nao implementado na v1; o daemon detecta por psutil).

### 4.9 Contrato com o instalador (etapa 4)

- Binario: `{app}\daemon\draftsage.exe` (PyInstaller onedir, sem console) e `draftsage-cli.exe` (com console, mesma base) para comandos de diagnostico (00-visao-geral C-01).
- Flags de `run`: `--idle`, `--data-dir <path>`, `--log-level debug|info|warning`, `--port <n>`.
- Codigos de saida: tabela unificada com a etapa 4 em 00-visao-geral secao 7 (config invalida = 3, outra instancia = 0 com sinalizacao, porta = 4, migracao = 5).

- Parada antes de atualizar/desinstalar: `POST /v1/shutdown` autenticado (token lido do arquivo) ou sinalizar o evento nomeado `Local\draftsage-shutdown`; aguardar o fim do `pid` do `bridge.json` por ate 10 s.
- Caminhos: raiz `platformdirs.user_data_dir("draftsage", appauthor=False)` (esperado `%LOCALAPPDATA%\draftsage`; **a verificar** na T-01) com subpastas fixas, sem `user_log_dir` (00-visao-geral C-03):
  - `config.toml`, `bridge.json`, `token`, `state.db`, `static\<patch>\*.json`;
  - logs: `logs\daemon.log*`.
- Credencial no Credential Manager: servico `draftsage`, usuario `anthropic_api_key`. Remocao: `draftsage-cli secrets clear`.
- O instalador nunca edita o TOML: usa `PATCH /v1/config` ou `draftsage-cli config set <chave> <valor>`.
- `config.default.toml` embutido no binario; migracoes no start (RF-37).

### 4.10 Formato de fixtures (`draftsage record`)

JSON Lines, uma linha por item, tempos relativos em ms:

```json
{"t": 0, "kind": "rest", "method": "GET", "uri": "/lol-gameflow/v1/gameflow-phase", "status": 200, "body": "ChampSelect"}
{"t": 412, "kind": "wamp", "topic": "OnJsonApiEvent_lol-champ-select_v1_session", "eventType": "Update", "uri": "/lol-champ-select/v1/session", "data": {}}
```

Redacao obrigatoria antes de gravar: `puuid`, `summonerId`, `gameName`, `tagLine`, `name`, `displayName`, `accountId`, senha e porta.

### 4.11 Modo replay de dev (AJ-05)

`draftsage run --replay <pasta do cenario | .jsonl(.gz)> [--velocidade N] [--pausa-max-ms M] [--porta-fake P] [--pausar-em mm:ss] [--escritas arquivo]` sobe o FakeLcu (`draftsage.dev.fake_lcu`) no mesmo processo e liga o conector a ele por `ReplayWatch` no lugar da `Discovery`: lockfile e processos da LCU real nao sao lidos, entao nenhuma requisicao chega a conta. O `ReplayPlayer` (`draftsage.dev.replay`) roda como servico `replay` do supervisor, toca `snapshot.json` + `lcu.jsonl` com as pausas longas encurtadas e grava cada escrita recebida em JSONL (padrao `logs/replay-<cenario>-escritas.jsonl`).

- `GET /v1/health`: `mode` (`normal` | `replay`) e `replay` (o mesmo objeto da fatia).
- Fatia `replay` do estado (None fora do modo): `active`, `scenario`, `status` (`waiting`, `playing`, `paused`, `finished`), `t_ms` (posicao no cenario original), `duration_ms`, `speed`, `max_gap_ms`, `events`, `events_total`, `writes`, `writes_file`. Publicada a cada evento tocado e a cada 1 s tocando.
- Controle (Bearer): `GET /v1/dev/replay`, `POST /v1/dev/replay/pause`, `/resume`, `/restart`, `/seek` `{t_ms}`. Fora do replay: 409 `replay_inactive`. Voltar no tempo reinicia (REST inicial, WAMP derrubado para o conector ressincronizar) e avanca sem esperar ate t.
- Scripts: `scripts/replay-visual.ps1` (para o daemon de dev, sobe o replay e recarrega a UX) e `scripts/replay-voltar.ps1`.

---

## 5. Stack e dependencias

Todas conferidas no PyPI em 2026-12-21.

### 5.1 Runtime

| Pacote | Versao | Uso | Link |
|---|---|---|---|
| Python | 3.13 (ADR-11) | runtime | https://www.python.org/ |
| httpx2[ws] | 2.18.1 (requires-python >=3.11; extra `ws` -> `wsproto>=1.2`) | LCU REST, WAMP, providers | https://pypi.org/project/httpx2/2.18.1/ |
| wsproto | 1.3.2 | transitiva do httpx2[ws] e uvicorn ws | https://pypi.org/project/wsproto/1.3.2/ |
| anthropic | 2.24.0 (requires `httpx2<3,>=2.0.0`) | Claude | https://pypi.org/project/anthropic/2.24.0/ |
| mcp | 2.4.0 (requires `httpx2>=2.10.0`) | cliente OP.GG MCP | https://pypi.org/project/mcp/2.4.0/ |
| fastapi | 0.168.4 | API local | https://pypi.org/project/fastapi/0.168.4/ |
| starlette | 1.11.2 (transitiva) | middlewares | https://pypi.org/project/starlette/1.11.2/ |
| uvicorn | 0.58.0 | servidor ASGI via `Server.serve()` | https://pypi.org/project/uvicorn/0.58.0/ |
| pydantic | 2.14.4 | modelos | https://pypi.org/project/pydantic/2.14.4/ |
| pydantic-settings | 2.16.4 | config TOML + env | https://pypi.org/project/pydantic-settings/2.16.4/ |
| psutil | 7.2.2 | descoberta do client | https://pypi.org/project/psutil/7.2.2/ |
| keyring | 25.7.0 | Credential Manager | https://pypi.org/project/keyring/25.7.0/ |
| platformdirs | 4.16.0 | pastas por usuario | https://pypi.org/project/platformdirs/4.16.0/ |
| tenacity | 9.2.1 | retry em GET de providers | https://pypi.org/project/tenacity/9.2.1/ |
| aiolimiter | 1.3.0 | rate limit por provider e LCU | https://pypi.org/project/aiolimiter/1.3.0/ |
| structlog | 26.1.0 | logs JSON com redacao | https://pypi.org/project/structlog/26.1.0/ |

`websockets` 17.4 (https://pypi.org/project/websockets/17.4/): cliente WAMP primario desde 2026-12-22 (ADR-04 revisada); o extra `ws` do httpx2 continua instalado (o pyproject nao mudou nesta fase), mas nao e usado pelo WAMP.

Nao usados (decidido): `httpx` 0.29.0, `aiohttp`, `lcu-driver`, `aiosqlite` 0.22.1 (ADR-15), `hishel` 2.1.0 (cache HTTP generico; o cache de builds e de dominio, por chave propria).

### 5.2 Desenvolvimento e testes

| Pacote | Versao | Uso | Link |
|---|---|---|---|
| uv | 0.14.0 (do `decisao-de-stack.md`) | projeto, lock | https://docs.astral.sh/uv/ |
| pytest | 9.2.0 | testes | https://pypi.org/project/pytest/9.2.0/ |
| pytest-asyncio | 1.5.0 | testes async (modo strict) | https://pypi.org/project/pytest-asyncio/1.5.0/ |
| pytest-timeout | 2.4.0 | deadlocks | https://pypi.org/project/pytest-timeout/2.4.0/ |
| pytest-cov | 7.1.0 (do `boas-praticas.md`) | cobertura | https://pypi.org/project/pytest-cov/ |
| respx2 | 2.0.0 (requires `httpx2`) | mocks HTTP de providers | https://pypi.org/project/respx2/2.0.0/ |
| asgi-lifespan | 2.1.0 (ultimo release 2023; so se algum teste precisar de lifespan) | lifespan com `httpx2.ASGITransport` | https://pypi.org/project/asgi-lifespan/2.1.0/ |
| ruff | 0.17.8 | lint/format | https://pypi.org/project/ruff/0.17.8/ |
| mypy | 2.5.0 | tipos | https://pypi.org/project/mypy/2.5.0/ |
| pyinstaller | 6.22.3 (requires-python `<3.16,>=3.8`) | onedir | https://pypi.org/project/pyinstaller/6.22.3/ |

Ferramentas de dev fora do binario: `hasagi-types` `swagger.json` (https://raw.githubusercontent.com/dysolix/hasagi-types/main/swagger.json), Needlework.Net, LeagueClientDebugger. Gerador Pydantic a partir do swagger: **a verificar** (ex.: datamodel-code-generator; versao nao conferida nesta rodada).

Observacoes:

- `httpx2` exige `truststore>=0.10` (0.10.5 no PyPI); a LCU usa contexto SSL proprio, entao o truststore so afeta chamadas externas.
- `fastapi` e `anthropic` puxam `opentelemetry-api`; checar hidden imports no PyInstaller (T-28).

---

## 6. Estrutura de pastas e arquivos

```
draftsage/
  docs/
    endpoints-lcu.md                 # allowlist publica de endpoints (gerada/validada contra o PolicyGuard)
    specs/01-daemon.md
  daemon/
    pyproject.toml
    uv.lock
    .python-version                  # 3.13
    config.default.toml
    draftsage.spec                   # PyInstaller onedir
    contracts/
      openapi.json
      events.schema.json
    src/draftsage/
      __init__.py                    # __version__, API_VERSION
      __main__.py                    # CLI: run, record, diag, print-token, rotate-token, config, secrets
      core/
        supervisor.py
        bus.py
        events.py                    # modelos Pydantic congelados dos eventos internos
        state.py
        reducers.py
        clock.py
        instance.py
      config/
        settings.py
        migrations.py
        secrets.py
      lcu/
        riotgames.pem
        discovery.py
        session.py                   # LcuSession (port, password, ssl_ctx, client)
        http.py
        wamp.py
        gateway.py
        policy.py                    # PolicyGuard + ALLOWLIST
        projections.py
        models/                      # gerados do swagger, so endpoints usados
      features/
        base.py
        registry.py
        actions.py
        auto_accept.py
        pick_ban_suggest.py
        pick_ban_auto.py
        runes.py
        spells.py
        item_sets.py
        auto_import.py
        advisor_feature.py
      builds/
        provider.py
        models.py                    # BuildModel
        opgg_mcp.py
        lolalytics.py
        mobalytics.py
        chain.py
        breaker.py
        static_data.py
        cache.py
      llm/
        advisor.py
        prompts.py
        schemas.py
        spend.py
      rules/
        ranker.py
        champion_pool.py
      storage/
        db.py
        migrations/001_init.sql
      api/
        app.py
        deps.py                      # auth Bearer, acesso ao nucleo
        errors.py
        security.py
        ws.py
        routes_health.py
        routes_state.py
        routes_config.py
        routes_features.py
        routes_builds.py
        routes_actions.py
        routes_advisor.py
        routes_admin.py              # diagnostics, shutdown, readonly, token, secrets
        bootstrap.py                 # grava bridge.json (e a copia do modo Pengu)
      obs/
        logging.py
        redact.py
        metrics.py
        watchdog.py
    tests/
      conftest.py
      unit/
      contract/
      integration/
      scenarios/                     # JSONL de cenarios
      fake_lcu/
        app.py                       # ASGI REST + WAMP
        scenario.py
        certs.py                     # lockfile e cert autoassinado para o job TLS
      fixtures/
        lcu/16.24/
        providers/opgg_mcp/16.24/
        providers/lolalytics/16.24/
        providers/mobalytics/16.24/
  scripts/
    build-daemon.ps1
    export-contracts.ps1
```

---

## 7. Configuracao, toggles e defaults

Toggles por modo de jogo (AJ-25): `[modes.rift]`, `[modes.aram]`, `[modes.arena]` e `[modes.outro]` aceitam os ids de funcao de `[features]` (padrao `true`); a funcao vale no modo se estiver ligada em `[features]`, na matriz de `core/modes.py` (00-visao-geral secao 5.1) e no toggle do modo.

Precedencia (maior primeiro): variaveis `DRAFTSAGE_*` (delimitador `__`), `config.toml` do usuario, `config.default.toml` embutido. O painel altera so o TOML do usuario via `PATCH /v1/config`.

```toml
schema_version = 1

[api]
host = "127.0.0.1"          # nao configuravel para outro valor; validador rejeita
port = 48410                # provisorio (Q-03)
port_range = 10

[lcu]
discovery_interval_s = 3
min_request_interval_ms = 50
wamp_max_message_bytes = 8388608
wamp_keepalive_s = 20       # 0 desliga (a verificar, ADR-04)
league_dir = ""             # vazio = auto (RiotClientInstalls.json)

[features]
read_only = false           # kill switch global de escritas
auto_import = true          # aplicar build ao travar campeao
runes = true
spells = true
item_sets = true
pick_ban_suggest = true
hover_on_click = true
advisor = false             # liga so com chave (Q-11)
auto_accept = false         # risk=automation, exige ack
auto_ban = false            # risk=automation, exige ack
auto_lock = false           # risk=automation, exige ack

[features.auto_accept_opts]
min_delay_ms = 1500         # atraso sorteado entre min e max (ms)
max_delay_ms = 4500
safety_margin_ms = 2000     # folga antes do fim do ready-check (~12 s)

[features.pick_ban_auto_opts]
ban_priority = []           # championIds em ordem
pick_priority = {}          # {"middle": [103, 7], ...}
act_before_end_ms = 5000

[features.spells_opts]
flash_on = "D"              # "D" ou "F"

[builds]
tier = "emerald_plus"
min_games = 200
cache_ttl_h = 12
timeout_s = 8
user_agent = "draftsage/<versao> (+uso pessoal)"

[builds.sources]
opgg_mcp = true
lolalytics = true
mobalytics = true
ugg = false                 # reservado, sem adaptador na v1

[advisor]
model = "claude-opus-5-5"   # Q-10
effort = "low"
timeout_s = 6
max_retries = 1
deadline_cap_s = 8
daily_cap_usd = 1.0         # Q-11
max_tokens = 1024

[panel]
pengu_plugins_dir = ""      # vazio = auto (a verificar, Q-02)

[logging]
level = "info"
retention_files = 5
max_file_mb = 5
```

Toggles e risco:

| Feature | Padrao | risk | requires | Aviso exibido ao ligar |
|---|---|---|---|---|
| runes, spells, item_sets, auto_import | ligado | low | - | - |
| pick_ban_suggest, hover_on_click | ligado | low | - | - |
| advisor | desligado | low | chave Anthropic | custo por uso |
| auto_accept | desligado | automation | ack | Texto citando a Usage Policy do Pengu ("Automation of any kind ... leads to ban") e "Taking actions on your behalf" da Riot |
| auto_ban, auto_lock | desligado | automation | ack | Mesmo aviso |

Migracao 2026-12-22 (sem trocar `schema_version`): `features.auto_accept_opts.delay_ms` (atraso fixo) vira `min_delay_ms = delay_ms` e `max_delay_ms = max(delay_ms, 4500)` ao ler o `config.toml` do usuario (`config/migrations.py`, `FIXUPS`); o arquivo e regravado sem a chave antiga. `max_delay_ms < min_delay_ms` e config invalida (422 no `PATCH /v1/config`). O painel edita min/max em segundos na linha "Aceitar partida" (spec 02).

Log em arquivo: `logs/daemon.log` usa `SafeRotatingFileHandler`; se a rotacao falhar porque outro processo esta com o arquivo aberto (monitor, editor), a linha vai para o arquivo atual e a rotacao fica para a proxima escrita, sem perder linhas.

O texto do aviso e versionado (`ack_text_version`, atual = 1); mudar o texto invalida acks antigos. Texto canonico: spec 02 secao 8.1 (00-visao-geral C-26).

---

## 8. Seguranca, riscos e politicas

### 8.1 PolicyGuard (guarda-corpo tecnico)

Allowlist de escrita (metodo, padrao de rota), todos **a verificar** ao vivo no patch atual (T-05/T-17):

| Metodo | Rota | Usado por | Condicao extra |
|---|---|---|---|
| POST | `/lol-matchmaking/v1/ready-check/accept` | auto_accept | feature ligada + ack; fase `ReadyCheck` |
| POST | `/lol-lobby/v2/received-invitations/{invitationId}/accept` (a verificar ao vivo: o POST do client nao aparece na gravacao; constante unica `INVITE_ACCEPT_PATH` em `lcu/policy.py`) | auto_accept_invites (AJ-26) | feature ligada + ack; fase `None` ou `Lobby`; unica excecao ao bloqueio de `/lol-lobby` |
| PATCH | `/lol-champ-select/v1/session/actions/{id}` | hover, auto_ban, auto_lock | `{championId}` sem `completed` para hover; `completed:true` so com auto_ban/auto_lock ligados |
| PATCH | `/lol-champ-select/v1/session/my-selection` | spells | fase `ChampSelect` |
| POST, PUT | `/lol-perks/v1/pages`, `/lol-perks/v1/pages/{id}` | runes | `PUT` so em pagina com prefixo `[draftsage]` |
| DELETE | `/lol-perks/v1/pages/{id}` | runes | so pagina com prefixo `[draftsage]` |
| PUT | `/lol-perks/v1/currentpage` | runes | - |
| PUT | `/lol-item-sets/v1/item-sets/{summonerId}/sets` | item_sets | corpo deve conter todos os sets do usuario lidos no GET anterior |

Bloqueios absolutos (nao configuraveis):

- qualquer escrita com gameflow `InProgress`, `Reconnect`, `GameStart` ou `WaitingForStats`;
- `POST /lol-matchmaking/v1/ready-check/decline`, `POST /lol-champ-select/v1/session/actions/{id}/complete`, rotas de quit/dodge de champ select (`/lol-lobby/v1/lobby/custom/cancel-champ-select`, `/lol-login/v1/session/invoke` e similares: lista negra por prefixo `lol-login`, `riotclient`, `process-control`);
- leitura de nomes de participantes quando `queue_kind == "ranked_solo_duo"` (a projecao ignora esses campos);
- `read_only = true` bloqueia tudo da allowlist.

O daemon so usa leituras dos namespaces `lol-gameflow`, `lol-matchmaking`, `lol-champ-select`, `lol-perks`, `lol-item-sets`, `lol-summoner` (current-summoner), `lol-chat` nao usado. Leitura de regiao: **a verificar** (Q-12).

### 8.2 Politicas da Riot e Vanguard

- A LCU nao e oficialmente suportada; registrar o app no Developer Portal descrevendo endpoints (`docs/endpoints-lcu.md`). Pendencia: conferir a pagina atual da politica.
- Politicas gerais proibem remover decisoes do jogador e "apps that dictate player decisions": sugestoes e hover sao o padrao; lock automatico so opt-in com aviso; o Claude nunca decide.
- "Taking actions on your behalf" (Riot's Stance) e "Automation of any kind" (policy do Pengu): por isso auto-accept/ban/lock desligados e com ack.
- Coreia: automacoes bloqueadas para KR.
- Vanguard: o daemon nao toca no processo do jogo nem em memoria; so LCU. Nao ha allow list para apps LCU segundo o FAQ da DevRel.

### 8.3 Fontes externas

- OP.GG: termos proibem scraping; usar so o MCP oficial. Limites e termos do MCP: **a verificar** (Q-08).
- Lolalytics, Mobalytics: endpoints internos sem API publica, termos nao lidos. Cache agressivo, rate limit baixo (1 req/s por fonte), User-Agent identificavel, uso pessoal.
- Ao Claude so resumos numericos, nunca paginas cruas (robots.txt declara `ai-train=no`; `ai-input` nao declarado).

### 8.4 Seguranca local

- API: `127.0.0.1`, token, Host, Origin, CORS restrito (4.3). Sem endpoint que exponha a senha da LCU ou a chave da Anthropic.
- TLS da LCU com `riotgames.pem`.
- Redacao em logs: `Authorization`, senha do lockfile, token, chave `sk-ant-*`, `puuid`, `summonerId`, `gameName`, `tagLine`; aplicada como processor do structlog e como filtro do logging stdlib (uvicorn, httpx2) antes de qualquer handler; tracebacks passam pelo mesmo filtro.
- Arquivos sensiveis (`token`, `bridge.json`) so no perfil do usuario.
- Sem execucao de codigo vindo do painel ou do Claude; a saida do Claude e dado validado por Pydantic.

### 8.5 Riscos

| Risco | Prob. | Impacto | Mitigacao |
|---|---|---|---|
| Endpoint LCU muda no patch | media | alto | camada `lcu/` isolada, fixtures por patch, contrato no CI, PolicyGuard falha fechado |
| Ban por automacao | baixa a media | alto | automacoes desligadas, ack, KR, sem reveal/dodge |
| Fonte de build quebra | alta | medio | cadeia + breaker + cache + ranqueador local |
| Claude lento/caro/recusa | media | baixo | deadline, effort low, teto de gasto, fallback |
| Pagina web local aciona o daemon | baixa | alto | token + Origin + Host + CORS |
| Antivirus marca o binario | media | medio | onedir, assinatura (etapa 4), sem multiprocessing |
| Payload WAMP excede limite | media | medio | 8 MiB, so topicos especificos, metrica de fechamento por `MESSAGE_TOO_BIG` |
| Escrita duplicada | baixa | alto | sem retry em escrita, chave de idempotencia |

---

## 9. Estrategia de testes e criterios de aceite

### 9.1 Camadas

1. **Unidade** (sem rede): reducers e projecoes, `Validator`, `PolicyGuard`, chave de idempotencia, merger de builds, breaker, ranqueador, montagem de prompt (prefixo estavel, ordem deterministica), redacao de logs, migracoes de config, parser de lockfile e argv.
2. **Contrato**: modelos Pydantic de LCU contra fixtures gravadas por patch; adaptadores de build contra fixtures salvas (`respx2` ou `httpx2.MockTransport`); `openapi.json` e `events.schema.json` regenerados e comparados no CI (diff falha o build).
3. **Integracao in-process**: `FakeLcu` (app ASGI com REST dos endpoints usados + endpoint WAMP) dirigido por cenarios JSONL; daemon inteiro com `httpx2.ASGIWebSocketTransport` apontado para o FakeLcu e a API testada pelo mesmo transporte; `Clock` fake.
4. **Integracao TLS** (job separado): FakeLcu como servidor real com certificado autoassinado e lockfile gerado, testando descoberta e SSL (o teste injeta o CA autoassinado no lugar do `riotgames.pem`).
5. **Claude**: `AdvisorClient` falso por injecao; testes `-m live` opcionais com chave real.
6. **Live manual**: roteiro com client real (T-05, T-17) e `draftsage record`.

Config pytest: `asyncio_mode = "strict"`, `timeout = 30`, marcadores `live`, `tls`.

### 9.2 Criterios de aceite (verificaveis)

- CA-01. Com client fechado, `draftsage run --idle` responde `GET /v1/health` em ate 3 s e `GET /v1/state` com `connection.state == "waiting_client"`.
- CA-02. Cenario FakeLcu "fila -> ready check -> champ select -> lock -> InProgress" com todos os toggles no padrao: zero escritas na allowlist exceto as de import (runes, spells, item_sets) apos o lock; zero `ready-check/accept`; zero `completed:true`.
- CA-03. Mesmo cenario com todos os toggles desligados (`read_only=false`): FakeLcu registra zero requests nao-GET.
- CA-04. `PUT /v1/features/auto_lock {enabled:true}` sem `ack_risk` retorna 409 `risk_ack_required`; com ack retorna 200 e grava linha em `risk_acks`.
- CA-05. Com regiao fake `KR`, ligar `auto_accept` retorna 423 `feature_blocked`.
- CA-06. Com gameflow `InProgress`, qualquer chamada ao `LcuGateway` de escrita levanta `PolicyBlocked` e gera `action.rejected{reason_code:"policy_blocked"}`.
- CA-07. `POST /v1/actions/hover` envia `PATCH` com corpo exatamente `{"championId": N}` (sem `completed`).
- CA-08. Proposta com campeao fora de `pickable-champion-ids` e rejeitada com `champion_not_pickable`.
- CA-09. Mesma `Proposal` recebida duas vezes (mesmo `champSelectId+actionId+tipo`) gera uma unica escrita.
- CA-10. Item set: apos import, o `PUT` contem todos os sets previamente existentes do usuario mais o set `[draftsage]`; reimport nao duplica.
- CA-11. Runas: sem espaco (`canAddCustomPage=false`) e sem pagina propria, nenhuma pagina do usuario e apagada; evento `action.rejected{reason_code:"no_rune_page_slot"}`.
- CA-12. Queda do WAMP no FakeLcu e troca de porta/senha: daemon volta a `connected` com a nova porta em ate 10 s e `rev` continua monotono; snapshot GET refaz o estado.
- CA-13. Provider OP.GG MCP retornando payload invalido abre o breaker e a build vem do Lolalytics; `GET /v1/diagnostics` mostra `opgg_mcp: open`.
- CA-14. Advisor falso que estoura o deadline: sugestao vem do ranqueador com `fallback_used: true` dentro do deadline + 200 ms.
- CA-15. Advisor falso com `stop_reason="refusal"`: fallback, sem excecao no log em nivel error.
- CA-16. Teto de gasto atingido: `POST /v1/advisor/ask` retorna `spend_cap_reached` e sugestoes continuam pelo ranqueador.
- CA-17. WS sem `hello` em 5 s fecha com 1008; token errado fecha com 1008; `Origin` fora do regex e rejeitado antes do `accept()`.
- CA-18. Requisicao com `Host: evil.example` retorna 400 (TrustedHost).
- CA-19. Varredura dos logs de todos os testes nao encontra senha do lockfile fake, token, `sk-ant-` nem `puuid` fake.
- CA-20. Segunda instancia sinaliza a primeira e sai com codigo 0 sem alterar `bridge.json`.
- CA-21. `POST /v1/shutdown` encerra o processo em ate 5 s com codigo 0 e remove `bridge.json`.
- CA-22. Evento WAMP de champ select de 2 MiB e recebido sem fechar a conexao.
- CA-23. `state.patch` chega ao cliente WS em ate 250 ms p95 apos o evento no FakeLcu (1.000 eventos).
- CA-24. ruff, mypy e pytest (sem `live`/`tls`) verdes em `windows-latest`; binario onedir sobe e passa CA-01 no runner.

---

## 10. Plano de implementacao

Estimativas em dias de uma pessoa (d). Cada tarefa termina com teste ou verificacao.

| # | Tarefa | Depende | Estim. | Entrega |
|---|---|---|---|---|
| T-01 | Esqueleto: `uv init --app`, Python 3.13, deps da secao 5, ruff/mypy/pytest, CI `windows-latest`, build PyInstaller de fumaca (hello) e conferencia de caminhos platformdirs | - | 1 d | CI verde, ADR-11 confirmada |
| T-02 | `obs/`: structlog, redacao, arquivo rotativo, testes de redacao | T-01 | 0,5 d | CA-19 parcial |
| T-03 | `config/`: settings TOML+env, escrita atomica, `schema_version`, keyring | T-01 | 1 d | testes de precedencia e migracao |
| T-04 | `core/`: clock, bus (filas, coalescencia, backpressure), state store, supervisor com backoff | T-01 | 2 d | testes unitarios do bus e supervisor |
| T-05 | Verificacao ao vivo de leitura: lockfile, cert `riotgames.pem`, GETs do escopo, tamanho real dos payloads | T-01 | 0,5 d | notas em `docs/endpoints-lcu.md` |
| T-06 | Spike WAMP: httpx2[ws] vs websockets 17.4 contra client real (subprotocolo, keepalive, 8 MiB) | T-05 | 0,5 d | ADR-04 fechada |
| T-07 | `lcu/discovery.py`, `session.py`, `http.py` (TLS, Basic, rate limit, retry GET) | T-04, T-05 | 1,5 d | testes com MockTransport |
| T-08 | `lcu/wamp.py` + maquina de estados + ressincronizacao | T-06, T-07 | 1,5 d | CA-12 |
| T-09 | `tests/fake_lcu/` (REST + WAMP + cenarios JSONL) e `draftsage record` | T-08 | 2 d | cenarios basicos rodando |
| T-10 | Modelos LCU gerados do hasagi-types (so endpoints usados) + projecoes e reducers | T-09 | 1,5 d | testes de contrato |
| T-11 | `storage/db.py` + migracao 001 (cache, auditoria, uso LLM, acks) | T-03 | 1 d | testes de migracao |
| T-12 | `api/`: app, auth, TrustedHost, CORS, health/state, WS `/v1/events`, `bridge.json`, shutdown, instancia unica | T-04, T-10 | 2,5 d | CA-01, 17, 18, 20, 21 |
| T-13 | Exportacao de contratos (`openapi.json`, `events.schema.json`) e checagem de diff no CI | T-12 | 0,5 d | artefatos versionados |
| T-14 | `features/base`, `registry`, `actions` (Proposal, Validator, Executor, idempotencia, auditoria), `lcu/gateway` + `PolicyGuard` | T-10, T-11 | 2,5 d | CA-03, 06, 08, 09 |
| T-15 | `builds/static_data.py` (DDragon/CommunityDragon, perkstyles, slugs) | T-07 | 1 d | testes com fixtures |
| T-16 | Providers: OP.GG MCP (SDK mcp 2.4.0, confirmar API `Client`/`call_tool` e nomes de tools), Lolalytics, Mobalytics; `chain` + breaker + cache + pre-busca | T-15, T-11 | 4 d | CA-13 |
| T-17 | Verificacao ao vivo de escritas em custom/practice tool: perks, my-selection, item sets, hover | T-14 | 0,5 d | allowlist confirmada |
| T-18 | Features runes, spells, item_sets, auto_import + rotas `/v1/builds*` | T-16, T-17 | 2,5 d | CA-02, 10, 11 |
| T-19 | `rules/ranker.py` + pool do usuario + `pick_ban_suggest` + hover | T-14, T-16 | 2 d | CA-07, sugestoes no estado |
| T-20 | `llm/`: advisor, prompts cacheaveis, schemas, deadline, teto de gasto, refusal, validacao do modelo no start | T-19 | 2,5 d | CA-14, 15, 16 |
| T-21 | Automacoes opt-in: auto_accept, auto_ban, auto_lock com delay, prioridade, ack, KR | T-14, T-19 | 2 d | CA-04, 05 |
| T-22 | `read_only`, `diagnostics`, `diag --out`, watchdog do loop, metricas | T-12, T-14 | 1 d | endpoint e zip redigido |
| T-23 | Cenarios de ponta a ponta e teste de latencia | T-18..T-22 | 1,5 d | CA-02, 03, 22, 23 |
| T-24 | Job TLS com FakeLcu real + cert autoassinado | T-09 | 1 d | job CI `tls` |
| T-25 | `docs/endpoints-lcu.md` final (gerado da allowlist) | T-17 | 0,5 d | doc |
| T-26 | Validacao com o painel (etapa 2): origem real, CORS/PNA, `bridge.json` no modo Pengu | T-12 | 1 d | Q-01, Q-02 fechadas |
| T-27 | Teste manual com client real numa partida normal (nao ranqueada) com toggles padrao | T-23 | 0,5 d | roteiro assinado |
| T-28 | PyInstaller onedir final (hidden imports, `riotgames.pem` e `config.default.toml` embutidos, `draftsage.exe` e `draftsage-cli.exe`), medicao de RNF-04/05 | T-23 | 1,5 d | CA-24, artefato para etapa 4 |

Total estimado: cerca de 43 dias de trabalho. Caminho critico: T-01 -> T-04 -> T-07 -> T-08 -> T-09 -> T-10 -> T-14 -> T-16 -> T-18 -> T-23 -> T-28.

---

## 11. Questoes em aberto

- Q-01. Origem real da pagina do painel (Pengu: `https://127.0.0.1:<porta>`, `https://riot:<porta>` ou `https://plugins`; injetor: idem) e se o Chromium 108 do client aplica preflight de Private Network Access para `http://127.0.0.1`. Define o regex de CORS e o cabecalho `Access-Control-Allow-Private-Network`. Responsavel: T-26 com etapas 2 e 3.
- Q-02. Entrega do token no Pengu v1.1.6 (sem `context.fs`): `bridge.json` na pasta do plugin (C-09) servido por `https://plugins/` funciona? Como descobrir a pasta de plugins do Pengu automaticamente? Aceitar o token legivel no perfil do usuario?
- Q-03. Porta padrao (`48410` provisoria) e tamanho da faixa; conferir colisao com portas conhecidas.
- Q-04. Fechada em 2026-12-22: maior evento medido 143.506 bytes (`/lol-champ-select/v1/all-grid-champions`, Practice Tool); a LCU responde ping de keepalive.
- Q-05. Fechada em 2026-12-22 para o WAMP: websockets 17.4 (ADR-04 revisada). O `ws` do uvicorn (ADR-12) fica para a T-12.
- Q-06. Python 3.13: confirmar wheels Windows e PyInstaller 6.22.3 (T-01).
- Q-07. Gerador de modelos Pydantic a partir do swagger do hasagi-types (ferramenta e versao nao verificadas).
- Q-08. API exata do SDK `mcp` 2.4.0 (`from mcp import Client`, `call_tool`), nomes e parametros das tools do OP.GG MCP (`lol_get_champion_analysis`, `lol_get_lane_matchup_guide` citados na pesquisa), limites e termos do endpoint; alternativa de usar o MCP como `mcp_servers` do Claude (beta).
- Q-09. Parametro `fallbacks` (beta server-side-fallback) junto com `messages.parse`: suportado no helper ou so em `client.beta.messages`?
- Q-10. Modelo padrao: manter `claude-opus-5-5` ou migrar para `claude-opus-5-6` (listado no SDK atual segundo o relatorio de boas praticas). Metodo de validacao do modelo no start (`models.retrieve`).
- Q-11. Teto de gasto diario padrao (`1.0` USD provisorio) e se o advisor liga sozinho quando a chave e configurada.
- Q-12. Endpoint confiavel para regiao (KR) e para o tipo de fila (Ranked Solo/Duo, `queueId` 420 segundo conhecimento comum, **a verificar**) dentro da LCU.
- Q-13. Endpoints de escrita ainda nao confirmados ao vivo no patch atual (PATCH de actions com `completed:true`, `my-selection`, perks, item sets) e lista exata de rotas de dodge/quit para a lista negra.
- Q-14. Retencao do SQLite (auditoria e uso do LLM; proposta: 30 dias) e se logs podem conter ids de campeao por partida.
- Q-15. Fechada em 2026-12-22: `riotgames.pem` de `Leastrio/Shaco` (MIT), conferido contra a LCU (ADR-05).
- Q-16. Termos de uso de Lolalytics e Mobalytics; pagina atual da politica LCU da Riot e registro do app no Developer Portal.
- Q-17. Fechada em 00-visao-geral C-01: `draftsage.exe` + `draftsage-cli.exe` em `{app}\daemon\`.
- Q-01, Q-02 e Q-03 seguem abertas, mas o formato do contrato ja esta fixado em 00-visao-geral (C-07 a C-12); as verificacoes estao em V-01 a V-04.
