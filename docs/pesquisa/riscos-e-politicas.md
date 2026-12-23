# Riscos e politicas

Pesquisa de 2026-12-21. Nada aqui e parecer juridico: e o que os textos publicos dizem e o que a comunidade relata.

## Resumo por funcao

| Funcao | Risco | Padrao |
|---|---|---|
| Import de runas, feiticos e item sets | Baixo (ferramentas consolidadas fazem; nao remove decisao) | Ligado |
| Sugestao de pick/ban com explicacao, hover sem lock | Baixo | Ligado |
| Auto-accept | Zona cinzenta; a policy do Pengu cita como bannable | Desligado, com aviso |
| Auto-ban e auto-lock | Zona cinzenta; "taking actions on your behalf" | Desligado, com aviso |
| Decisao de pick imposta pelo Claude | Pode cair em "dictate player decisions" | So como sugestao |
| Lobby reveal (nomes ocultos) e auto-dodge | Proibido ou alto risco | Fora do escopo |
| Qualquer coisa dentro da partida / memoria do jogo | Proibido | Fora do escopo |

## Politica da Riot

- A LCU "nao e oficialmente suportada" para apps de terceiros: sem garantia de documentacao, estabilidade nem aviso de mudanca.
- A Riot pede registro do app no Developer Portal descrevendo os endpoints usados. As politicas exigem que produtos sejam registrados e auditados.
- Politicas gerais (atualizadas em 2025-03-11) proibem: vantagem injusta; remover decisoes do jogador ("Products should not remove game decisions, but may highlight important decisions and offer multiple choices"); "Apps that dictate player decisions"; informacao da sessao que o jogador nao teria; desanonimizar jogadores ocultos (Ranked Solo/Duo mostra "Ally #" ate a tela de carregamento).
- A pagina de suporte "Riot's Stance" lista como proibido "Taking actions on your behalf (botting or scripting)".
- Nao foi encontrado texto oficial que permita ou proiba explicitamente auto-accept ou pick/ban automatico. O hasagi-types traz como regra propria "Don't automate anything Riot doesn't want you to (e.g. ready check, picks and bans)".
- Post da DevRel de 2019: contatar a Riot antes de lancar app LCU, usar so endpoints aprovados, e uso de apps LCU proibido na Coreia. Esse post e antigo; a pagina de politica atual nao foi conferida por uma das pesquisas.
- Coreia: bloquear ou avisar para contas KR.

