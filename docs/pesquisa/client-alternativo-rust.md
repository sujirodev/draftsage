# Pesquisa: client alternativo do LoL em Rust

Data: 2026-12-22. Client local de referencia: 16.24.848.5056 (CEF 108), regiao BR1, Windows 11.

Pergunta: vale a pena fazer um client alternativo do League of Legends em Rust? Foram avaliadas duas variantes:

- **Variante A**: client completo. O binario proprio substitui o `LeagueClient.exe` (e possivelmente o Riot Client) e fala direto com os servidores da Riot.
- **Variante B**: interface alternativa. O backend oficial (`LeagueClient.exe` e a LCU) continua rodando, e uma janela propria substitui a janela oficial (`LeagueClientUx.exe`), consumindo a LCU.

Este documento usa os contratos de `docs/specs/00-visao-geral.md` (daemon, API `/v1`, painel, injetor) como base para a arquitetura proposta.

---

## 1. Resumo executivo

**Recomendacao: nao fazer a variante A; adiar a variante B.** Nao abrir um projeto de client em Rust agora. Reavaliar a variante B depois do anuncio do novo client da Riot (detalhes prometidos para janeiro de 2027) e de dois spikes curtos que respondem as perguntas que ficaram em aberto.

Motivos:

1. **A variante A e inviavel para um projeto pessoal.** Exige login contra hCaptcha e Cloudflare, protocolos de plataforma sem documentacao publica atual, uma sessao valida do Vanguard para entrar em partida e viola literalmente os Termos de Servico (secoes 3.1 e 7.1, item 11). As duas tentativas historicas documentadas (LegendaryClient e Wintermint) acabaram por acao da Riot.
2. **A variante B e tecnicamente plausivel, mas tem lacunas que nao puderam ser testadas.** O backend sobrevive a morte e ao relancamento da UX oficial (testado), a LCU expoe endpoints de controle da UX e o lancamento do jogo e feito pelo backend. Porem nao foi testado se o jogo e lancado com a UX morta, nem se as escritas cobrem todas as telas, e a UX oficial ja carrega conteudo remoto fora da LCU.
3. **O maior risco e proximo e externo**: a Riot anunciou um client novo para 2027 ("a brand new around-game client", "Next year, we're releasing a modernized client"). Nao se sabe se a LCU, o lockfile, o CEF e o WAMP continuam. Uma UI substituta depende de toda a superficie da LCU; o painel atual depende so de uma parte.
4. **Nao ha base pronta em Rust.** O ecossistema Rust para LCU tem crates pequenos (o maior, `irelia`, tem cerca de 50 mil downloads e WebSocket sincrono). A UI teria de ser feita do zero; os precedentes de UI substituta em outras linguagens (Mimic, CameronCS/LeagueOfLegendsClient, caiovini980/custom-league-client) sao arquivados ou sem tracao.
5. **O daemon e o painel ja entregam o valor do produto.** Se a variante B for retomada, o caminho de menor custo e Tauri 2.13.1 como casca fina, reaproveitando o painel Preact (novo host no `HostAdapter`) e o daemon Python com a API `/v1` como backend unico. Reescrever a camada LCU ou a UI em Rust nao traz ganho claro.

Gatilhos para retomar a variante B (secao 7.3): o novo client mantem a LCU; o spike de lancamento com a UX minimizada passa; o produto precisa de algo que o painel dentro do client nao consegue fazer.

---

## 2. Projetos existentes verificados

Metadados coletados em 2026-12-22 com `gh repo view OWNER/REPO --json name,url,stargazerCount,pushedAt,isArchived,licenseInfo,primaryLanguage,description` e READMEs com `gh api repos/OWNER/REPO/readme`. A verificacao adversarial conferiu os 25 repos da tabela original. Observacao: o campo `licenseInfo` do `gh repo view` voltou nulo em parte das consultas; as licencas abaixo vem do README ou da API de licenca.

### 2.1 Clients completos (variante A)

| Projeto | Link | Linguagem | Stars | Ultimo push | Arquivado | Licenca | Status / por que parou |
|---|---|---|---|---|---|---|---|
| LegendaryClient (snowl) | https://github.com/snowl/LegendaryClient | C#/WPF (segundo README) | 42 | 2015-09-25 | nao | MIT | README: "This client is discontinued due to a request from Riot"; cita Wintermint e o Breeze |
| LegendaryClient, rebooted | https://github.com/SightstoneOfficial/LegendaryClient | C# | 70 | 2018-01-02 | sim | nenhuma | Fork; motivo especifico nao confirmado |
| Sightstone | https://github.com/SightstoneOfficial/Sightstone | C# | 15 | 2016-11-29 | nao | nenhuma | README: "RIP / This project died"; TODO "Get the client working" |
| Wintermint | sem repo verificado | nao confirmado | - | 2014 | - | - | Encerrado pela Riot logo apos o lancamento, alegando seguranca. Fontes secundarias divergem sobre a data ("no mesmo dia" x "horas depois", fim de 2014). Nao confirmado em fonte primaria. A contratacao da autora pela Riot nao se confirma: as fontes falam em convite e em "considerar contratar" |
| league-of-electron | https://github.com/pmroz1/league-of-electron | Electron 11 | - | 2020-12-15 | - | - | "fanmade League of Legends game client"; nao confirmado que se conecte aos servidores da Riot |

Nenhum projeto ativo que substitua o backend e jogue nos servidores oficiais foi encontrado (buscas `gh search repos` com "league client", "custom league client", "alternative league of legends client", "league of legends client rewrite", "lcu client rust", "riot client rust lol" e `topic:lcu`). Isso prova apenas a ausencia nas buscas feitas. Itens proximos, mas de outro tipo: KebsCS/LeagueClientDebugger (134 stars, proxy que observa e modifica requests) e lucannez64/darling-lol (1034 stars, roda o client de macOS no Linux).

### 2.2 UIs substitutas sobre a LCU (variante B)

| Projeto | Link | Linguagem | Stars | Ultimo push | Arquivado | Licenca | Situacao |
|---|---|---|---|---|---|---|---|
| Mimic | https://github.com/molenzwiebel/Mimic | C# + Vue | 555 | 2026-04-20 | sim | MIT | UI do lobby ao fim do champ select renderizada no celular via LCU. README: "This open source version of Mimic is no longer maintained" |
| caiovini980/custom-league-client | https://github.com/caiovini980/custom-league-client | Electron + React + NestJS (league-connect) | 2 | 2025-12-18 | nao | nenhuma | Criado em 2025-03-21. Login, hub, lobby, perfil, loja, crafting, chat, missoes. README orienta fechar o Riot Client e iniciar pelo app para a janela oficial nao aparecer |
| CameronCS/LeagueOfLegendsClient (LeagueCompanion) | https://github.com/CameronCS/LeagueOfLegendsClient | C# (.NET + Avalonia) | 1 | 2026-12-17 | nao | MIT | Criado em 2026-12-11, 28 commits. UI completa sobre a LCU; "the official window can stay hidden". README: "Not endorsed by Riot Games ... Use it at your own risk" |
| jojo2504/league-client | https://github.com/jojo2504/league-client | Tauri (CSS) | 0 | 2026-09-20 | nao | nenhuma | Descricao "custom league client connecting to the real league client", mas o README e o template "Tauri + Vanilla". Esqueleto |

