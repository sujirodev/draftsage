# TFT standalone: o que e, APIs, politica e como o draftsage pode cobrir

Pesquisa de 2026-12-22. Nada aqui e parecer juridico. Cada afirmacao traz a fonte ou a marca "verificado nesta maquina" (leitura de arquivos de texto, logs e GETs no Riot Client local API, sem abrir, anexar ou injetar em nenhum processo do TFT ou do jogo). O que nao tem fonte primaria esta marcado como **nao confirmado**.

## Resumo

- O TFT saiu do client do League: virou um jogo separado em Unreal Engine, lancado pelo Riot Client como produto `teamfighttactics`, patchline `live` (e `pbe`). O client standalone de PC chegou com o patch 18.6 (inicio de novembro de 2026). O client do League ainda lista filas de TFT como `Available`.
- O TFT novo carrega o SDK interno `RiotGamesApi` (o mesmo que esta por tras do Riot Client) e um plugin `RGIRemotingServer`, mas **nao ha documentacao** de uma API local para terceiros nele, e a porta 2999 (Live Client Data) **nao foi confirmada** no client novo (o unico teste publico, no servidor chines, diz que nao existe).
- O Riot Client local API mostra o TFT como produto (metadados, elegibilidade, estado de patch, sessao de produto com `phase`), mas nada de fila, partida ou tabuleiro.
- Politica: estatistica agregada e plano estatico pre-jogo sao permitidos; durante a partida (incluindo a tela de carregamento) e proibido scouting, rastrear ou prever oponentes, estatistica do lobby e recomendacao que se ajusta ao que acontece. Desde 2026-10-06 a Riot bloqueia acesso a memoria do jogo para apps desconhecidos.
- Caminho seguro para o draftsage: janela propria (WebView2) fora do jogo, alimentada pelo daemon, com conteudo de pre-jogo e pos-jogo; dentro da partida, no maximo o mesmo plano estatico escolhido antes, sem ler nada do jogo.

---

## 1. O que e o TFT standalone

### Anuncio e datas

| Fato | Fonte |
|---|---|
| Em junho de 2026 a Riot anunciou a migracao do TFT do motor Hextech (o do League) para Unreal Engine, comecando no Set 18, e um client dedicado de PC. | FAQ oficial "TFT Unreal Engine Migration" (support.riotgames.com, 19/06/2026); Inven Global; esports.gg |
| FAQ oficial: PBE do Set 18 em 28/07/2026; PBE do client novo em 14/09; "The new dedicated PC client should launch a few weeks after the migration on November 3rd." | FAQ oficial |
| O client standalone entrou no patch 18.6 (3 ou 4 de novembro de 2026, conforme a fonte); a Coreia teve adiamento. Primeira versao focada em estabilidade; leaderboards voltam no 18.7; Set 19 em 01/12/2026 (19.1). | Strafe, TFTSense, patched.gg, gameleap (secundarias; a pagina oficial das notas 18.6 nao abriu para o fetch) |
| Plataformas do produto `teamfighttactics.live`: `win`, `mac`, `ios`, `android`. | Verificado nesta maquina: `GET /product-metadata/v2/products/teamfighttactics` no Riot Client local API (`available_platforms`) |
| RP continua compartilhado entre LoL e TFT no PC; progressao cruzada mantida "por enquanto". | FAQ oficial |

### Como e lancado (verificado nesta maquina)