Fontes: [developer.riotgames.com/docs/lol](https://developer.riotgames.com/docs/lol), [politicas gerais](https://developer.riotgames.com/policies/general), [league-client-apis](https://developer.riotgames.com/league-client-apis.html), [changes-to-the-lcu-api-policy](https://www.riotgames.com/en/DevRel/changes-to-the-lcu-api-policy), [new-league-client-api-policy](https://riotgames.com/en/DevRel/new-league-client-api-policy), [third-party-applications](https://support.riotgames.com/en-us/riot/events/third-party-applications).

## Vanguard

- O FAQ da DevRel diz que "Apps developed using the LCU and in-game APIs are still expected to work" e que nao existe allow list.
- Desde 2026-10-06 a Riot bloqueia por padrao o acesso a memoria do jogo para apps desconhecidos (tolerancia ate abril de 2027 para ferramentas ja aprovadas). Afeta memoria do jogo, nao a LCU, e o aviso diz que o bloqueio nao gera ban por si so.
- Regra do projeto: nunca ler memoria nem automatizar nada dentro da partida.

Fontes: [vanguard-faq](https://www.riotgames.com/en/DevRel/vanguard-faq), [game-memory-access-removed](https://support.riotgames.com/zh-my/riot/performance/game-memory-access-removed-for-third-party-apps).

## Pengu Loader

- **Usage Policy oficial** (`docs/policy.md` e FAQ): "Automation of any kind - auto-accept queue is the common one, but also auto-dodge, auto-ban/pick bots" leva a ban, qualquer que seja a ferramenta. Isso vale tambem para o daemon Python via LCU.
- **Injecao de DLL**: ativacao por IFEO (`HKLM\...\Image File Execution Options\LeagueClientUx.exe`, `Debugger = rundll32 "core.dll", #6000`) e injecao no `LeagueClientUx.exe` e `LeagueClientUxRender.exe`. Os mantenedores dizem que esses processos ficam fora do escopo do Vanguard; nao ha posicao oficial da Riot.
- **Issue #108**: relatos de que funciona com Vanguard ativo e um ban de dev de plugin. Uma pesquisa registra "causa nao confirmada"; outra registra que um mantenedor atribuiu o ban (2 semanas) ao uso de lobby reveal. Conflito entre as fontes: tratar como nao confirmado.
- **Quebra por patch**: o core so anexa se a versao major do CEF bater (hoje 108). Ja quebrou antes (issue #129, 2024-11). O issue #146 (2026-09) cita fusao planejada dos processos do client. Por isso o daemon tem que funcionar sem a UI.
- **Versao em transicao**: estavel v1.1.6 de 2024-12; v1.2 so em pre-release. APIs da v1.2 podem nao existir no loader do usuario.
- **Antivirus** pode apagar o `core.dll` (erro RunDLL). Pode faltar o VC++ 2015-2019. A versao portatil precisa ser desativada antes de remover.

Fontes: [policy.md](https://github.com/PenguLoader/docs/blob/main/docs/policy.md), [faqs.md](https://github.com/PenguLoader/docs/blob/main/docs/guide/faqs.md), [design.md](https://github.com/PenguLoader/PenguLoader/blob/2026/docs/design.md), [issue #108](https://github.com/PenguLoader/PenguLoader/issues/108), [issue #129](https://github.com/PenguLoader/PenguLoader/issues/129), [issue #146](https://github.com/PenguLoader/PenguLoader/issues/146), [instalacao](https://pengu.lol/guide/installation).

## Sites de build (ToS e acesso)

- **Nenhuma fonte tem API publica documentada para terceiros.** JSON da OP.GG, mega do Lolalytics, stats2 do u.gg e GraphQL do Mobalytics sao internos e podem mudar ou ser bloqueados a qualquer patch (ParseError no uggo em 2025-03, Blitz morto).
- **OP.GG**: os termos indexados (2024-01-10) proibem "scraping or data mining". A excecao oficial e o MCP server da propria OP.GG, cujos limites e termos nao foram verificados.
- **u.gg, Lolalytics, MetaSRC**: robots.txt permite `/` para `User-agent: *` e declara `Content-Signal: search=yes, ai-train=no, use=reference`. Nao declara `ai-input`: mandar o conteudo ao Claude como contexto nao e permitido nem proibido. ClaudeBot e bloqueado como crawler. Os termos de uso de u.gg, Lolalytics e Mobalytics nao puderam ser lidos (u.gg deu 403).
- **u.gg** esta atras de Cloudflare para clientes fora do navegador. Burlar o desafio (impersonacao de TLS etc.) aumenta risco de ToS e de bloqueio. Buscar via Chromium do client pelo plugin e tecnicamente possivel, mas continua sendo uso nao autorizado de endpoint interno.
- **Mitigacao**: preferir o MCP oficial da OP.GG, cache agressivo por patch, rate limit baixo, User-Agent identificavel, uso pessoal, e mandar ao Claude so resumos numericos.

Fontes: [op.gg/policies/agreement](https://op.gg/policies/agreement), [u.gg/robots.txt](https://u.gg/robots.txt), [lolalytics.com/robots.txt](https://lolalytics.com/robots.txt), [metasrc robots.txt](https://www.metasrc.com/robots.txt), [mobalytics robots.txt](https://mobalytics.gg/robots.txt), [opgg-mcp](https://github.com/opgginc/opgg-mcp).

## Riscos tecnicos e de seguranca

- **Bridge local**: bind em 0.0.0.0, CORS `*` ou falta de token deixam qualquer pagina ou processo acionar o daemon, que age na conta. DNS rebinding exige checar Host. Mitigacao: so 127.0.0.1, token, CORS restrito, TrustedHost.
- **TLS da LCU**: `verify=False` abre margem para MITM local. Usar `riotgames.pem` como unica raiz.
- **LCU muda sem aviso** (ex.: `POST /actions/{id}/complete` deixou de travar segundo o lol-cli). Isolar a camada LCU e ter fixtures por patch.
- **Endpoints nao verificados ao vivo**: o client estava fechado na pesquisa; os endpoints vem do schema 16.21 e de codigo recente. Confirmar no primeiro uso.
- **LLM no timer**: latencia, custo e alucinacao. Timeout curto, fallback deterministico, validacao contra pickable/bannable IDs, limite de gasto.
- **Qualidade de dados**: amostra pequena logo apos o patch e em matchups raros. Filtro de amostra minima antes do Claude.
- **Dependencias paradas**: lcu-driver (2024-11, bugs abertos), league-connect (2024-08), templates do Pengu (2024-05), Seraphine arquivado.
- **httpx2 vs httpx**: respx e pytest-httpx podem nao interceptar httpx2.
- **Antivirus** em binarios PyInstaller/Nuitka sem assinatura.

## Licencas

- Copiar codigo so de MIT/Apache: league-lean, league-client-mcp, lumen, Relay, LeagueAkari, lol-cli, lcu-driver, puppy, uggo, hasagi-types, pengu-rust, templates, balance-buff-viewer. Manter atribuicao.
- So referencia: sona (AGPL-3.0), ban-teemo (AGPL-3.0), auto-champion-select (GPL-3.0-or-later), tiamat (GPL-3.0), RuneChanger (GPL-3.0), ChampR (LGPL-2.1), legendary-rune-maker (MPL-2.0), Yimikami/pengu-plugins, KBotExt e lcu-and-riotclient-api (sem licenca), Seraphine (arquivado, proibe uso comercial).
- Rose (spookier, fork de Alban1911) e skin changer: so a ideia tecnica do bridge, nunca dependencia.