caiovini980 e CameronCS sao os precedentes mais proximos da variante B, ambos sem tracao. Nenhum e maduro nem longevo.

### 2.3 Complementos (nao substituem a UI)

| Projeto | Link | Linguagem | Stars | Ultimo push | Arquivado | Licenca | Papel / situacao |
|---|---|---|---|---|---|---|---|
| LeagueAkari | https://github.com/LeagueAkari/LeagueAkari | TypeScript | 5023 | 2026-12-20 | nao | MIT | Toolkit sobre a LCU. Releases recentes sao pre-releases dev (#99 em 2026-12-20); a "v1.5.1 de 2026-07-25" nao foi conferida |
| Seraphine | https://github.com/Zzaphkiel/Seraphine | null | 3091 | 2025-03-09 | sim | nenhuma | Repo esvaziado (diskUsage 0). README: "2025 / 3 / 5 由于不可抗力，本仓库停止更新" (por forca maior, parou de ser atualizado). Motivo real nao confirmado |
| Pengu Loader | https://github.com/PenguLoader/PenguLoader | C++ | 806 | 2026-12-17 | nao | MIT | Carrega plugins JS dentro da UX oficial. Ultima release v1.1.6 (2024-12-02) |
| adv-inn/Futaba | https://github.com/adv-inn/Futaba | nao confirmado (se diz Tauri) | 97 | 2026-12-17 | nao | GPL-3.0 (declarada) | Se chama de client, mas sobrepoe paineis ao client oficial. Codigo nao publicado (so README, LICENSE e img) |
| Rose | https://github.com/spookier/Rose | Python | 0 | 2026-12-12 | nao | MIT | Pengu + backend Python via LCU; nao analisado a fundo |
| KBotExt | https://github.com/KebsCS/KBotExt | C++ | 465 | 2024-12-13 | nao | nenhuma | Requests customizados a LCU |
| lcu-and-riotclient-api | https://github.com/KebsCS/lcu-and-riotclient-api | HTML | 171 | 2026-10-18 | nao | nenhuma | Documentacao comunitaria |
| league-tools | https://github.com/7rebux/league-tools | TypeScript | 76 | 2026-11-08 | nao | MIT | "League Client exploits (e.g profile customization)" |
| Prowler | https://github.com/whosneksio/prowler | Rust (Tauri + React) | 7 | 2026-08-01 | nao | nenhuma | Troca de conta, instalock, autoban. README reproduz resposta do suporte dizendo que customizacao de perfil nao oficial "is definitely not allowed" |
| Deceive | https://github.com/molenzwiebel/Deceive | C# | ~1700 | 2026-12-12 | nao | - | Proxy de chat para aparecer offline. README: "Riot has confirmed that you won't get banned for using Deceive" (imagem nao verificada) |
| Rift Explorer | https://github.com/Pupix/rift-explorer | CSS | 566 | 2023-03-03 | nao | MIT | "no longer maintained" |
| LCU Explorer | https://github.com/HextechDocs/lcu-explorer | TypeScript | 138 | 2024-08-10 | sim | nenhuma | "Deprecated in favour of Needlework.Net" |
| Needlework | https://github.com/BlossomiShymae/Needlework | Vue (Nuxt + Tauri) | 43 | 2024-08-20 | nao | MIT | Deprecated |
| Needlework.Net | https://github.com/BlossomiShymae/Needlework.Net | C# | 164 | 2026-05-25 | nao | MIT | Explorador da LCU e Game Client API, ativo |

### 2.4 Wrappers de LCU

| Projeto | Link | Linguagem | Stars | Ultimo push | Licenca | Situacao |
|---|---|---|---|---|---|---|
| lcu-connector | https://github.com/Pupix/lcu-connector | JavaScript | 116 | 2026-09-22 | MIT | Ativo |
| league-connect | https://github.com/junlarsen/league-connect | TypeScript | 166 | 2024-08-31 | MIT | Sem push desde 2024-08 |
| PoniLCU | https://github.com/Ponita0/PoniLCU | C# | 21 | 2022-05-30 | MIT | Parado |
| Irelia | https://github.com/AlsoSylv/Irelia | Rust | 32 | 2026-11-04 | MIT | Crate `irelia` 0.11.2, cerca de 49,7 mil downloads. O maior wrapper Rust |
| Shaco | https://github.com/Leastrio/Shaco | Rust | 16 | 2025-07-15 | MIT | Crate `shaco` 0.6.0 (2023), dependencias de 2023. Fonte do `riotgames.pem` usado pelo daemon |
| coltiebaby/league-client | https://github.com/coltiebaby/league-client | Rust | 3 | 2024-10-29 | MIT | Crate 0.2.1, parado |
| QAQTam/league-link | https://github.com/QAQTam/league-link | Rust | 1 | - | - | Crate `league-link` 0.4.0 (2026-11-13), assincrono, 122 downloads |
| steele123/rusty-lcu | https://github.com/steele123/rusty-lcu | Rust | 0 | - | - | Crate `rusty-lcu` 0.1.1 (2026-09-28), 37 downloads |