- Instalacao: `C:\Riot Games\Teamfight Tactics\Live` (`product_install_full_path` em `C:\ProgramData\Riot Games\Metadata\teamfighttactics.live\teamfighttactics.live.product_settings.yaml`).
- Produto `teamfighttactics`, patchlines `live` e `pbe`; `client_product_type = riot_game`; `primary_executable = TFTClient.exe` (o binario real e `TFT\Binaries\Win64\TFTClient-Win64-Shipping.exe`); `rso_client_id = teamfighttactics-client`.
- Comando de lancamento registrado no log do Riot Client: `riotclient://product/launch/v1/teamfighttactics/live`.
- Argumentos que o Riot Client passa ao jogo (metadados do produto): `-riotgamesapi-patchline-id={patchline-id}`, `-riotgamesapi-settings={settings-token}`, `-culture={locale}`.
- Dependencia declarada no estado de patch: `vanguard` (`GET /rnet-product-registry/v4/patch-states/products/teamfighttactics/patchlines/live`). O log do Riot Client tambem mostra `vanguard: Per-product vanguard check for teamfighttactics`. Ou seja, o TFT novo roda sob o Vanguard, como o League.
- Versao no manifesto local (`CoreSDK\Plugins\Runtime\RGIPatchlineData\Resources\patchline_manifest.json`): `rls-19.2.0.6179554.Set19.Shipping.live`.
- Dados por usuario: `%LOCALAPPDATA%\TFT\Saved\` (Unreal: `Logs\TFT.log`, `Config\WindowsClient\GameUserSettings.ini`, `Crashes\`) e `%LOCALAPPDATA%\Riot Games\Teamfight Tactics\` (config e cache do SDK Riot).
- Observacao: no momento da consulta, `patch-states` respondia `combined_patch_state: not_installed` com `patch_requested: true`, apesar dos 15,9 GB no disco, e o unico `TFT.log` (22/12 17:49) termina com `FThreadHeartbeat::OnHang` e saida. Para deteccao, nao confie so no estado de patch.

### O client do League ainda tem TFT?

- **Sim, as filas continuam no LCU** (verificado nesta maquina, `GET /lol-game-queues/v1/queues` no client do League 16.24 aberto): 24 filas com `gameMode = TFT`, entre elas `1090 NORMAL_TFT`, `1100 RANKED_TFT`, `1160 RANKED_TFT_DOUBLE_UP`, `6110 SET_REVIVAL_TFT` ("Conjunto 17 (Normal)") e `1220 PVE_PUZZLE_TFT` com `queueAvailability = Available`.
- **Nao confirmado**: se entrar nessas filas pelo client do League abre o jogo antigo (Hextech) ou faz a ponte para o TFT novo. A Strafe diz que ha um botao unico para alternar entre TFT e League; a FAQ oficial diz que quem baixa o League baixa o TFT junto. Isso precisa ser testado com uma partida real (fora do escopo desta pesquisa).

---

## 2. APIs locais para apps de terceiros

### O que foi verificado

| Interface | Situacao | Evidencia |
|---|---|---|
| **Riot Client local API** (lockfile em `%LOCALAPPDATA%\Riot Games\Riot Client\Config\lockfile`, HTTPS + Basic `riot:<senha>`, WAMP) | Funciona e conhece o produto TFT. Mostra metadados, elegibilidade, estado de patch e a **sessao do produto** (`phase`). Nao mostra fila, lobby, partida, tabuleiro. | Verificado nesta maquina (GETs abaixo) |
| **LCU do League** (`lockfile` do League) | Continua expondo filas de TFT (`/lol-game-queues/v1/queues`). Se o gameflow do LCU acompanha partidas do TFT novo: **nao confirmado**. | Verificado nesta maquina (so a lista de filas) |
| **API local no proprio TFT client** | **Nao documentada, nao confirmada.** O `TFT.log` mostra os plugins `RiotGamesApi`, `RGIRemotingServer`, `RGIOPEndOfGame` e um `lockfile` de integracao em `C:\ProgramData\Riot Games\Metadata\teamfighttactics.live\teamfighttactics.live.lockfile`. Esse arquivo tem 0 bytes; o equivalente do League (`league_of_legends.live.lockfile`) tambem tem 0 bytes com o League aberto, entao e trava de sessao do Riot Client, nao credencial de API. Nenhuma fonte publica descreve porta, rotas ou eventos. | `TFT.log` e listagem de arquivos nesta maquina |
| **Live Client Data API (127.0.0.1:2999)** | **Nao confirmada no client novo.** No TFT antigo (motor do League) a porta respondia com dados de LoL e quase nada de TFT (issues #373 e #865 do `RiotGames/developer-relations`). O unico teste publico do client Unreal (servidor chines, `TFTTencentClient.exe`, 10/12/2026) diz: sem porta TCP em escuta, sem `/liveclientdata`. A doc oficial de TFT no Developer Portal nao cita a 2999. | GitHub `2510765660/n.e.k.o_plugin_neko_tft`; issues Riot citadas |
| **Arquivo de estatisticas de fim de jogo** | Projeto acima (servidor chines) le `%LOCALAPPDATA%\TFT\Saved\Logs\TFTEoGStats.json`, reescrito a cada 30 a 70 s com HP, colocacao e tabuleiro dos 8 jogadores. No client global, o `TFT.log` desta maquina mostra `LogRGIOPEndOfGame: Error: Failed to parse -eogDir command line argument!`, ou seja, o modulo existe e espera um diretorio por argumento. Se o client global grava esse arquivo: **nao confirmado**. Mesmo que grave, ler o tabuleiro dos oponentes durante a partida e scouting (proibido, secao 3). | `TFT.log` nesta maquina; repo citado |
| **Overwolf GEP para TFT** | Overwolf documenta eventos de TFT (board, store, roster, augments, match_info) para o mesmo Game ID do LoL; a pagina e de 2024 e nao fala do client novo. Apps Overwolf como TFT Academy anunciaram suporte ao client standalone em 12/11/2026 (0.9.24). Como o GEP obtem os dados no client novo: **nao confirmado**. | overwolf.github.io; tftacademy.com/overlay/updates |

### GETs feitos no Riot Client local API (somente leitura, sem tokens no relatorio)

Riot Client rodando (PID do `RiotClientServices.exe` no lockfile). `GET /help` lista 1247 funcoes e 104 eventos. Resultados relevantes:

- `GET /product-session/v1/external-sessions` e `/product-session/v1/sessions`: no momento, so `league_of_legends` (`phase: None`) e `riot_client`. O TFT nao estava aberto. O `TFT.log` mostra que, quando o TFT abre, o SDK registra "Session for teamfighttactics.live updated phase from None to Pending", ou seja, uma sessao `teamfighttactics` aparece nesse mesmo endpoint. Cuidado: a resposta inclui `launchConfiguration.arguments` com tokens de autenticacao; o daemon deve descartar esse campo antes de logar.
- `GET /product-metadata/v2/products/teamfighttactics`: metadados completos (acima).
- `GET /product-launcher/v1/products/teamfighttactics/patchlines/live/eligibility`: `true`.
- `GET /rnet-product-registry/v4/patch-states/products/teamfighttactics/patchlines/live`: estado de patch e dependencia `vanguard`.
- `GET /riotclient/region-locale`: `BR1`, `pt_BR`.
- Eventos WAMP uteis para detectar abertura e fechamento sem polling: `OnJsonApiEvent_product-session_v1_external-sessions`, `OnJsonApiEvent_rnet-lifecycle_v1_product-context-phase`.
- Nao existem no Riot Client: fila, lobby, champ select ou gameflow do TFT. A presenca social (`/chat/v4/presences`, `/social/v1/presences/session`) pode carregar o estado do jogo como texto de presenca, mas o formato para o TFT novo **nao foi verificado** (nao li presencas para nao expor dados de amigos).

Ressalva: o Riot Client local API nao e documentado nem suportado pela Riot para terceiros (o mesmo vale para o LCU; a Developer Relations diz que nao e dona dessas APIs). A General Policy pede registro do produto que usa a "League Client API".

---

## 3. Politica da Riot para apps de TFT

### Textos primarios

1. **Developer Portal, docs de TFT** (`developer.riotgames.com/docs/tft`), secao "General Teamfight Tactics Policy" e "Use Cases":
   - "Products cannot display win rates for Legends and Legend-based Augments."
   - "Having a static recommendation for a player pre-game is acceptable"; "Issues arise when the recommendations adjust in real time based on the player's actions in game".
   - Overlays "may not include any real-time data that would improve a player's performance immediately".
   - "Products may not provide information that was not available prior to the game."
   - Durante a partida (inclusive tela de carregamento) nao pode "track your opponent's champions/plays or predict their next plays", nem estatistica agregada do lobby.
   - Estatistica de augments e aceitavel porque esta disponivel antes do jogo.
   - Nao aprovados: "Scouting - tracking the champions opponents have on their boards"; burlar teste de habilidade ("Products cannot bypass a skill test for the player"); informacao dinamica em tempo real; apps que ditam decisoes.
   - Aprovados com chave de producao + RSO: estatisticas do proprio jogador, torneios, revisao de historico, LFG, **overlay com dados estaticos de pre-jogo**. Sem RSO: estatistica agregada (sem jogador especifico) e leaderboards oficiais.
2. **General Policies** (`developer.riotgames.com/policies/general`): "All products must be registered in, and audited by Riot Games through the Developer Portal"; mudancas e features novas tambem passam por auditoria; nao criar vantagem injusta; "Products should increase, and not decrease the diversity of game decisions"; nada de alternativa ao ranked (calculadora de MMR); nao desanonimizar jogadores; proibido anuncio dentro de propriedades da Riot (jogo, loading, Riot Client). Para quem usa a League Client API: registrar o produto.
3. **Third Party Applications** (support.riotgames.com, 10/02/2025): proibido expor informacao oculta, automatizar acoes, "decision-making" (tirar conclusoes pelo jogador durante a partida), alterar o campo de informacao. Uso de app proibido pode render suspensao e perda de recompensas ranqueadas.
4. **Game Memory Access Removed for Third Party Apps** (support.riotgames.com, 29/09/2026): a partir de **06/10/2026** a Riot bloqueia por padrao acesso a memoria do jogo para apps desconhecidos em todos os titulos, TFT incluido. Apps conhecidos tem carencia ate **abril de 2027** para migrar para APIs oficiais. "This change does not result in bans by itself". APIs oficiais (Developer Portal) sao o unico meio permitido de obter dados do jogo.

### Leitura pratica para o draftsage

| Funcao | Status |
|---|---|
| Tier list de composicoes, itens, augments e unidades com placement medio (dados agregados) | Permitido (fora da partida e como referencia estatica) |
| WR de Legends e augments ligados a Legends | Proibido |
| Plano de jogo escolhido antes da partida (comp alvo, itens alvo) exibido igual durante a partida | Permitido (estatico pre-jogo); overlay de pre-jogo exige produto registrado |
| Recomendacao que muda conforme a loja, o tabuleiro, o ouro ou o nivel | Proibido (tempo real, "decision-making") |
| Calculadora de odds de roll alimentada automaticamente pelo estado do jogo | Proibido (dado dinamico em tempo real) |
| Tabela estatica de odds por nivel (a mesma que o jogo mostra) | Zona cinzenta baixa: e informacao publica pre-jogo, mas nao deve ler estado do jogo |
| Scouting, rastrear oponentes, prever proximo oponente, estatistica do lobby | Proibido |
| Revisao pos-jogo com historico (tft-match-v1) | Permitido (com produto registrado e chave adequada) |
| Ler memoria, injetar, anexar ao processo, ler `TFTEoGStats.json` durante a partida | Fora do escopo (bloqueado ou scouting) |

### Como os apps grandes fazem (o que e publico)

- **MetaTFT**: app no Overwolf e tambem versao standalone "Windows, no Overwolf required" (metatft.com/download). Fonte de dados do overlay nao e publica.
- **Mobalytics**: overlay TFT no Overwolf; diz que a versao Overwolf e "completely compliant" com os termos da Riot e que features novas so saem nela.
- **Blitz** e **OP.GG Desktop**: apps standalone que cobrem TFT; metodo de coleta nao publicado.
- **TFT Academy**: overlay via Overwolf; suporte ao client standalone em 12/11/2026; marca "shop markers" e dicas por estagio.
- **TFTSense**: diz ler so a tela ("only what is on your screen, never game memory").
- **tactics.tools**: so site, sem overlay.
- Padrao comum: estatistica agregada vem da Riot API (tft-match-v1 com chave de producao), o app roda fora do processo do jogo, e a parte "ao vivo" ou vem do Overwolf GEP (parceiro com acordo) ou e limitada a conteudo estatico. Se cada um tem aprovacao formal da Riot para cada feature: **nao confirmado** publicamente.

---

## 4. Riot API oficial para TFT

APIs listadas no Developer Portal (`developer.riotgames.com/apis`): `tft-match-v1`, `tft-league-v1`, `tft-summoner-v1` (grupo RSO), `tft-status-v1`, `spectator-tft-v5`. Resumo das rotas segundo a referencia publica (a pagina indice nao lista rotas; detalhes por API):

| API | Fornece |
|---|---|
| `tft-match-v1` | IDs de partida por PUUID e detalhe da partida: por participante colocacao, nivel, ouro restante, ultimo round, augments, traits ativos (com tier), unidades (id, estrelas, itens), companion. Roteamento regional (`americas` para BR). |
| `tft-league-v1` | Ranked: entradas por PUUID, challenger/grandmaster/master, ligas por id, rated ladder do Hyper Roll. |
| `tft-summoner-v1` | Summoner por PUUID e `by-access-token` (RSO). |
| `spectator-tft-v5` | Partida ativa por PUUID e partidas em destaque. Ha bug aberto de 404 para jogador em partida (developer-relations #1195). Usar isso para mostrar o lobby durante a partida seria scouting. |
| `tft-status-v1` | Status da plataforma. |

Requisitos (docs de TFT e General Policies):

- Chave de desenvolvimento expira em 24 h; **chave pessoal** e para projetos pequenos e pessoais; **chave de producao** para produtos publicos, exige produto registrado e aprovado. RSO so com chave de producao.
- "Your API key may not be included in your code, especially if you plan on distributing a binary." Para o draftsage distribuido, isso obriga um backend proprio que guarde a chave e faca proxy e cache.
- Uma chave de producao por produto.
- Static data de TFT esta no Data Dragon do LoL; desde o Set 19.1 (01/12/2026) gerado pelo pipeline Unreal: ids novos (`DA_19_Ahri`), sem spritesheets, `tft-encounters.json` substitui arquivos removidos, locales `el_GR`, `id_ID` e `ro_RO` sairam.

---

## 5. Fontes de dados de meta

| Fonte | O que tem | Acesso por script | Observacoes |
|---|---|---|---|
| **Data Dragon** (Riot) | Catalogo do set: `tft-champion.json`, `tft-trait.json`, `tft-item.json`, `tft-augments.json`, `tft-encounters.json`, etc. Testado: `https://ddragon.leagueoflegends.com/cdn/16.24.1/data/pt_BR/tft-champion.json` 200, 94 entradas com ids `DA_19_*`. Versao em `/api/versions.json`. | Publico, oficial | Sem estatistica. E a fonte certa para nomes e imagens do Set 19. |
| **CommunityDragon** | `https://raw.communitydragon.org/latest/cdragon/tft/<locale>.json` (24 MB). | Publico | Testado hoje: `sets` vai so ate `18`; **o Set 19 nao aparece** (o extrator ainda nao acompanha o pipeline Unreal). Nao usar para o set atual ate isso mudar. |
| **MetaTFT** | Comps com placement medio por cluster, augments, itens. Endpoint interno usado pelo site: `https://api-hc.metatft.com/tft-comps-api/comps_data` (200, `tft_set: TFTSet19`, `queue_id: 1100`, ~3 milhoes de jogos, `avg` = placement medio por cluster). | robots.txt sem restricao | API **nao documentada**; termos de uso para reuso automatizado **nao verificados**. Pedir permissao antes de distribuir. |
| **tactics.tools** | Stats de comps, unidades, itens, augments. | robots.txt aberto; `api.tactics.tools/` responde 404 na raiz | Sem API publica documentada; nao confirmado. |
| **Mobalytics TFT** | Tier lists e guias. | robots.txt: `Disallow: /api/tft` | Nao consumir a API deles. |
| **OP.GG TFT** | `op.gg/tft/meta-trends/comps` (200). | robots.txt permite paginas, bloqueia query strings para bots de busca | Sem API publica de TFT documentada. O draftsage ja usa OP.GG MCP para LoL; cobertura de TFT no MCP **nao verificada**. |
| **Lolalytics** | `lolalytics.com/tft/` responde 404. | n/a | Nao cobre TFT. |
| **Riot API** (`tft-match-v1`) | Dados brutos para montar estatistica propria. | Chave de producao | Caminho mais limpo a longo prazo, mas exige backend, coleta e agregacao. |

