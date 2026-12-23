# Decisao de stack

Baseado em `docs/pesquisa/` (2026-12-21).

## Principios

1. O daemon Python e dono de toda a logica (LCU, builds, Claude, automacoes) e funciona sozinho. O plugin Pengu e so UI: se o Pengu quebrar num patch de CEF, o agente continua funcionando.
2. Cada funcao tem toggle proprio. Automacoes que removem decisao do jogador (auto-accept, auto-ban, auto-lock) vem desligadas, com aviso de risco. O padrao e importar e sugerir.
3. Claude sugere, a regra local valida e executa. Sempre existe caminho sem LLM.
4. Nada dentro da partida, nada de memoria do jogo, nada de lobby reveal ou dodge.

## Dependencias

| Camada | Escolha | Observacao |
|---|---|---|
| Runtime da UI | Pengu Loader v1.1.6 | API v1.1.x; recursos v1.2 detectados em runtime |
| Python | 3.12+, uv 0.14.0 | `uv init --app`, `uv.lock` versionado |
| Conexao LCU | Conector proprio com httpx2 2.18.1 + websockets 17.4 + psutil 7.2.2 | Ver conflito abaixo |
| Bridge local | FastAPI 0.168.4 + uvicorn 0.58.0 | So 127.0.0.1, token, CORS restrito |
| Config | pydantic-settings 2.16.4 (TOML + env), keyring 25.7.0 | Chave da Anthropic fora do TOML |
| Utilitarios | platformdirs 4.16.0, tenacity 9.2.1 | |
| Claude | anthropic 2.24.0 (`AsyncAnthropic`) | Padrao `claude-opus-5-5`; `claude-haiku-5-5`/`claude-sonnet-5-5` como opcao de baixa latencia |
| Builds | OP.GG MCP oficial (principal), Lolalytics JSON (secundario), Mobalytics GraphQL (terceiro), u.gg desligado | Adaptador por fonte, cada um com toggle |
| Dados estaticos | CommunityDragon + Data Dragon | Normalizacao de IDs |
| Dev | hasagi-types `swagger.json` (codegen Pydantic/TS), Needlework.Net, LeagueClientDebugger | Nao vao para o binario |
| Testes/qualidade | pytest 9.2.0, pytest-asyncio 1.5.0, ruff 0.17.8, mypy 2.5.0 | Mock de httpx2 a confirmar |
| Empacotamento | PyInstaller 6.22.3 onedir | Nuitka 4.4.4 como alternativa |
| Plugin | template `advanced-ts-vite` com vite 6 + TypeScript | Tipos do `pengu-rust/packages/types` copiados |

### Conflito: lcu-driver ou conector proprio

A pesquisa python-lcu e a verificacao sugerem `lcu-driver==3.0.2` como dependencia inicial. As pesquisas lcu-api e python-stack sugerem conector proprio. Decisao: **conector proprio**, porque:

- lcu-driver esta parado desde 2024-11, com issues abertas exatamente nos pontos que importam (queda ao entrar em partida #42, event loop #45, fechamento #44);
- ele traz aiohttp e loop proprio, enquanto o anthropic ja traz httpx2 e o FastAPI/uvicorn querem o mesmo loop;
- o conector e pequeno (lockfile/psutil, Basic auth, TLS, WAMP opcodes 5/6/8).

Referencias para escrever: `lol-cli` (MIT) para `connection.py`/`events.py`, `lcu-driver` (MIT) para descoberta, Irelia para o TLS com `riotgames.pem`. Se o conector proprio atrasar, `lcu-driver` entra temporariamente atras da mesma interface `LcuClient`.

## O que copiar (MIT, com atribuicao)

| De | O que |
|---|---|
| PenguLoader/templates | `advanced-ts-vite` como esqueleto do plugin |
| PenguLoader/pengu-rust | `packages/types` como `plugin/types/pengu.d.ts` |
| rumi-chan/league-client-mcp | Cliente WS do plugin com backoff exponencial e request/response |
| Nicetyone/league-lean | Padrao registry `start()`/`stop()`, endpoints de runas e item sets, mapeamento posicao LCU para lane |
| justinjd00/lumen | UX de sugestao (hover sem lock, motivo visivel), registro na CommandBar |
| lologrignola/Relay | Secao propria na tela de Settings do client (enquanto Settings API v1.2 nao for estavel) |
| zkiller1236/lol-cli | Estrutura do conector LCU e fluxo de champ select/perks (revisar antes, projeto sem tracao) |
| LeagueAkari | Logica de auto-select e auto-champ-config portada para Python; lista de endpoints e tipos do cliente OP.GG |
| imranmaj/puppy | Estrutura de fetcher por fonte e query GraphQL do Mobalytics |
| kade-robertson/uggo | Structs do u.gg para Pydantic (se a fonte for usada) |

## So referencia (sem copiar codigo)

- WJZ-P/sona (AGPL): InjectorManager autorreparavel, features ligadas pelo store, painel de build.
- dumpsabfuck/auto-champion-select (GPL): componentes de champ select, delay de acoes.
- 369gabriel/tiamat (GPL): maquina de estados de gameflow em Python.
- spookier/Rose (skin changer): descoberta de porta, checagem de Origin/Host, watchdog de loop.
- cangzhang/champ-r (LGPL): arquitetura coletor/servidor.
- Yimikami/pengu-plugins (sem licenca): retry so em GET, import de runas.
- wuTims/ban-teemo (AGPL): ideias de prompt para draft.

## Estrutura de pastas

```
draftsage/
  README.md
  docs/
    decisao-de-stack.md
    pesquisa/
    endpoints-lcu.md            # lista publica de endpoints usados (transparencia)
  daemon/
    pyproject.toml
    uv.lock
    .python-version
    config.default.toml
    src/draftsage/
      __main__.py               # sobe TaskGroup: lcu + bridge + features
      config.py                 # pydantic-settings, Features
      logging_setup.py
      lcu/
        discovery.py            # lockfile, RiotClientInstalls.json, psutil
        client.py               # LcuClient (httpx2, TLS riotgames.pem, rate limit)
        events.py               # WAMP, subscribe por topico, dispatch
        riotgames.pem
        models/                 # gerados do swagger do hasagi-types
      features/
        registry.py             # start()/stop() por toggle
        auto_accept.py
        pick_ban.py             # sugestao, hover, lock opcional
        runes.py
        spells.py
        item_sets.py
        advisor.py              # orquestra Claude + fallback
      builds/
        provider.py             # interface BuildProvider + BuildModel
        opgg_mcp.py
        lolalytics.py
        mobalytics.py
        ugg.py                  # desligado por padrao
        static_data.py          # CommunityDragon/DDragon
        cache.py
      llm/
        claude.py
        prompts.py
        schemas.py
      bridge/
        server.py               # FastAPI, REST + WS
        security.py             # token, Origin/Host, CORS
    tests/
      fixtures/                 # payloads gravados por patch
      fake_lcu.py               # servidor REST + WAMP fake
  plugin/
    package.json
    vite.config.ts
    tsconfig.json
    types/pengu.d.ts
    src/
      index.ts                  # init curto, load conecta ao daemon
      bridge/client.ts          # WS com backoff + token
      ui/injector.ts            # MutationObserver + rAF
      ui/panels/                # status, sugestoes, toggles
      ui/commandbar.ts
  scripts/
    build-daemon.ps1
    install-plugin.ps1
```

## Plano de implementacao

Cada etapa termina com algo testavel.

1. **Esqueleto.** `uv init --app` em `daemon/`, ruff/mypy/pytest, CI windows-latest. Copiar `advanced-ts-vite` para `plugin/`, atualizar deps, copiar tipos do pengu-rust. Verificar que o plugin vazio carrega no client.
2. **Conector LCU so leitura.** Descoberta (lockfile + psutil), `LcuClient` com TLS `riotgames.pem`, WAMP assinando gameflow-phase, ready-check e champ-select session. Logar eventos. Gravar fixtures reais. Confirmar endpoints do schema 16.21 contra o client.
3. **Bridge.** FastAPI em 127.0.0.1 com token, CORS e TrustedHost. `GET /health`, `GET /state`, WS `/events`. Confirmar `location.origin` real do plugin e fixar o regex de CORS.
4. **Plugin de status.** `load()` conecta ao daemon com backoff, mostra "daemon online/offline", fase atual e toggles via CommandBar. Persistencia de UI no DataStore com prefixo.
5. **Dados estaticos e import manual.** CommunityDragon/DDragon, `BuildProvider` com OP.GG MCP e Lolalytics, cache por patch. Botao "Importar runas/feiticos/itens" aplicando pagina propria, `my-selection` e item set mesclado.
6. **Import automatico.** Toggle que aplica a build ao travar o campeao, com idempotencia e respeito ao inventario de paginas.
7. **Sugestoes de pick/ban.** Painel no champ select com sugestoes deterministicas (pool do usuario + counters), clique faz hover.
8. **Claude advisor.** `messages.parse` com resumo numerico, prompt caching, timeout curto, validacao contra pickable/bannable e fallback. Explicacao exibida no painel.
9. **Automacoes opt-in.** Auto-accept, auto-ban e auto-lock com delay, prioridade e fallback, desligados por padrao, com aviso citando a policy do Pengu e da Riot. Bloqueio para contas KR.
10. **Empacotamento.** PyInstaller onedir, assinatura, inicio no logon em modo ocioso, script de instalacao do plugin, README com endpoints usados.

## Pendencias de verificacao

- Origem real do plugin dentro do LCUX (`https://127.0.0.1:<porta>` ou `https://riot:<porta>`).
- Limites e termos do OP.GG MCP.
- Termos de uso de u.gg, Lolalytics e Mobalytics.
- Compatibilidade de respx/pytest-httpx com httpx2.
- Endpoints ao vivo no patch atual (client estava fechado na pesquisa).
- Pagina atual da politica LCU da Riot.