Fora do escopo de client: LeagueToolkit (https://github.com/LeagueToolkit/LeagueToolkit, assets, GPL-3.0) e Riven (https://github.com/MingweiSamuel/Riven, Riot Web API oficial). Isllanrx/Bullet (150 stars, Rust) e skin changer, nao wrapper.

Lista mantida de ferramentas: CommunityDragon/awesome-league (https://github.com/CommunityDragon/awesome-league, 675 stars, CC0). A Hi-Ray/awesome-lcu (https://github.com/Hi-Ray/awesome-lcu) e um stub de 2020.

### 2.5 Licoes

- O ecossistema que dura e o complementar (LeagueAkari, Pengu, Needlework.Net). UIs substitutas nao passaram de prototipos ou foram arquivadas.
- Em Rust nao ha UI substituta alem de um esqueleto. A camada LCU do daemon Python ja cobre o que os wrappers Rust fazem.

---

## 3. Viabilidade da variante B

### 3.1 Testes locais feitos

Todos locais, contra a LCU em `https://127.0.0.1:<porta do lockfile>`. Do lado de escrita, o unico teste foi um `POST /riotclient/kill-and-restart-ux`. Nao houve fila, aceite de partida, `kill-ux` nem alteracao de conta. Ressalva: outros workflows usavam o mesmo client durante os testes (partida personalizada, restarts de UX e lobby que nao foram feitos por esta pesquisa), o que pode ter influenciado as observacoes de `ux-state` e `ux-crash-count`.

| Teste | Resultado |
|---|---|
| Processos (`Get-CimInstance Win32_Process`) | RiotClientServices.exe -> LeagueClient.exe -> (com Pengu ativo) rundll32.exe + `PenguLoader\core.dll` -> LeagueClientUx.exe -> 6 LeagueClientUxRender.exe. Sem o Pengu, o LeagueClient.exe lanca a UX direto. A `CommandLine` do LeagueClient.exe vem vazia para usuario comum |
| `GET /riotclient/command-line-args` | Devolve os argumentos do backend **em claro** (`--riotclient-auth-token`, `--riotclient-app-port`, `--region=BR`, `--riotgamesapi-settings` etc.). O base64 de `--riotgamesapi-settings` contem o auth-token do Riot Client e uma `rso_auth.authorization-key`. Tratar como segredo |
| `GET /help?format=Full` | 1456 funcoes, 925 eventos, 3601 tipos. `format=Full` nao traz URL nem metodo; so `format=Console` por funcao. Swagger/OpenAPI desabilitados (404 "Invalid URI format" em `/swagger/v3/openapi.json`, `/swagger/v2/swagger.json`, `/swagger/v1/api-docs`) |
| `POST /riotclient/kill-and-restart-ux` | HTTP 204 em 0,01 s. Nova UX em cerca de 2 s; "Ux reports successful load" cerca de 3 s apos o unload; `UI_PLAY_BUTTON_FIRST_UNLOCK` em cerca de 17,6 s e `UI_ALL_PLUGINS_LOADED` em cerca de 37,8 s. LeagueClient.exe manteve pid, porta e senha; `current-summoner` respondeu 200 depois |
| Ciclos de restart seguintes (no log, feitos por outro workflow) | Backend sobreviveu a pelo menos 4 ciclos (mesmo pid e porta). Tempo do CEF variou de **3 s a 88 s**; UI completa de 27 s a 38 s ou mais. Nos dois ultimos ciclos o backend logou "Failed to stop UX process gracefully" e "Failed to kill the UX process." e mesmo assim lancou UX nova (causa provavel: Pengu no meio, inferencia nao confirmada) |
| `GET /riotclient/ux-state` | Fica em "Quit" depois de cada unload, mesmo com UX nova carregada, ate o gameflow definir outro estado. E o estado desejado pelo backend, nao sinal de vida da UX |
| `GET /riotclient/ux-crash-count` | Subiu de 1 para 2 apos o teste, mas depois ficou em 3 apos mais dois ciclos. Ligacao com `kill-and-restart-ux` **nao confirmada** |
| GETs por tela | 200 em `/lol-game-queues/v1/queues`, `/lol-perks/v1/pages`, `/lol-perks/v1/styles`, item sets, `current-summoner`, ranked, `/lol-chat/v1/friends`, conversas, match history, `/lol-store/v1/catalog` (10,8 MB), `/lol-catalog/v1/items/CHAMPION_SKIN` (7,1 MB), wallet, campeoes, loot, missoes, event hub, activity center, yourshop, honra, desafios. 404 esperado (sem sessao) em lobby, champ select e gameflow session |
| Assets | `/lol-game-data/assets/v1/champion-summary.json` (60.123 bytes), `champion-icons/1.png`, `profile-icons/1.jpg`, `items.json`, `perks.json` servidos pela LCU (plugin backend `rcp-be-lol-game-data`, cerca de 6,5 GB em WAD) |
| Log do UX | A janela oficial carrega `https://riot:<senha>@127.0.0.1:<porta>/bootstrap.html` e `index.html`; o log grava a senha da LCU em claro. Ha iframe remoto para `https://embed.rgpub.io/league-client-blades/pt-br/latest-patch-notes` (notas de patch) |
| `plugin-manifest.json` | 167 plugins: 125 `rcp-be` (backend) e 42 `rcp-fe` (frontend Ember/JS) |
| Escritas ja verificadas pelo projeto (spec 00, V-05) | Criar lobby custom, iniciar e cancelar champ select, hover via `PATCH .../actions/{id}`, feiticos, `PUT` de pagina de runas, `PUT` de item sets. Lock nao testado |

### 3.2 Manter o backend sem a janela oficial

Endpoints de controle da UX na LCU 16.24 (descricoes do `/help` local):

- `POST /riotclient/kill-ux` ("Kills the ux process", privilege 127)
- `POST /riotclient/launch-ux`, `POST /riotclient/unload`
- `POST /riotclient/ux-show` ("Shows the ux process if it exists; create and show if it does not.")
- `POST /riotclient/ux-minimize` ("... This does not kill the ux.")
- `POST /riotclient/kill-and-restart-ux` ("Used only when the ux process crashes.")
- `GET /riotclient/ux-state`, `PUT /riotclient/ux-state/ack`, `PUT /riotclient/ux-load-complete`, `POST /riotclient/ux-allow-foreground`, `GET /riotclient/ux-crash-count`

LeagueAkari, LCU.NET e LeagueBroadcast usam `kill-ux` (`gh search code "kill-ux"`); o LeagueAkari diz "This operation does not affect ongoing activities" (alegacao dele, nao verificada).

Flags comunitarias, nao testadas na 16.24: `--headless` (https://github.com/Hi-Ray/LCU-Arguments), `--mode unattended` e `--app-port=1337 --headless --allow-multiple-clients` (https://riot-api-libraries.readthedocs.io/en/latest/lcu.html). Nao se sabe se funcionam com o backend lancado pelo Riot Client.

Caminhos possiveis, nenhum testado de ponta a ponta:

1. Manter a UX oficial viva e minimizada (`ux-minimize`), com a janela propria por cima. E o mais seguro: o Pengu e o painel continuam funcionando e qualquer tela nao coberta pode ser aberta com `ux-show`.
2. Matar a UX (`kill-ux`) e relancar quando preciso. Economiza memoria, mas o backend manda `ShowMain` no ReadyCheck e no pos-jogo e tem timers "show-ux"; o efeito disso com a UX morta e desconhecido.
3. Interceptar o lancamento da UX pelo IFEO (o mesmo mecanismo do Pengu e do injetor, C-04) e nao lancar a UX oficial. Nao testado; muda o escopo do boot da spec 03.

### 3.3 Quem lanca o jogo

Log do backend (`LeagueClient Logs\2026-12-22T00-33-55_8952_LeagueClient.log`): o plugin `rcp-be-lol-gameflow` conduz `None -> Lobby -> Matchmaking -> ReadyCheck -> ChampSelect -> GameStart -> InProgress -> PostGame`, registra "All criteria met for game launch.", "Launching game client", o caminho de `League of Legends.exe` e "Game Client Launched." (t=2346,544). So depois aparece "Ux state set to MinimizeAll." (t=2346,576). Os criterios logados ("credentials", "active", "in game") nao citam a UX.

Conclusao: o lancamento e feito pelo backend. **Nao confirmado** se funciona com a UX morta (teste proibido pelas regras da pesquisa). A partida do log era PRACTICETOOL e terminou em `PostGame::TerminatedInError`; a string `GAME_COMPLETED` nao aparece no log, entao o tratamento de fim de partida normal nao foi observado.

### 3.4 Cobertura por tela

Contagem de funcoes por plugin (de `help_full.json`) e GETs reais. Contar funcoes nao prova cobertura de tela, as escritas por tela nao foram testadas e a dificuldade e avaliacao (nao medicao): **nao confirmado** como cobertura efetiva.

| Tela | Plugins (funcoes) | Cobertura LCU | Conteudo remoto | Dificuldade |
|---|---|---|---|---|
| Lobby | lol-lobby (84), lol-lobby-team-builder (48), lol-game-queues | Alta | queues e icones via lol-game-data | Media |
| Fila / ready check | lol-matchmaking (9), lol-gameflow (52) | Alta | Nao | Baixa a media |
| Champ select | lol-champ-select (51), lol-inventory | Alta | Splashes e videos via lol-game-data | Media a alta |
| Runas | lol-perks (29) | Alta | lol-game-data | Baixa |
| Itens / sets | lol-item-sets (4) | Alta | lol-game-data | Baixa |
| Perfil / ranked / honra / desafios | lol-summoner (39), lol-ranked (19), lol-honor-v2 (23), lol-challenges (17) | Alta | lol-game-data | Media (muito visual) |
| Amigos / chat | lol-chat (59) | Alta | Icones | Media |
| Historico | lol-match-history (6) | Media | lol-game-data | Baixa a media |
| Loja | lol-store (25), lol-catalog, lol-purchase-widget, lol-yourshop, payments | Dados sim | Backend remoto (`getStoreUrl` = `https://br-red.lol.sgp.pvp.net`); pagamento via PMC remoto (nao confirmado) | Alta; recomendacao: so leitura |
| Colecao / loot | lol-champions, lol-collections, lol-cosmetics, lol-inventory, lol-loot (36) | Alta | Muitos assets | Media a alta |
| Eventos / passe | lol-event-hub (28), lol-reward-track, lol-activity-center | Media | CMS remoto (`cmsassets.rgpub.io`), layout sob medida no frontend | Alta |
| Home / notas de patch | lol-activity-center, lol-publishing-content | Baixa a media | Iframe remoto `embed.rgpub.io` e Sanity CMS | Media |
| Clash / TFT / voz | lol-clash (88), lol-tft-* (cerca de 90), lol-premade-voice (35) | Alta em dados | Voz depende de midia nativa (nao confirmado) | Alta |

O que nao vem pela API: o design visual da UI oficial (CSS, animacoes, videos e sons nos `assets.wad` dos plugins `rcp-fe`, por exemplo rcp-fe-lol-static-assets com 264 MB e rcp-fe-lol-jade com 104 MB) e as strings localizadas do frontend. Isso teria de ser refeito.

### 3.5 Contrato da LCU por patch

O `/help` local permite gerar o contrato a cada patch (uma chamada `format=Console` por funcao para obter URL e metodo). Referencias comunitarias estao atrasadas: dysolix/hasagi-types (https://github.com/dysolix/hasagi-types) esta em 16.21 (commit de 2026-10-27, "chore: updated types to 16.21"); MingweiSamuel/lcu-schema (https://github.com/MingweiSamuel/lcu-schema) tem ultimo commit em 2022-03-20.

### 3.6 Veredito da variante B

Plausivel com a UX oficial viva e minimizada. Nao confirmados: lancamento com UX morta, `--headless` na 16.24, escritas fora das ja verificadas, loja/PMC sem webview. O tempo de relancamento da UX (3 s a 88 s) inviabiliza alternar entre janela propria e oficial com frequencia.

---

## 4. Variante A e motivos para nao fazer

O que a variante A exigiria reimplementar:

1. **Login (RSO)**: `PUT https://auth.riotgames.com/api/v1/authorization` com campo `captcha` ("hcaptcha token from the login page"); a doc comunitaria avisa "Authenticating directly is prone to breakage (captchas and cloudflare anti-bot)" e nao suporta logins alternativos (https://valapidocs.techchrism.me/endpoint/auth-request). floxay/python-riot-auth (contornava o erro 1020 do Cloudflare ajustando cipher suites) esta arquivada desde 2024-09-05; Bbalduzz/PyRiotAuth (https://github.com/Bbalduzz/PyRiotAuth) exige CapMonster pago; ha relato de erro 1020 em IaaS (https://github.com/RiotGames/developer-relations/issues/748). MFA, QR code (https://support.riotgames.com/en-us/riot/account/logging-into-the-riot-client-with-a-qr-code) e login federado tambem. O RSO OAuth oficial identifica o jogador, nao da acesso para jogar (processo de aprovacao nao confirmado; a pagina https://support-developer.riotgames.com/hc/en-us/articles/22801670382739-RSO-Riot-Sign-On deu 403).
2. **Tokens e entitlements**: troca RSO -> PAS (`riot-geo.pas.si.riotgames.com`), header `x-riot-entitlements-jwt`, `clientconfig.rpg.riotgames.com` (https://github.com/giorgi-o/CrossPlatformPlaying/wiki/Riot-Games, dados de 2022, repo arquivado), expiracao de 1 hora (https://techchrism.github.io/valorant-api-docs/common-components.html).
3. **Protocolos de plataforma**: o client AIR usava RTMP, e o LCU criou a camada "foundation" que expoe RTMP como REST (https://www.riotgames.com/en/news/architecture-league-client-update, 2016). O protocolo atual entre backend e servidores nao foi confirmado; "ledge" nao apareceu em nenhuma fonte (nao confirmado). RMS e WebSocket criptografado com autenticacao previa, mecanismo de token nao publico (https://www.riotgames.com/en/news/riot-messaging-service). Chat e XMPP com extensoes proprietarias (https://technology.riotgames.com/node/10, https://technology.riotgames.com/node/21), SASL `X-Riot-RSO-PAS`, porta 5223. Matchmaking, store, lobby e champ select do lado do servidor: sem documentacao publica nem comunitaria atual (nao confirmado).
4. **Vanguard**: "you receive a valid anti-cheat session and may connect to the game server"; driver no boot, TPM 2.0, fingerprinting de dispositivo (https://www.leagueoflegends.com/en-us/news/dev/dev-vanguard-x-lol/). Um client proprio nao elimina o Vanguard e teria de interagir com ele; como a sessao se liga ao client nao e documentado. Inferencia, nao confirmada para o client de lobby.
5. **Handshake do jogo**: a unica documentacao publica e do patch 4.20 (2014), no README antigo do LeagueSandbox (`"League of Legends.exe" "" "" "" "127.0.0.1 5119 <chave> 1"`).

Motivos juridicos e de conta:

- ToS da Riot (Last Modified: December 1, 2024, https://www.riotgames.com/en/terms-of-service): 3.1 proibe "reverse engineer, decompile, derive source code from"; 7.1 item 11 proibe programas que "intercept, emulate, or redirect any communication relating to the Riot Services"; 7.1 item 8 proibe contornar medida tecnica; 9.2 permite exigir anti-cheat. Um backend substituto se encaixa literalmente no item 11.
- EUA, 17 U.S.C. 1201 (https://www.law.cornell.edu/uscode/text/17/1201): Davidson & Associates v. Jung, 422 F.3d 630 (8th Cir. 2005), o caso bnetd, rejeitou a excecao de interoperabilidade (https://cyber.harvard.edu/people/tfisher/IP/2005_Blizzard.pdf); MDY v. Blizzard, 629 F.3d 928 (9th Cir. 2010), contornar o Warden violou a 1201(a)(2) (https://www.govinfo.gov/content/pkg/USCOURTS-ca9-09-16044/pdf/USCOURTS-ca9-09-16044-0.pdf; escopo da parte reformada nao conferido).
- Brasil: Lei 9.609/1998, art. 6 (https://www2.camara.leg.br/legin/fed/lei/1998/lei-9609-19-fevereiro-1998-364738-publicacaooriginal-1-pl.html); excecao explicita de descompilacao para interoperabilidade nao confirmada. Schirru (UFRJ, 2015) conclui que nao se pode afirmar que a engenharia reversa "sera sempre permitida legalmente" (https://www.ie.ufrj.br/images/IE/PPED/Dissertacao/2015/Luca%20Schirru.pdf).
- Historico da Riot: LegendaryClient parou a pedido da Riot; LeagueSharp (acordo de US$ 10 milhoes, 2017); Chronoshift (cease and desist, 2021); LeagueSandbox (cease and desist em 2022, segundo o README).
- Ban: "No software should compromise game integrity" (https://support.riotgames.com/en-us/riot/events/third-party-applications); trafego e fingerprint diferentes do client oficial. O Deceive mostra tolerancia a intervencoes pequenas, nao a um backend inteiro.

Conclusao: a variante A e inviavel por risco tecnico, juridico e de ban, e nao ha caminho de autorizacao publicado.

---

## 5. Stack Rust recomendada (versoes verificadas no crates.io e GitHub em 2026-12-22)

Nada foi compilado: nao ha toolchain Rust nesta maquina (`cargo: command not found`).

### 5.1 Casca da aplicacao (se a variante B for retomada)

| Item | Versao | Observacao |
|---|---|---|
| `tauri` / `tauri-cli` | 2.13.1 (release de 2026-12-12) | Licenca Apache-2.0 OR MIT. A linha 3.x esta em 3.0.0-alpha.7 (pre-release, nao usar). O selo "Latest" do GitHub aponta para tauri-driver v3.0.0-alpha.2 e nao indica a estavel |
| `tauri-bundler` | 2.11.1 | |
| `wry` / `webview2-com` | 0.58.2 / 0.39.1 | |
| `tauri-plugin-updater` | 2.14.1 | |
| `tauri-plugin-shell` | 2.6.0 | sidecar do daemon |
| `tauri-plugin-http` / `tauri-plugin-websocket` | 2.10.0 / 2.5.1 | so se o frontend nao puder falar direto com o daemon |

Distribuicao (https://v2.tauri.app/distribute/windows-installer/): WebView2 ja vem no Windows 10 (abril de 2018 em diante) e no Windows 11; nesta maquina existe o runtime 159.0.4402.72. Modos: `downloadBootstrapper` (padrao, +0 MB), `embedBootstrapper` (+~1,8 MB), `offlineInstaller` (+~127 MB), `fixedVersion` (+~180 MB). MSI usa WiX v3, so compila no Windows e exige VBSCRIPT; NSIS gera `-setup.exe`. Origem padrao no Windows: `http://tauri.localhost` (`use_https_scheme` = false); trocar depois perde localStorage, IndexedDB e cookies (https://docs.rs/tauri-utils/latest/tauri_utils/config/struct.WindowConfig.html). Tamanho do instalador: so ha numeros de blog (4,32 MB em https://dev.to/levminer/tauri-vs-electron-real-world-application-eah; 2,5 a 8 MB em https://dev.to/demonazgh/i-rewrote-my-electron-app-in-tauri-and-cut-the-installer-from-120mb-to-8mb-heres-what-actually-40lh); faixa de 3 a 10 MB para o nosso app **nao confirmada**.

Assinatura (https://v2.tauri.app/distribute/sign/windows/): certificado OV (`certificateThumbprint`), relic/Azure Key Vault, `signCommand` livre ou Azure Artifact Signing. "Since 2024, an EV Certificate no longer gives your app an immediate reputation with Microsoft SmartScreen". Smart App Control pode bloquear apps nao assinados. Relaciona-se com V-10 e Q-01 da spec 04.

### 5.2 Cliente LCU em Rust (so se o daemon Python for aposentado)

| Crate | Versao |
|---|---|
| `tokio` | 1.55.0 |
| `tokio-tungstenite` | 0.30.0 (depende de `tokio-rustls` ^0.26, `rustls` ^0.23) |
| `rustls` | 0.23.49 |
| `rustls-pki-types` | 1.16.0 (substitui `rustls-pemfile` 2.2.0, parado desde 2024-09-30) |
| `reqwest` | 0.13.5 |
| `sysinfo` | 0.40.5 |
| `serde_json` | 1.0.157 |
| `native-tls` (alternativa, SChannel) | 0.2.18 |

Crates de LCU existentes: `irelia` 0.11.2 (2026-05-14, 49.703 downloads, WebSocket sincrono com `tungstenite` 0.26 numa thread, REST via hyper ou reqwest 0.12; edition 2024, MSRV 1.85); `league-link` 0.4.0 (assincrono, tokio + tokio-tungstenite 0.29, 122 downloads); `rusty-lcu` 0.1.1 (37 downloads); `uggo-lol-client` 0.6.0 (sincrono via ureq, 11.076 downloads); `shaco` 0.6.0 e `league-client` 0.2.1 parados. `lcu` no crates.io e um projeto de coreutils; `lcu_driver`, `lcu-driver`, `lcu-api` e `lcu_api` nao existem. Nenhum e maduro pelo volume de uso. Um cliente WAMP proprio (`[5,"OnJsonApiEvent"]`, eventos `[8, topic, payload]`) espelhando o `lcu/` Python teria algumas centenas de linhas (estimativa, nao medicao).

TLS: o certificado da LCU tem `CN=rclient`, SAN `DNS:localhost, IP Address:127.0.0.1`, SHA-256, valido de 2026-01-04 a 2125-12-11. `openssl s_client -CAfile riotgames.pem -verify_ip 127.0.0.1` deu `Verify return code: 0 (ok)` em TLSv1.3. O `riotgames.pem` e X.509 v1 com SHA-1. Se o rustls/webpki aceita essa raiz v1 sem ajuste: **nao confirmado** (evidencia indireta: o Irelia usa essa raiz como unica trust anchor). Observacao lateral, sem alteracao feita: `daemon/src/draftsage/lcu/session.py` desliga `check_hostname`, o que nao seria necessario pelo teste OpenSSL; o `ssl` do Python com a checagem ligada nao foi testado.

### 5.3 Alternativas nativas (nao recomendadas)

| Framework | Versao | Licenca | Avaliacao |
|---|---|---|---|
| egui/eframe | 0.38.1 | MIT OR Apache-2.0 | Immediate mode; bom para ferramenta, fraco para UI rica de client de jogo |
| Slint | 1.19.1 | GPL-3.0-only OR LicenseRef-Slint-Royalty-free-2.0 OR LicenseRef-Slint-Software-3.0 | Unico 1.x; termos royalty-free nao confirmados |
| Dioxus | crate `dioxus` 0.7.10 (0.7.12 so no `dioxus-cli` e na tag GitHub; o crate 0.7.12 nao foi publicado) | MIT OR Apache-2.0 | Desktop baseado em webview (wry, nao reverificado); perderia o painel Preact |
| Iced | 0.14.0 (2025-12-07) | MIT | 0.x, sem release estavel ha cerca de 1 ano |

Todas exigiriam reescrever a UI inteira sem ganho claro. A comparacao de custo frente a Tauri + painel e avaliacao, nao medicao.

---

## 6. Riscos e politicas

### 6.1 Politica da Riot para a LCU

- "This service is not officially supported for use with third party applications." e "We provide no guarantees of full documentation, service uptime, or change communication for unsupported services." Pede registro da aplicacao no Developer Portal com os endpoints usados (https://developer.riotgames.com/docs/lol).
- General Policies (https://developer.riotgames.com/policies/general, "LAST UPDATED: MAY 29, 2025"): registro obrigatorio "If your product utilizes the League Client API"; "Products should not remove game decisions"; "Products cannot create an unfair advantage"; "Products cannot de-anonymize players"; penalidade "suspension or cancellation of your API access or legal recourse". A pagina nao fala em client alternativo, injecao nem overlay. A politica especifica de LoL (https://developer.riotgames.com/policies/lol) deu 404: **nao confirmada**.
- Historico DevRel: 2018 (https://riotgames.com/en/DevRel/league-client-apis-policy-update), 2019 com "approved list" de endpoints e bloqueio da Coreia (https://www.riotgames.com/en/DevRel/changes-to-the-lcu-api-policy), revisao em 2019 (https://riotgames.com/en/DevRel/new-league-client-api-policy). Se a lista e o bloqueio KR ainda valem: **nao confirmado** (o projeto ja bloqueia automacoes em KR).
- hextechdocs: a API "may change or disappear at any point" (https://hextechdocs.dev/getting-started-with-the-lcu-api/).
- Nenhuma regra publicada proibe ou permite substituir a janela oficial (nao confirmado em nenhum sentido).

### 6.2 Apps de terceiros, Vanguard e memoria

- Pagina de apps de terceiros (2025-02-10, https://support.riotgames.com/en-us/riot/events/third-party-applications): condena botting, scripting, revelar informacao ofuscada, decidir pelo jogador, skin hacks; uso "consistent, blatant" leva a ban permanente; nao trata de interface alternativa.
- Vanguard monitora adulteracao do processo assinado do jogo; nao cita a LCU nem a UX (https://www.leagueoflegends.com/en-us/news/dev/dev-vanguard-x-lol/).
- Desde 2026-10-06 a Riot bloqueia por padrao acesso a memoria do jogo por apps desconhecidos; "This change does not result in bans by itself" (https://support.riotgames.com/en-us/riot/performance/game-memory-access-removed-for-third-party-apps). Nao se aplica a LCU. O projeto ja nunca toca `League of Legends.exe`.

### 6.3 Pengu e injecao

Nao ha declaracao da Riot sobre o Pengu Loader (nao confirmado). Na issue https://github.com/PenguLoader/PenguLoader/issues/108 um mantenedor disse que a injecao "may be considered" cheating pelo Vanguard e outro que injetar na UX e "totally safe" (opinioes); um usuario relatou ban em 2024-05-21 desenvolvendo auto-accept/auto-pick, causa nao confirmada.

### 6.4 Casos documentados

| Data | Caso | Fonte |
|---|---|---|
| 2017 | LeagueSharp: acordo de US$ 10 milhoes | https://www.pcgamer.com/riot-awarded-10-million-in-in-leaguesharp-lawsuit-settlement |
| 2021 | Chronoshift: carta do juridico (detalhe sobre "modified game clients" nao confirmado) | https://www.pcgamer.com/riot-shuts-fan-made-league-of-legends-legacy-project-denies-complaints-of-extortion |
| 2022 (12.22) | Apps de champ select obrigados a remover nomes e stats | https://devtrackers.gg/leagueoflegends/p/749a443a-apps-that-reveal-player-names-or-stats-in-champ-select-need-to-remove-these-informations-starting-patch-12-22 |
| 2023 | Recon Bolt (Valorant): cease and desist; APIs usadas nao confirmadas | https://www.techradar.com/gaming/consoles-pc/riot-just-shut-down-a-community-favorite-valorant-app-and-some-are-saying-good-riddance |
| 2024-05 | Bans temporarios de lobby revealers; "Scripting bans are still permanent on first infraction" | https://earlygame.com/news/lol/lol-riot-clarifies-stance-on-lobby-revealers-amidst-current-account-ban-wave |

Nao foi encontrado caso de ban ou cease and desist por interface alternativa sobre a LCU, por injecao de UI na UX ou por uso de leitura da LCU. A busca no repo github/dmca nao achou avisos sobre ferramentas de client (a busca de codigo do GitHub e limitada).

### 6.5 Novo client em 2027

- Engadget, 2025-12-19: "a brand new around-game client that's fully integrated with the in-game experience" (https://www.engadget.com/gaming/a-total-league-of-legends-revamp-is-coming-in-2027-130000644.html).
- Inven Global, 2026-11-14: "Next year, we're releasing a modernized client", detalhes em janeiro de 2027 (https://www.invenglobal.com/articles/28592/riot-games-unveils-new-league-of-legends-client-new-dawn).
- FAQ do Riot Client: "the new League of Legends client rolls out in 2027" (https://support.riotgames.com/en-us/riot/client/riot-client-faq).

Nao confirmado se LCU, lockfile, CEF, WAMP e injecao na UX continuam. E o maior risco para a variante B, para o daemon e para o painel.

### 6.6 Matriz

| Risco | Variante A | Variante B | Painel atual (Pengu/injetor) |
|---|---|---|---|
| ToS | Violacao literal (3.1, 7.1 item 11) | Area cinzenta: depende de "authorized"; registro no portal reduz | Area cinzenta; injecao fora de mecanismo aprovado |
| Juridico | Alto (precedentes) | Baixo, sem precedente | Baixo, sem precedente |
| Ban | Alto e nao mensuravel | Medio, mal definido; alto se automatizar decisoes ou revelar jogadores | Medio, relato isolado sem causa confirmada |
| Quebra por patch | Muito alto | Alto (toda a superficie da LCU) | Medio (parte da LCU + DOM) |
| Novo client 2027 | Irrelevante (ja inviavel) | Alto | Alto |
| Segredos | - | `command-line-args` e log do UX expoem tokens e senha em claro; nao logar nem exibir | Idem |

Mitigacoes que valem para qualquer caminho: registrar o produto no Developer Portal com os endpoints; nao automatizar decisoes de jogo por padrao (regra ja presente na spec 00); nao revelar informacao ofuscada; nao ler memoria; nao usar assets de forma indevida; tratar `command-line-args`, lockfile e logs do UX como segredo.

---

## 7. Arquitetura proposta e plano (condicional)

Este plano so deve ser executado se os gatilhos da secao 7.3 forem cumpridos. Ate la, nenhum codigo Rust entra no repositorio.

### 7.1 Arquitetura

```
  draftsage-shell.exe (Tauri 2.13.1, Rust fino)
    janela WebView2 (origem http://tauri.localhost)
      painel Preact (mesmo bundle index.js, HostAdapter kind "tauri")
        --HTTP/WS 127.0.0.1:48410/v1 + Bearer--> daemon
    lado Rust: janela, tray opcional, updater, sidecar do daemon,
               script de inicializacao que define window.__draftsageHost
                     |
                     v
  draftsage.exe (daemon Python, sem mudanca de papel)
    lcu/ (ClientWatch, REST + WAMP, riotgames.pem), core/, features/, builds/, llm/
    API /v1 (REST + WS /v1/events), bridge.json, token
    NOVO: rotas de proxy/controle da UX e leitura de telas
                     |
                     v  REST + WAMP
  LeagueClient.exe (backend Riot, intocado) -> LeagueClientUx.exe (mantida viva e minimizada)
```

Decisoes:

- **Daemon continua o unico cliente da LCU** (C-24, PolicyGuard, pipeline Proposal -> Validator -> Executor). A casca Rust nao fala com a LCU. Evita duplicar a camada LCU em duas linguagens.
- **Painel reaproveitado**: novo host `tauri` no `HostAdapter` (`painel/src/host/adapter.ts`), que hoje aceita `kind: "pengu" | "draftsage"`. Pontos a adaptar: `lcuFetch` (hoje `fetch(path)` relativo, que no Tauri cairia em `http://tauri.localhost`) e `observeLcu` (depende de `ctx.socket` do Pengu) passam a usar o daemon. `getBridgeConfig()` mantem o formato `{baseUrl, token}` de C-09, com a casca lendo `bridge.json` (C-07) e injetando no script de inicializacao.
- **API `/v1`, compativel (minor 1.x, C-11)**: novas rotas aditivas, por exemplo `GET /v1/lcu/{path}` com allowlist de leitura para as telas, `GET /v1/lcu/assets/{path}` para `lol-game-data` com cache, e `POST /v1/system/ux` (`minimize|show`). Escritas continuam passando pelo PolicyGuard; nada de loja com dinheiro real.
- **CORS (C-12)**: a regex `^https://127\.0\.0\.1:\d+$` precisa aceitar a origem do Tauri (`http://tauri.localhost`). Mudanca de contrato que deve entrar na spec 00.
- **UX oficial viva e minimizada** como padrao. `kill-ux` e interceptacao via IFEO ficam fora ate um spike provar o lancamento com UX morta. Modo `tauri` coexistente com `pengu`/`injector` (`[system].mode` ganharia um valor, decisao da spec 04).
- **Escopo de telas da v1 da casca**: lobby, fila/ready check, champ select, runas, itens, perfil/ranked, amigos (leitura), historico. Loja, eventos, home, clash, TFT e voz abrem a UX oficial (`ux-show`).

### 7.2 Plano em etapas

| Etapa | Conteudo | Criterio de saida | Estimativa |
|---|---|---|---|
| E0. Gate | Avaliar o anuncio do novo client (janeiro de 2027); registrar o produto no Developer Portal | LCU mantida no novo client ou prazo de troca conhecido | 1 dia apos o anuncio |
| E1. Spikes | (a) lancamento de partida com UX minimizada e com UX morta (em conta de teste, Practice Tool); (b) `--headless` na versao atual; (c) rustls com `riotgames.pem` v1; (d) Tauri hello world com o painel e medida do instalador | Respostas registradas na spec 00 secao 11 | 3 a 5 dias |
| E2. Casca minima | Projeto Tauri, sidecar do daemon, host `tauri` no HostAdapter, CORS, `getBridgeConfig` | Painel atual roda na janela Tauri falando com o daemon | 1 a 2 semanas |
| E3. Rotas de tela no daemon | Proxy de leitura com allowlist, assets com cache, controle de UX | Testes com FakeLcu e contra o client real | 1 a 2 semanas |
| E4. Telas do fluxo de jogo | Lobby, fila, ready check, champ select (com builds e sugestoes existentes) | Uma partida custom completa sem abrir a janela oficial (UX minimizada) | 3 a 5 semanas |
| E5. Telas secundarias | Perfil, ranked, amigos, historico, runas e itens como telas proprias | Paridade de leitura dessas telas | 2 a 4 semanas |
| E6. Empacotamento | NSIS, assinatura (decisao V-10/Q-01), updater, integracao com o instalador da spec 04 | Instalacao em VM limpa | 1 a 2 semanas |

Total estimado: cerca de 9 a 16 semanas de trabalho de uma pessoa, sem contar redesign visual e retrabalho por mudancas da LCU a cada patch. Estimativa por julgamento, sem medicao.

### 7.3 Gatilhos para retomar

1. O novo client de 2027 mantem LCU, lockfile e WAMP (ou o prazo de convivencia e longo).
2. O spike E1(a) confirma que o jogo e lancado com a UX minimizada sem efeito colateral.
3. Existe necessidade de produto que o painel dentro do client nao atende (por exemplo, usar o draftsage fora da janela oficial ou sem injecao).

Se algum gatilho falhar, a decisao vira "nao fazer".

---

## 8. Itens nao confirmados (consolidado)

- Lancamento do jogo com a UX morta; efeito dos timers "show-ux" e do `ShowMain` no ReadyCheck sem UX.
- `--headless` e `--mode unattended` na 16.24.
- Ligacao entre `kill-and-restart-ux` e `ux-crash-count`; se o restart gera telemetria.
- Causa do "Failed to kill the UX process." (provavel interferencia do Pengu).
- Escritas por tela alem das ja verificadas na V-05; cobertura efetiva por tela.
- Webview/iframe da loja e do PMC.
- Rustls com a raiz X.509 v1; assinaturas exatas do `tokio-tungstenite` 0.30 para TLS customizado.
- Tamanho real do instalador Tauri; termos da licenca Slint royalty-free.
- Wintermint: data exata e motivo em fonte primaria; contratacao da autora.
- Motivo do fim do Seraphine, KBotExt, league-connect e Sightstone fork.
- Politica especifica de LoL no Developer Portal; "approved list" e bloqueio KR atuais; posicao oficial sobre Pengu e sobre substituir a UX.
- Protocolos remotos atuais de plataforma; termo "ledge"; aprovacao de RSO para terceiros.
- Continuidade da LCU, do CEF e da injecao no novo client de 2027.

---

## Fontes

Locais (2026-12-22): lockfile; `Get-CimInstance Win32_Process`; registro IFEO de `LeagueClientUx.exe`; `GET /help?format=Full`, `/help?target=...&format=Console`, `/riotclient/*`, `/lol-*` em `https://127.0.0.1:<porta>`; logs em `C:\Riot Games\League of Legends\Logs\LeagueClient Logs\`; `Plugins\plugin-manifest.json`; `openssl s_client` e `openssl x509` contra a LCU e o `riotgames.pem`; `painel/src/host/adapter.ts`, `painel/package.json`, `daemon/src/draftsage/config/settings.py`, `daemon/src/draftsage/lcu/session.py`.

GitHub (`gh repo view`, `gh api`, `gh search repos`, `gh search code`, `gh release list`): todos os repositorios das tabelas da secao 2, mais https://github.com/Hi-Ray/LCU-Arguments, https://github.com/dysolix/hasagi-types, https://github.com/MingweiSamuel/lcu-schema, https://github.com/techchrism/valorant-api-docs, https://github.com/floxay/python-riot-auth, https://github.com/Bbalduzz/PyRiotAuth, https://github.com/HeyM1ke/ValorantClientAPI, https://github.com/LeagueSandbox/GameServer, https://github.com/PenguLoader/PenguLoader/issues/108, https://github.com/RiotGames/developer-relations/issues/748, https://github.com/giorgi-o/CrossPlatformPlaying/wiki/Riot-Games, https://github.com/CommunityDragon/awesome-league, https://github.com/Hi-Ray/awesome-lcu.

crates.io: `https://crates.io/api/v1/crates/<nome>` e `/versions` para tauri, tauri-cli, tauri-bundler, wry, webview2-com, tauri-plugin-*, eframe, egui, slint, dioxus, dioxus-cli, iced, irelia, shaco, league-client, league-link, rusty-lcu, uggo-lol-client, league-client-connector, lcu, tokio, tokio-tungstenite, rustls, rustls-pki-types, rustls-pemfile, native-tls, reqwest, sysinfo, serde_json; buscas `https://crates.io/api/v1/crates?q=lcu` e `?q=league client`; https://docs.rs/crate/rusty-lcu/0.1.0, https://docs.rs/crate/league-link/0.1.0, https://docs.rs/crate/league-client/latest/source/README.md, https://docs.rs/crate/league-client-connector/0.1.0.

Riot: https://developer.riotgames.com/docs/lol, https://developer.riotgames.com/league-client-apis.html, https://developer.riotgames.com/policies/general, https://developer.riotgames.com/policies/lol (404), https://www.riotgames.com/en/terms-of-service, https://riotgames.com/en/DevRel/league-client-apis-policy-update, https://www.riotgames.com/en/DevRel/changes-to-the-lcu-api-policy, https://riotgames.com/en/DevRel/new-league-client-api-policy, https://support.riotgames.com/en-us/riot/events/third-party-applications, https://support.riotgames.com/en-us/riot/performance/game-memory-access-removed-for-third-party-apps, https://support.riotgames.com/en-us/riot/client/riot-client-faq, https://support.riotgames.com/en-us/riot/account/logging-into-the-riot-client-with-a-qr-code, https://support-developer.riotgames.com/hc/en-us/articles/22801670382739-RSO-Riot-Sign-On (403), https://www.leagueoflegends.com/en-us/news/dev/dev-vanguard-x-lol/, https://www.riotgames.com/en/news/architecture-league-client-update, https://technology.riotgames.com/node/40 (504), https://www.riotgames.com/en/news/riot-messaging-service, https://technology.riotgames.com/node/58 (504), https://technology.riotgames.com/node/10, https://technology.riotgames.com/node/21.

Documentacao comunitaria: https://valapidocs.techchrism.me/, https://valapidocs.techchrism.me/endpoint/auth-request, https://techchrism.github.io/valorant-api-docs/common-components.html, https://riot-api-libraries.readthedocs.io/en/latest/lcu.html, https://hextechdocs.dev/getting-started-with-the-lcu-api/, https://awesome.ecosyste.ms/api/v1/projects/github.com%2FBlossomiShymae%2FNeedlework.

Tauri: https://v2.tauri.app/distribute/windows-installer/, https://v2.tauri.app/distribute/sign/windows/, https://v2.tauri.app/concept/size/, https://docs.rs/tauri-utils/latest/tauri_utils/config/struct.WindowConfig.html, https://dev.to/levminer/tauri-vs-electron-real-world-application-eah, https://dev.to/demonazgh/i-rewrote-my-electron-app-in-tauri-and-cut-the-installer-from-120mb-to-8mb-heres-what-actually-40lh.

Juridico: https://www.law.cornell.edu/uscode/text/17/1201, https://cyber.harvard.edu/people/tfisher/IP/2005_Blizzard.pdf, https://www.eff.org/files/filenode/Blizzard_v_bnetd/20050112_opening_brief_of_defendants.pdf, https://www.govinfo.gov/content/pkg/USCOURTS-ca9-09-16044/pdf/USCOURTS-ca9-09-16044-0.pdf, https://www2.camara.leg.br/legin/fed/lei/1998/lei-9609-19-fevereiro-1998-364738-publicacaooriginal-1-pl.html, https://www.ie.ufrj.br/images/IE/PPED/Dissertacao/2015/Luca%20Schirru.pdf.

Imprensa: https://www.millenium.org/news/395380.html, https://www.millenium.gg/noticias/50405.html, https://cinemablend.com/games/League-Legends-Developer-Don-t-Call-Us-Greedy-61339.html, https://www.pcgamer.com/riot-awarded-10-million-in-in-leaguesharp-lawsuit-settlement, https://www.pcgamer.com/riot-shuts-fan-made-league-of-legends-legacy-project-denies-complaints-of-extortion, https://devtrackers.gg/leagueoflegends/p/749a443a-apps-that-reveal-player-names-or-stats-in-champ-select-need-to-remove-these-informations-starting-patch-12-22, https://www.techradar.com/gaming/consoles-pc/riot-just-shut-down-a-community-favorite-valorant-app-and-some-are-saying-good-riddance, https://pcgamer.com/riot-cracks-down-on-valorant-app-that-gives-players-a-significant-advantage-before-the-match-even-begins-its-hard-to-describe-how-disappointed-i-am, https://earlygame.com/news/lol/lol-riot-clarifies-stance-on-lobby-revealers-amidst-current-account-ban-wave, https://www.engadget.com/gaming/a-total-league-of-legends-revamp-is-coming-in-2027-130000644.html, https://www.invenglobal.com/articles/28592/riot-games-unveils-new-league-of-legends-client-new-dawn.

## Nota de metodologia

Pesquisa feita em 2026-12-22 por um workflow com 5 dimensoes independentes (projetos existentes, viabilidade da variante B, variante A, stack Rust, politicas e riscos), cada uma seguida de verificacao adversarial que reexecutou comandos e conferiu fontes. Afirmacoes refutadas foram corrigidas (lista de crates Rust, "Irelia unico mantido", premissa de que a UX so carrega frames locais, contratacao da autora do Wintermint, tratamento de `GAME_COMPLETED`, mascaramento de `command-line-args`). Afirmacoes sem evidencia suficiente aparecem como "nao confirmado". Os testes locais foram somente leitura, com uma excecao (`POST /riotclient/kill-and-restart-ux`); nao houve fila, aceite de partida, `kill-ux`, alteracao de conta nem requisicoes aos servidores da Riot. Estimativas de esforco e avaliacoes de dificuldade sao julgamento, nao medicao.