---

## 6. Recomendacao de arquitetura

### Principios

- Zero contato com o TFT: nada de injecao, DLL, hook, leitura de memoria, captura de tela do jogo ou leitura de arquivos do jogo durante a partida. O injetor atual (IFEO no `LeagueClientUx.exe`) continua restrito ao League; o TFT e Unreal com `EpicWebHelper.exe` e roda sob Vanguard, e nao ha CEF nosso para reaproveitar.
- Mesma regra de produto da spec 00: nada de automacao dentro da partida.

### Componentes

1. **Daemon (Python, existente)**: novo modulo `tft/`.
   - Deteccao: conectar ao Riot Client local API (lockfile acima), assinar `OnJsonApiEvent_product-session_v1_external-sessions` e tratar sessao com `productId == "teamfighttactics"` (`phase` muda de `None` para `Pending` ao abrir; demais fases **nao confirmadas**). Fallback: lista de processos do Windows procurando `TFTClient-Win64-Shipping.exe` (so enumerar, nunca abrir handle). Descartar `launchConfiguration` antes de logar (tem tokens).
   - Dados: catalogo do Data Dragon por patch (cache em `static\<patch>\tft\`), estatistica agregada de uma fonte autorizada (MetaTFT ou outra com permissao, ou backend proprio sobre `tft-match-v1`).
   - Pos-jogo: historico via backend proprio com chave de producao (a chave nao pode ir no binario).
   - API: rotas novas em `/v1/tft/*` e eventos `tft.session` no WS, seguindo o C-00 (`snake_case`).
2. **Janela propria "TFT companion"**: reaproveitar o bundle Preact do painel num WebView2.
   - Opcao recomendada: **pywebview** (backend EdgeChromium/WebView2) iniciado pelo proprio `draftsage.exe`, que ja e Python. Sem toolchain nova, WebView2 ja vem no Windows 11, o painel fala com o daemon pelo mesmo HTTP/WS + Bearer.
   - Alternativa: Tauri 2 (WebView2, binario pequeno), se o projeto quiser um launcher nativo; custo e adicionar Rust ao build.
   - A janela e uma janela comum do Windows. Modo "compacto sempre no topo" so funciona com o jogo em janela ou sem borda e deve mostrar apenas o plano estatico. Sem click-through e sem desenhar sobre o jogo, para nao parecer overlay de terceiros.
   - Para o League, o painel continua dentro do client; para o TFT nao ha client CEF onde entrar, entao a janela propria e o unico caminho sem injecao.

### O que fazer em cada momento

| Momento | Pode | Nao pode |
|---|---|---|
| Antes (client do TFT aberto, sem partida; ou sem o jogo) | Tier list de comps com placement medio, guia de itens e augments, escolha de "comp alvo" e "itens alvo", notas do usuario, sugestao via Claude sobre o meta (explicacao, nao decisao). | WR de Legends e augments de Legend. |
| Durante a partida | Mostrar o plano que o jogador escolheu antes, sem mudar sozinho; tabela estatica de referencia (recipes de itens, odds por nivel publicadas). | Ler estado do jogo, reagir a loja ou tabuleiro, odds automaticas, scouting, oponente provavel, stats do lobby, spectator API. |
| Depois | Revisao da partida (colocacao, comp final, augments, itens) via tft-match-v1 pelo backend; comparacao com o meta; explicacao via Claude. | Desanonimizar jogadores ocultos; calculadora de MMR. |

Como o daemon nao le o jogo, "durante a partida" so e identificado pela sessao do produto e, quando confirmado, pela fase da sessao. Nao ha necessidade de detectar mais que isso.

### Riscos

- **Vanguard**: o TFT declara dependencia `vanguard`. Qualquer interacao com o processo do jogo (injecao, handle, leitura de memoria, hook de render) e bloqueada desde 06/10/2026 e pode gerar acao na conta. A arquitetura acima nao toca o processo. Enumerar processos e usar o Riot Client local API e o que launchers e apps de terceiros fazem hoje, mas o Riot Client local API tambem nao e suportado oficialmente; pode mudar sem aviso.
- **Politica**: recomendacao que se adapta ao estado do jogo e o ponto mais facil de cruzar a linha. Manter o modo "durante" congelado no plano pre-jogo. Produto que mostra overlay de pre-jogo ou usa RSO precisa de registro e aprovacao no Developer Portal; a General Policy pede auditoria de cada feature nova.
- **Dados de terceiros**: endpoints internos de MetaTFT e outros podem mudar ou bloquear; sem permissao, nao distribuir consumo automatizado. Mobalytics proibe `/api/tft` no robots.
- **Chave da Riot**: nao pode ir no instalador; exige backend com custo e manutencao. Sem ele, o pos-jogo fica limitado.
- **Client novo instavel**: o log local mostra travamento (`OnHang`) e o estado de patch inconsistente; o Riot Client local API pode mudar entre patches.
- **Ban**: nenhuma fonte primaria cita ban por usar janela externa com dados estaticos. O risco cresce com automacao, leitura do jogo e informacao em tempo real.

### Pontos a confirmar com o TFT aberto (sem tocar no processo)

1. Quais `phase` a sessao `teamfighttactics` assume no `product-session` (lobby, fila, partida, fim).
2. Se aparece credencial de API local do TFT (arquivo `lockfile` com conteudo em `C:\Riot Games\Teamfight Tactics\Live` ou `%LOCALAPPDATA%\Riot Games\Teamfight Tactics`) e se a Riot documenta isso para terceiros. Sem documentacao, nao usar.
3. Se a fila de TFT no client do League abre o client novo.
4. Se a presenca do proprio jogador no Riot Client expoe o estado do TFT.

## Fontes

- FAQ oficial da migracao: https://support.riotgames.com/en-us/tft/client/tft-unreal-engine-migration-faq
- Game Memory Access Removed for Third Party Apps: https://support.riotgames.com/en-us/riot/performance/game-memory-access-removed-for-third-party-apps
- Third Party Applications: https://support.riotgames.com/riot/events/third-party-applications
- Developer Portal, docs de TFT: https://developer.riotgames.com/docs/tft
- General Policies: https://developer.riotgames.com/policies/general
- Lista de APIs: https://developer.riotgames.com/apis
- Issues developer-relations: https://github.com/RiotGames/developer-relations/issues/373 , https://github.com/RiotGames/developer-relations/issues/865 , https://github.com/riotgames/developer-relations/issues
- Teste do client Unreal (servidor chines): https://github.com/2510765660/n.e.k.o_plugin_neko_tft
- Overwolf TFT: https://overwolf.github.io/api/live-game-data/supported-games/teamfight-tactics
- TFT Academy overlay changelog: https://tftacademy.com/overlay/updates
- MetaTFT download: https://www.metatft.com/download
- Mobalytics desktop: https://mobalytics.gg/tft/glp/desktop-upgrade
- TFTSense (apps com e sem Overwolf): https://tftsense.gg/study-hall/tft-overlay-without-overwolf/
- Strafe (18.6 e roadmap): https://www.strafe.com/news/read/tft-gets-its-own-client-as-riot-addresses-ongoing-issues/
- Inven Global (anuncio): https://www.invenglobal.com/articles/22809/teamfight-tactics-announces-move-to-unreal-engine
- esports.gg (Set 18 e Unreal): https://esports.gg/news/teamfight-tactics/tft-unreal-engine-set-18/
- Data Dragon: https://ddragon.leagueoflegends.com/api/versions.json
- CommunityDragon TFT: https://raw.communitydragon.org/latest/cdragon/tft/en_us.json
