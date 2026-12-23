# Spec 05: Matchup na champ select (oponente provavel, runas e arsenal com WR)

Versao: 1.0 (2026-12-22). Dono: etapa 1 (daemon) para dados, estado e API; etapa 2 (painel) para o card de matchup. Contratos que cruzam etapas estao no `00-visao-geral.md` (C-27 a C-30); quando houver divergencia, vale o 00.

Base verificada: requisicoes reais em 2026-12-22 (patch 16.24), no maximo 1 req/s por dominio, User-Agent identificavel. Fixtures reduzidas em `daemon/tests/fixtures/matchup/<fonte>/`. Tudo que nao foi verificado esta marcado como "a verificar" e listado na secao 11.

---

## 1. Objetivo e escopo

### 1.1 Objetivo

Na champ select, descobrir contra quem o jogador vai jogar na rota e mostrar, para esse matchup:

1. a probabilidade de cada campeao inimigo (pickado ou em hover) ir na rota do jogador (`assignedPosition`);
2. para o oponente mais provavel: opcoes de paginas de runas com taxa de vitoria (WR) e numero de partidas **nesse matchup**, clicaveis para aplicar na pagina `[draftsage]`;
3. um "arsenal" (build de itens) do matchup em ordem de compra, com WR e partidas por slot, aplicavel como item set.

Tudo por HTTP a partir do daemon, sem navegador.

### 1.2 Escopo

- Daemon: preditor de rota do time inimigo, cadeia de fontes de matchup com breaker e cache SQLite, fatia `matchup` do estado, rotas `/v1/matchup*`, import de runas e item set do matchup pelo pipeline existente (Proposal -> Validator -> Executor, PolicyGuard sem mudanca).
- Painel: card de matchup (lista de oponentes com %, opcoes de runas com WR, arsenal em ordem com WR, botoes de aplicar, fixar oponente).

### 1.3 Fora de escopo

- Qualquer leitura ou acao dentro da partida, lobby reveal, nomes de jogadores inimigos. O estado continua sem nomes, `puuid` ou `summonerId`.
- Ordem de skills e feiticos do matchup (as fontes trazem; fica para depois, Q-M7).
- Lista completa de counters por rota para sugerir pick (Lolalytics `ep=counter` serve, mas e outro recurso; Q-M8).
- Contornar Cloudflare challenge (u.gg, metasrc, leagueofgraphs). Nao se tenta.
- Fora de Summoner's Rift (ARAM, ARAM: Desordem, Arena, `outro`; AJ-25, 00-visao-geral secao 5.1): a feature fica inerte (`status: "unsupported_queue"`, com `mode` na fatia), sem rota atribuida, manual ou inferida; `position_of` devolve nulo, entao sugestoes e import tambem nao usam rota.

---

## 2. Requisitos

### 2.1 Requisitos funcionais

| ID | Requisito |
|---|---|
| RF-M01 | Ler da fatia `champ_select` a minha rota (`my_position`: `assignedPosition` em fila com rota atribuida; nas demais, a escolhida no painel por `POST /v1/matchup/pin` com `position` e, sem ela, `assignedPosition`; sem as duas, a rota principal do meu campeao pelos priors; origem em `position_source`), meu campeao (travado ou hover da minha action de pick, mesma regra de `current_champion` em `features/auto_import.py`) e os campeoes inimigos conhecidos. |
| RF-M02 | Considerar inimigo "conhecido" quando `championId != 0` (pick) ou, se a LCU expuser, `championPickIntent != 0` (hover). O hover do inimigo depende de V-M1; sem confirmacao, so picks entram. |
| RF-M03 | Calcular `P(inimigo i na rota r)` para todos os inimigos conhecidos com o algoritmo da secao 6 e expor `p_lane = P(i na minha rota)` e `p_unknown` (probabilidade de o oponente ainda nao ter aparecido). |
| RF-M04 | Escolher `primary_opponent` = argmax de `p_lane` quando `max(p_lane) >= max(p_unknown, confidence_min)`; senao `status: "uncertain"` e nada e buscado (so a lista com %). |
| RF-M05 | O usuario pode fixar outro inimigo como oponente (`POST /v1/matchup/pin`); o fixado vence o calculo ate a champ select acabar ou ate `pin` com `null`. |
| RF-M06 | Sem `my_position` (blind, custom, Practice Tool): nao calcula rota; `status: "no_position"`; o painel permite fixar um inimigo e escolher a rota manualmente (`pin` com `position`). |
| RF-M07 | Com meu campeao e oponente definidos, buscar o matchup na cadeia de fontes (secao 5.1), com cache por `(fonte, patch, campeao, vs, rota, tier)`. |
| RF-M08 | `runes_options`: ate `max_rune_options` paginas completas (9 perks), cada uma com `win_rate`, `games`, `basis` (`page` ou `keystone`), `source` e, quando houver, WR por perk. Ordenadas por WR ajustada (secao 6.4). |
| RF-M09 | `arsenal`: `start`, `boots`, `core_order` (ate 5 itens completos em ordem de compra, sem a bota), `situational`, cada entrada com `win_rate`, `games` e ate `max_alternatives` alternativas por slot. |
| RF-M10 | `low_sample = true` quando as partidas do matchup ficarem abaixo de `builds.min_games`; entradas individuais com `games < matchup.min_games_option` ficam marcadas `low_sample` e vao para o fim da lista. |
| RF-M11 | Se nenhuma fonte tiver o matchup, cair para a build geral do meu campeao na rota (`BuildChain` existente) com `scope: "general"`, para o card nunca ficar vazio quando ha build. |
| RF-M12 | Aplicar uma opcao de runas na pagina `[draftsage]` (mesmo fluxo de `features/runes.py`). |
| RF-M13 | Aplicar o arsenal como item set proprio do matchup, sem apagar sets do usuario (mesmo fluxo de `features/item_sets.py`, com uid proprio, secao 4.4). |
| RF-M14 | Recalcular a cada mudanca relevante da champ select (secao 3.4) com debounce; a busca de dados so roda quando o par `(meu campeao, oponente, rota)` muda. |
| RF-M15 | Feature `matchup` liga/desliga pelo mecanismo padrao (`PUT /v1/features/matchup`), padrao ligado, `risk: low`. Sem import automatico: aplicar e sempre clique do usuario. |

### 2.2 Requisitos nao funcionais

| ID | Requisito |
|---|---|
| RNF-M01 | No maximo 1 req/s por dominio, compartilhando o `AsyncLimiter` do provider de builds do mesmo dominio (Lolalytics a1 e a3 sao o mesmo dominio). User-Agent de `builds.user_agent`. |
| RNF-M02 | Orcamento por champ select: no maximo 6 requisicoes de rede de matchup (sem cache), contando prefetch. Prior de rota: 1 chamada OP.GG por patch. |
| RNF-M03 | Calculo de rota em menos de 5 ms (no maximo 5P5 = 120 permutacoes). |
| RNF-M04 | Fatia `matchup` publicada em ate 1 s apos o evento da LCU quando o dado esta em cache, e em ate `builds.timeout_s` + 1 s sem cache. |
| RNF-M05 | Falha de fonte nunca derruba o card: o estado mostra `status: "error"` so quando todas as fontes e o fallback geral falharem. |
| RNF-M06 | Payloads validados com Pydantic; mudanca de formato abre o breaker da fonte (`trip=True`), igual a `builds/chain.py`. |
| RNF-M07 | Respostas HTTP 200 com corpo `{"status":404}` ou texto `invalid end point` nunca contam como sucesso (secao 5.2). |

---

## 3. Arquitetura

### 3.1 Visao geral

```
LCU WAMP /lol-champ-select/v1/session
   -> projections.project_champ_select  (fatia champ_select, + enemies[] V-M1)
   -> features/matchup.py  MatchupFeature.on_champ_select(cs)
        debounce 250 ms
        RolePredictor (matchup/role.py)  <- LanePriors (OP.GG lane_meta -> Lolalytics nav.lanes -> Meraki -> uniforme)
        escolhe primary_opponent (ou pin)
        MatchupChain.get(my_champ, vs, position, tier, patch)
            Lolalytics a3 (ep=build-full + vs) -> OP.GG MCP lane_matchup_guide -> Mobalytics vsChampionSlug
            complemento de runas: OP.GG rune_pages (se a primaria nao for OP.GG)
            fallback: BuildChain (build geral, scope "general")
        state.set_slice("matchup", ...)
   -> WS state.patch {slice:"matchup"}
   -> painel: MatchupCard
        clique runa  -> POST /v1/matchup/apply {parts:["runes"], rune_option_id}
        clique itens -> POST /v1/matchup/apply {parts:["items"]}
        fixar        -> POST /v1/matchup/pin
```

### 3.2 Componentes

| Modulo (novo) | Responsabilidade |
|---|---|
| `builds/matchup_models.py` | `MatchupData`, `RuneOption`, `Arsenal`, `ItemPick` (Pydantic frozen, `extra="forbid"`, como `builds/models.py`). |
| `builds/matchup_provider.py` | Protocolo `MatchupProvider.get_matchup(champion_id, position, vs_champion_id, tier, patch) -> MatchupData`. Reusa `ProviderError`, `NoBuildData`, `ProviderUnavailable` de `builds/provider.py`. |
| `builds/lolalytics_matchup.py` | Adaptador a3 (secao 5.2.1). Parser proprio: o `_ItemsRaw` atual exige `core.set`, que nao existe no matchup. |
| `builds/opgg_matchup.py` | Adaptador da tool `lol_get_lane_matchup_guide`, reusando `mcp_tool_caller` e `parse_compact` de `builds/opgg_mcp.py`. |
| `builds/mobalytics_matchup.py` | Adaptador com `build(filters:{buildId:null, vsChampionSlug})`. |
| `builds/matchup_chain.py` | Ordem das fontes, breaker por fonte (`CircuitBreaker` existente), cache, complemento de runas, fallback geral. |
| `builds/matchup_cache.py` | Cache LRU + SQLite (tabela `matchup_cache`, migracao 002), mesmo desenho de `builds/cache.py`. |
| `matchup/lane_priors.py` | Distribuicao de rota por campeao (secao 6.1), cache por patch (tabela `lane_prior_cache`). |
| `matchup/role.py` | Preditor de rota (secao 6.2). Funcao pura, sem I/O. |
| `features/matchup.py` | `MatchupFeature`: escuta a champ select, debounce, monta a fatia, dispara prefetch, monta Proposals de runas e item set. |
| `api/routes_matchup.py` | `GET /v1/matchup`, `POST /v1/matchup/apply`, `POST /v1/matchup/pin`. |
| Painel `ui/matchup/` | `MatchupCard`, `OpponentList`, `RuneOptions`, `ArsenalList` (spec 02 define layout; aqui so o contrato). |

Mudancas pontuais em codigo existente (feitas na tarefa correspondente, nao nesta spec): `core/state.py` ganha a fatia `matchup` em `SLICES` e no `StateSnapshot`; `features/base.py` ganha `FeatureSpec("matchup")`; `config/settings.py` ganha `MatchupSettings`; `lcu/projections.py` ganha `enemies[]` (secao 4.1).

### 3.3 Fluxo de dados

1. Evento de sessao chega; `project_champ_select` atualiza `champ_select`.
2. `MatchupFeature.on_champ_select` compara a assinatura `(id, my_position, my_champion, enemies conhecidos, pin)` com a anterior; igual = nada.
3. Debounce de `debounce_ms`; ao disparar, calcula rotas (secao 6) e publica a fatia com `opponents` (sem dados de runas e itens ainda, `status: "loading"` se vai buscar).
4. Se `(meu campeao, oponente, rota)` mudou, cancela a busca anterior (task do `TaskSet`) e chama `MatchupChain.get`.
5. Resultado: publica a fatia completa (`status: "ready"`). Se o oponente mudou durante a busca, descarta o resultado (comparacao de geracao, como `self._champion == champion` em `auto_import.py`).
6. Prefetch: se o segundo inimigo tiver `p_lane >= prefetch_min_p`, busca em segundo plano o matchup dele (so aquece o cache, respeitando RNF-M02).

### 3.4 Quando recalcular

| Gatilho | Efeito |
|---|---|
| Entrada em `ChampSelect` | Carrega priors de rota (cache por patch); fatia com `status: "waiting_enemies"`. |
| Mudou `my_position` | Recalcula rota e oponente. |
| Mudou meu campeao (hover ou lock) | Busca matchup do novo campeao contra o oponente atual. |
| Mudou a lista de inimigos conhecidos (pick ou hover, V-M1) | Recalcula rota; busca so se o oponente primario mudou. |
| `POST /v1/matchup/pin` | Recalcula imediatamente (sem debounce). |
| Fim da champ select (`champ_select` = null) | Fatia volta a `{"status":"idle"}`; pin e assinatura sao limpos. |
| Mudanca so de timer ou de bans | Ignorada (fora da assinatura). |

Debounce de 250 ms: a sessao da LCU dispara varios eventos por segundo durante hovers; o calculo e barato, mas cada publicacao gera um `rev` e um `state.patch`.

### 3.5 Decisoes (ADR curtas)

- **ADR-M01. Lolalytics a3 e a fonte primaria do matchup.** Verificado: `ep=build-full` com `vs`/`vslane` so responde no host a3 (em a1 vem `{"status":404}`). Tem a maior amostra (yasuo top vs mordekaiser top: 1464 partidas; OP.GG rune_pages: 638; Mobalytics: 401), aceita `patch` e `tier` (bate com a chave de cache e com `builds.tier`) e da WR por slot de item e por perk. OP.GG MCP e segundo (mais secoes, mas sem patch/tier e com amostras pequenas: spells play=8, starter play=9). Mobalytics e terceiro (uma pagina, WR so do build inteiro).
- **ADR-M02. Host a3 fixo em config, com descoberta como plano B.** O chunk JS da pagina monta `https://${nav.api[v]}.lolalytics.com/mega/` e o qwik/json traz `{build:a1, vs:a3, keystone:a3, item:a2}`. Fixar `a3` em `matchup.lolalytics_host` e mais simples; se comecar a vir `{"status":404}` para pares com dados conhecidos, o plano B e ler `nav.api` do HTML (tarefa T-M15, so se acontecer).
- **ADR-M03. Opcoes de runas misturam fontes, com `basis` explicito.** Observado na fixture: `summary.pick.runes` e `summary.win.runes` tem `wr` 49.63 e `n` 1354 iguais entre si e iguais a `runes.stats["8008"]` (`[92.5, 49.6, 1354]`), embora as paginas sejam diferentes. Logo, o `wr/n` da Lolalytics e da keystone, nao da pagina. WR de pagina completa so vem da OP.GG (`rune_pages[].builds[]`, `play`/`win`). Por isso cada opcao carrega `basis: "keystone" | "page"` e o painel mostra o rotulo. A lista junta as 2 paginas da Lolalytics (mais escolhida e mais vitoriosa, deduplicadas) com as paginas OP.GG que tenham `play >= min_games_option`.
- **ADR-M04. Arsenal a partir das listas da raiz da Lolalytics.** `summary.pick.items.item1..item3` inclui a bota (item2 = 3006 na fixture) e nao existe `core`; as listas da raiz `item1..item5` excluem a bota e trazem `[id, wr, pick%, n, X]` com varias opcoes por slot. O arsenal usa as listas da raiz para `core_order` e `boots` para a bota; a posicao da bota (`boots.slot`) vem do indice dela em `summary.pick.items.item1..item3`. O 5o campo `X` (talvez minuto medio) nao foi confirmado e nao e exposto.
- **ADR-M05. Preditor de rota no estilo draftgap, com smoothing.** Enumerar as atribuicoes injetivas inimigo -> rota, peso = produto das fracoes de rota, normalizar e marginalizar (mesma ideia de `vigovlugt/draftgap`, MIT, `packages/core/src/role/role-predictor.ts`, lido em 2026-12-22). Implementacao propria em Python, sem copiar codigo. `role-identification` (Meraki) foi descartado: argmax sem probabilidade, sem slots desconhecidos.
- **ADR-M06. Prior de rota: OP.GG `lol_list_lane_meta_champions` primeiro.** Uma chamada traz as 5 rotas de ~173 campeoes; rotas com poucos jogos somem (corte observado role_rate ~0.07), por isso o `EPS`. Campeao ausente da lista OP.GG: usa `nav.lanes` da Lolalytics (resolucao 0.1%, 1 req por campeao, cacheado por patch; a resposta de matchup da a3 traz `nav.vsLanes` do oponente de graca). Meraki (parado no patch 16.3) so como ultimo recurso; uniforme se nada responder.
- **ADR-M07. Sem nova acao na PolicyGuard.** Runas e item set do matchup usam os kinds `runes` e `item_sets` existentes, com nome/titulo prefixado `[draftsage]`. O item set do matchup tem uid proprio para nao sobrescrever o set geral do campeao.
- **ADR-M08. Cache separado do `build_cache`.** O payload e outro modelo (`MatchupData`); misturar quebraria `BuildModel.model_validate_json` no cache atual. Tabela `matchup_cache` com a mesma chave de 6 colunas.
- **ADR-M09. Sem import automatico do matchup.** O `auto_import` continua aplicando a build geral ao travar; o matchup so aplica por clique. Evita duas escritas concorrentes na mesma pagina `[draftsage]` e respeita "sugestao, nao automacao".
- **ADR-M10. Fontes bloqueadas ficam fora.** u.gg stats2, metasrc e leagueofgraphs responderam 403 com `cf-mitigated: challenge` para cliente HTTP identificavel. Nao ha adaptador nem tentativa de contorno.

---

## 4. Contratos

### 4.1 Entrada: fatia `champ_select` (acrescimo)

Hoje `project_champ_select` so le `championId` de `theirTeam`. Acrescimo (campo novo, os antigos ficam):

```json
"enemies": [
  {"cell_id": 5, "champion_id": 82, "pick_intent_id": 0, "spell_ids": [0, 0]}
]
```

- `champion_id` de `theirTeam[].championId`; `pick_intent_id` de `theirTeam[].championPickIntent`; `spell_ids` de `spell1Id`/`spell2Id`.
- **A verificar (V-M1):** se `theirTeam` traz `championPickIntent` e feiticos visiveis em fila ranqueada/normal. O cenario gravado (`tests/scenarios/practice_tool_champ_select.jsonl`) tem `theirTeam: []` e o `FakeLcu` nao gera inimigos. Ate a verificacao: `pick_intent_id` e `spell_ids` sao opcionais e o valor 0 significa "desconhecido". O usuario proibiu iniciar partida contra jogadores reais, entao V-M1 so fecha com gravacao de uma champ select que o proprio usuario fizer (`draftsage record`).
- Nada de nome, `puuid` ou `summonerId` (regra da spec 01 4.4).

### 4.2 Fatia `matchup` do estado (C-27)

Nova fatia em `SLICES`, publicada por `state.patch` (`data: {slice: "matchup", value}`). Exemplo real montado da fixture `lolalytics/yasuo_top_vs_mordekaiser_top.json` (inimigos Mordekaiser, Lee Sin, Ahri; probabilidades da secao 6.5):

```json
"matchup": {
  "status": "ready",
  "champ_select_id": "a1b2c3",
  "my_position": "top",
  "my_champion_id": 157,
  "opponents": [
    {"champion_id": 82, "state": "picked", "p_lane": 0.978},
    {"champion_id": 64, "state": "picked", "p_lane": 0.0},
    {"champion_id": 103, "state": "picked", "p_lane": 0.0}
  ],
  "p_unknown": 0.021,
  "primary_opponent": {"champion_id": 82, "p_lane": 0.978, "pinned": false},
  "pin": null,
  "scope": "matchup",
  "source": "lolalytics",
  "patch": "16.24",
  "tier": "emerald_plus",
  "summary": {"win_rate": 0.4945, "games": 1464},
  "low_sample": false,
  "runes_options": [
    {
      "id": "lolalytics:pick",
      "label": "Mais escolhida",
      "primary_style_id": 8000, "sub_style_id": 8400,
      "perk_ids": [8008, 9101, 9104, 8299, 8451, 8473, 5005, 5008, 5001],
      "win_rate": 0.4963, "games": 1354, "basis": "keystone", "source": "lolalytics",
      "perks": [{"perk_id": 8008, "win_rate": 0.496, "games": 1354}],
      "low_sample": false
    },
    {
      "id": "opgg_mcp:0",
      "label": "Pagina OP.GG",
      "primary_style_id": 8000, "sub_style_id": 8400,
      "perk_ids": [8008, 9101, 9104, 8299, 8444, 8451, 5005, 5008, 5001],
      "win_rate": 0.4315, "games": 241, "basis": "page", "source": "opgg_mcp",
      "perks": [],
      "low_sample": false
    }
  ],
  "arsenal": {
    "source": "lolalytics",
    "start": {"item_ids": [1086, 2003, 2003], "win_rate": 0.4951, "games": 1214,
              "alternatives": [{"item_ids": [1055, 2003], "win_rate": 0.4975, "games": 199}]},
    "boots": {"item_id": 3006, "win_rate": 0.4959, "games": 1345, "slot": 2,
              "alternatives": [{"item_id": 3111, "win_rate": 0.4464, "games": 56}]},
    "core_order": [
      {"slot": 1, "item_id": 3153, "win_rate": 0.4769, "games": 757, "pick_rate": 0.5171,
       "alternatives": [{"item_id": 6673, "win_rate": 0.557, "games": 377}], "low_sample": false},
      {"slot": 2, "item_id": 6673, "win_rate": 0.4945, "games": 542, "pick_rate": 0.3702, "alternatives": [], "low_sample": false},
      {"slot": 3, "item_id": 3031, "win_rate": 0.566, "games": 265, "pick_rate": 0.181, "alternatives": [], "low_sample": false},
      {"slot": 4, "item_id": 6333, "win_rate": 0.5472, "games": 106, "pick_rate": 0.0724, "alternatives": [], "low_sample": false},
      {"slot": 5, "item_id": 3026, "win_rate": 0.5882, "games": 34, "pick_rate": 0.0232, "alternatives": [], "low_sample": true}
    ],
    "situational": [{"item_id": 3036, "win_rate": 0.5081, "games": 185}]
  },
  "fetched_at": "2026-12-22T03:10:00Z",
  "error": null
}
```

Regras:

- `status`: `idle | unsupported_queue | no_position | waiting_enemies | uncertain | waiting_champion | loading | ready | error` (`waiting_champion`: oponente definido, mas eu ainda sem campeao).
- `position_source`: `manual | assigned | inferred | null`. Em fila com rota atribuida (`ranked_solo_duo`, `ranked_flex`, `normal_draft`, `quickplay`) a `assignedPosition` vence a rota manual, que fica registrada e marca `manual_ignored: true` quando difere (AJ-08). Nas demais (custom, blind, sem fila) a manual vence, porque em sala custom a LCU preenche `assignedPosition` com a preferencia do lobby (`firstPositionPreference`), verificado ao vivo em 2026-12-22. `POST /v1/matchup/pin` com `position: null` volta para a rota da LCU; sem a chave `position`, mantem a atual.
- Todas as taxas em fracao 0..1 (a Lolalytics manda em %; OP.GG manda contagens `play`/`win`; normaliza no adaptador). `pick_rate` opcional.
- `opponents` em ordem decrescente de `p_lane`; `state`: `picked | hover`.
- `scope`: `matchup` (dado do confronto) ou `general` (fallback RF-M11; `runes_options` com 1 opcao vinda da `BuildModel`, `basis: "page"`, arsenal com `core_order` da build geral e `win_rate`/`games` nulos por item).
- `win_rate` e `games` podem ser `null` quando a fonte nao da (Mobalytics por item).
- `runes_options[].id` estavel dentro da fatia; e o que o painel manda em `apply`.
- Arrays limitados: `opponents` <= 5, `runes_options` <= `max_rune_options`, `alternatives` <= `max_alternatives`, `situational` <= 6.

### 4.3 REST (C-28)

| Metodo e rota | Corpo / query | Resposta | Erros |
|---|---|---|---|
| `GET /v1/matchup?champion_id&vs&position&tier` | consulta avulsa (ex.: painel quer ver outro oponente sem fixar) | `MatchupData` (mesmo formato de `matchup` sem `opponents`, `p_unknown`, `primary_opponent`, `pin`, `champ_select_id`) | 422 `validation_error` (`position` obrigatorio, `vs != champion_id`), 503 `provider_unavailable` |
| `POST /v1/matchup/pin` | `{"champion_id": 82 \| null, "position"?: "top" \| null}` | fatia `matchup` atual | 409 `lcu_disconnected`, 409 `not_in_champ_select`, 422 (`champion_id` fora dos inimigos conhecidos) |
| `POST /v1/matchup/apply` | `{"champion_id":157,"vs":82,"position":"top","parts":["runes","items"],"rune_option_id":"opgg_mcp:0"}` | `{"results":[{part, status, reason?, message?}]}` (mesmo `ApplyResponse` de `routes_builds.py`) | 409 `lcu_disconnected`, 403 `policy_blocked`, 404 `not_found` (`rune_option_id` inexistente no dado atual), 503 `provider_unavailable` |

- `apply` busca o dado pela cadeia (normalmente sai do cache), nunca confia em perks ou itens vindos do painel.
- `parts` aceita `runes` e `items`; `rune_option_id` obrigatorio com `runes`.
- Todas com Bearer; feature `matchup` desligada: 423 nao se aplica, responde 409 `feature_disabled` (codigo ja existente na spec 01 4.5).

### 4.4 Escritas na LCU (C-30)

- Runas: `Proposal("runes", "user", {"runes": {...}, "title": "<Campeao> vs <Oponente>"})` -> `apply_runes` existente. Nome final pela `page_name` (25 caracteres): ex. `[draftsage] Yasuo vs Mord`.
- Item set: `Proposal("item_sets", "user", {...})` com uid `draftsage-<champion_id>-<position>-vs-<vs_champion_id>` e titulo `[draftsage] <Campeao> vs <Oponente>`. Blocos, nesta ordem: `Inicio <wr>%`, `Botas <wr>%`, `Ordem: 1-<id> 2-<id>...` (core em ordem), `Situacionais`. O WR vai no texto do bloco (`type`), que e o rotulo exibido no client. Mesma mescla de `merge_item_sets` (troca so o uid igual). O builder atual so conhece `start/core/situational`; a tarefa T-M10 adiciona um builder com blocos nomeados, sem mudar o atual.
- Idempotencia: sem chave nas propostas do matchup (implementacao de 2026-12-22). Com a chave `"<champ_select_id>:matchup:<vs>:<part>[:<rune_option_id>]"`, voltar para uma opcao ja aplicada seria ignorado; como aplicar e so por clique, o ultimo clique vence (ADR-M09).

### 4.5 Cache (C-29)

Migracao `002_matchup.sql`:

```sql
CREATE TABLE matchup_cache (
    source          TEXT    NOT NULL,
    patch           TEXT    NOT NULL,   -- OP.GG: patch atual da LCU (a tool nao recebe patch)
    champion_id     INTEGER NOT NULL,
    vs_champion_id  INTEGER NOT NULL,
    position        TEXT    NOT NULL,   -- valores da LCU
    tier            TEXT    NOT NULL,   -- OP.GG e Mobalytics: 'all' / rank padrao, ver 5.1
    payload         TEXT    NOT NULL,   -- MatchupData parcial da fonte, JSON
    fetched_at      TEXT    NOT NULL,
    PRIMARY KEY (source, patch, champion_id, vs_champion_id, position, tier)
) WITHOUT ROWID;

CREATE TABLE lane_prior_cache (
    source      TEXT NOT NULL,          -- opgg_mcp | lolalytics | meraki
    patch       TEXT NOT NULL,
    champion_id INTEGER NOT NULL,       -- 0 = lista inteira (OP.GG lane_meta)
    payload     TEXT NOT NULL,          -- {"top":0.91,...} fracoes 0..1
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (source, patch, champion_id)
) WITHOUT ROWID;
```

TTL: `matchup.cache_ttl_h` (12 h) para matchup, `matchup.prior_ttl_h` (24 h) para priors. Respostas `NoBuildData` tambem sao cacheadas por `matchup.negative_ttl_min` (30 min) so em memoria, para nao repetir pedido sem dados durante a mesma champ select.

### 4.6 Health

`health.providers` ganha `lolalytics_matchup`, `opgg_matchup`, `mobalytics_matchup` (estado do breaker), separados dos breakers de build: o host a3 pode falhar sem afetar a build geral em a1.

---

## 5. Fontes e endpoints verificados

### 5.1 Cadeia escolhida

| Ordem | Fonte | Uso | Por que nessa posicao |
|---|---|---|---|
| 1 | Lolalytics a3 `ep=build-full` + `vs`/`vslane` | runas (2 paginas + WR por perk), arsenal completo, `summary`, `nav.vsLanes` | maior amostra, patch e tier, WR por slot |
| 2 | OP.GG MCP `lol_get_lane_matchup_guide` | runas por pagina completa; arsenal se a 1 falhar | WR de pagina, varias opcoes; sem patch/tier, amostras menores |
| 3 | Mobalytics GraphQL `vsChampionSlug` | 1 pagina + itens por fase se 1 e 2 falharem | WR so do build inteiro |
| 4 | `BuildChain` existente (sem vs) | `scope: "general"` | nunca deixar o card vazio |
| Complemento | OP.GG MCP `lol_get_lane_matchup_guide` | `runes_options` de pagina completa quando a fonte 1 respondeu | ADR-M03; 1 chamada extra, falha silenciosa |

Chave de cache por fonte: Lolalytics usa `(patch, tier)` reais; OP.GG usa o patch atual da LCU e `tier = "all"`; Mobalytics usa o patch da resposta (`activeFilters.patch`) e `tier = "EmeraldPlus"` (rank padrao observado; o filtro de rank nao foi testado).

### 5.2 Endpoints

#### 5.2.1 Lolalytics, matchup (primaria)

`GET https://a3.lolalytics.com/mega/?ep=build-full&v=1&patch={patch}&c={slug}&lane={lane}&vs={vs_slug}&vslane={lane}&tier={tier}&queue=ranked`

- Verificado 3 vezes (pesquisa, outra pesquisa e verificacao cetica): HTTP 200 `application/json`, ~14-18 KB, `Server: cloudflare`, sem challenge.
- Sem `region` (a pagina nao envia). `lane` e `vslane` sempre explicitos e iguais; `lane=all&vslane=all` devolve matchup cruzado (rota padrao de cada um: yasuo middle vs mordekaiser top). O adaptador rejeita `all`.
- Mapa de rota LCU -> Lolalytics: `top, jungle, middle, bottom, utility -> support` (o mesmo `_LANES` de `builds/lolalytics.py`).
- Campos usados: `header.{wr,n,lane,vsLane}`; `summary.pick.runes.set.{pri,sec,mod}` e `summary.win.runes.set` (paginas); `runes.stats[perkId] = [[pick%, wr, n], ...]` (WR por perk; primeira entrada; com 2 entradas, a segunda parece ser como runa secundaria, a verificar); `summary.pick.items.{start, item1..item3}` (posicao da bota); listas da raiz `item1..item5`, `boots`, `startSet` (`[id, wr, pick%, n, X]`; `startSet` com id `"1086_2003_2003"` e 4 campos); `nav.vsLanes` (prior do oponente).
- Validacao do adaptador: `header.lane == lane` e `header.vsLane == lane`; senao `NoBuildData`.
- Sem dados: HTTP 200 com corpo `{"status":404}` -> `NoBuildData` (fixture `sem_dados_status404.json`).
- Ep invalido: HTTP 200 com `print_r` do PHP e `invalid end point` -> `ProviderError` com `trip=True` (fixture `invalid_end_point.txt`).
- Exemplos verificados: yasuo top vs mordekaiser top wr 49.45 n 1464; yasuo middle vs mordekaiser middle wr 43.18 n 264; jinx bottom vs caitlyn bottom wr 54.25 n 17905; thresh support vs nautilus support wr 53.52 n 18515.
- Nao confirmados (nao usar): significado de `vsWinRate`, `delta1`, `delta2`, `usualWinRate`; 5o campo das listas de item.
- `ep=build-itemset` com vs devolveu so `{"response":{"valid":true,"duration":"10"}}`: sem uso.
- Robots: `Content-Signal: search=yes, ai-train=no`, `/` permitido. Termos de uso nao lidos (Q-16 da spec 01).

Fixtures: `lolalytics/yasuo_top_vs_mordekaiser_top.json`, `yasuo_middle_vs_mordekaiser_middle.json`, `yasuo_all_vs_mordekaiser_all.json`, `jinx_bottom_vs_caitlyn_bottom.json`, `thresh_support_vs_nautilus_support.json`, `sem_dados_status404.json`, `invalid_end_point.txt`, `build_full_vs_param_404.json` (a1 com vs), URLs em `_source.json`.

#### 5.2.2 OP.GG MCP, matchup (segunda e complemento)

`https://mcp-api.op.gg/mcp`, tool `lol_get_lane_matchup_guide`, args `{position: top|mid|jungle|adc|support, my_champion: UPPER_SNAKE, opponent_champion: UPPER_SNAKE, lang}`.

- Verificado: JSON (nao formato compacto), ~42 KB para YASUO vs MORDEKAISER top.
- Campos usados: `data.rune_pages[].builds[].{primary_page_id, secondary_page_id, primary_rune_ids(4), secondary_rune_ids(2), stat_mod_ids(3), play, win}` (paginas completas); `data.starter_items[]`, `data.boots[]`, `data.core_items[]` (trios), `data.last_items[]`, `data.single_items[].{depth, items[]}` (WR por slot), todos com `ids`, `play`, `win`.
- Nao usar: `data.summary` (e do meu campeao em geral, nao do matchup); `single_runes` (play de 24 a 39); `summoner_spells` (play=8).
- Mapa de rota: `middle -> mid`, `bottom -> adc`, `utility -> support`. Nome do campeao por `Champion.opgg_name` de `builds/static_data.py`.
- Semantica de `single_items[].depth` como "n-esimo item comprado": inferida, a verificar no teste do adaptador comparando com `core_items` (V-M4).

Fixture: `opgg_mcp/lane_matchup_guide_yasuo_vs_mordekaiser_top.json`.

#### 5.2.3 Mobalytics GraphQL (terceira)

`POST https://mobalytics.gg/api/lol/graphql/v1/query`, `lol.champion(filters:{slug, role, gameMode: SUMMONER_RIFT}).build(filters:{buildId:null, vsChampionSlug:"<slug>"}) { id type role patch vsChampionSlug spells skillOrder perks{IDs style subStyle} items{type items} stats{matchCount wins} }`.

- Verificado: 200, `type: "MATCHUP_SPECIFIC"`, `stats {matchCount: 401, wins: 195}`, itens por fase `Starter/Early/Core/FullBuild/Situational`.
- Mapeamento: `perks` -> 1 opcao `basis: "page"` com WR do build inteiro; `Starter` -> `start`; `Core` + `FullBuild` (sem botas) -> `core_order`. Identificar bota exige dado que o `StaticDataLoader` hoje descarta (ele guarda so `id -> nome` do `items.json`); a proposta e ler o campo `categories` (`"Boots"`) do `items.json` da CommunityDragon, campo nao verificado nesta pesquisa (V-M7); bota -> `boots`; `Situational` -> `situational`. WR por item: `null`.
- Introspeccao desativada; campos descobertos por mensagem de erro. Se `type != "MATCHUP_SPECIFIC"`: `NoBuildData`.

Fixtures: `mobalytics/build_matchup_yasuo_vs_mordekaiser_top.json`, `mobalytics/probes.json`.

#### 5.2.4 Priors de rota

| Fonte | Chamada | Saida | Estado |
|---|---|---|---|
| OP.GG MCP `lol_list_lane_meta_champions` | `{position:"all", desired_output_fields:[...role_rate...]}` | 5 listas posicionais (top, mid, jungle, adc, support), todas com construtor `Top(champion, is_rip, play, win_rate, pick_rate, role_rate)`, campeao por nome | verificado, fixture `opgg_mcp/16.24/lane_meta_all.txt` |
| Lolalytics `nav.lanes` | qualquer `ep=build-full` (a1 ou a3); a3 do matchup ja traz `nav.vsLanes` do oponente | `{top,jungle,middle,bottom,support}` em % | verificado, fixtures `lolalytics/16.24/*_nav.json` |
| Lolalytics `ep=counter` (a1) | `?ep=counter&v=1&patch&c&lane&tier&queue=ranked&region=all` | `stats.lanes` (igual a `nav.lanes`) e `counters[]` | verificado, fixture `lolalytics/counter_yasuo_top.json` (a fixture tem chave `cache` que a resposta real nao trouxe; ignorar) |
| Meraki `championrates.json` | `cdn.merakianalytics.com/riot/lol/resources/latest/en-US/championrates.json` | `playRate` em % de partidas por rota | verificado, mas patch 16.3; ultimo recurso |

Nome OP.GG -> id: normalizar (minusculas, sem espaco, pontuacao e `&`) e comparar com `name` e `alias` do `champion-summary` ja carregado por `StaticDataLoader`. Nome nao mapeado: log `matchup.prior_unmapped` e o campeao cai na proxima fonte.

#### 5.2.5 Descartadas

| Fonte | Resultado |
|---|---|
| u.gg `stats2.u.gg/lol/1.5/matchups/...` | 403 `cf-mitigated: challenge` (2 UAs testados) |
| metasrc | 403 challenge; robots proibe `/api/` |
| leagueofgraphs | 403 challenge; robots proibe `/*/vs-*` |
| Lolalytics `ep=counters` | `invalid end point` em a1 e a3 |
| Lolalytics HTML `/lol/<champ>/counters/?lane=` | funciona (qwik/json, ~1,2 MB), mas `ep=counter` traz o mesmo em 8 KB |

### 5.3 Projetos open source consultados

| Projeto | Licenca | Uso aqui |
|---|---|---|
| vigovlugt/draftgap | MIT | ideia do preditor de rota (ADR-M05); nao copiar codigo sem manter o aviso MIT |
| steele123/reveal | sem licenca | so referencia de URL (`ep=counter` com `vslane`); nao copiar |
| Nicetyone/league-lean | NOASSERTION | so referencia |
| heyEnvy/1v9.lol | MIT | nao inspecionado a fundo |
| xPerSki/lolalytics-api, Mitakagated/LoLalyticsScraperAPI | MIT | nao lidos; nao necessarios, a3 responde direto |
| meraki-analytics/role-identification | MIT | descartado (ADR-M05) |

---

## 6. Algoritmos

### 6.1 Distribuicao de rota de um campeao

```
ROTAS = (top, jungle, middle, bottom, utility)     # valores da LCU
f(c, r) = fracao de jogos de c na rota r (0..1), da primeira fonte que tiver c:
          OP.GG role_rate -> Lolalytics nav.lanes / 100 -> Meraki playRate normalizado por campeao -> 0
d(c, r) = (f(c, r) + EPS) / soma_r (f(c, r) + EPS)          # EPS = 0.01
```

Hover (so se V-M1 confirmar `championPickIntent` do inimigo): `d'(r) = H * d(r) + (1 - H) / 5`, `H = hover_weight = 0.6`.

Feiticos inimigos (Smite = 11): so com `use_enemy_spells = true` e depois de V-M1; multiplica `jungle` por 20 e as outras rotas por 0.05, depois normaliza. Padrao desligado.

### 6.2 Atribuicao conjunta

```
K = inimigos conhecidos (k <= 5); D_i = d(c_i, .)
para cada injecao perm: K -> ROTAS (5!/(5-k)! casos, no maximo 120):
    w = prod_i D_i[perm(i)]
    Z += w; acc[i][perm(i)] += w
P(i, r) = acc[i][r] / Z
```

Inimigos desconhecidos preenchem as rotas restantes com prior uniforme: fator constante, some na normalizacao.

### 6.3 Oponente primario

```
p_i = P(i, my_position); p_unknown = 1 - soma_i p_i
se pin: oponente = pin
senao se max(p_i) >= max(p_unknown, confidence_min): oponente = argmax
senao: status "uncertain" (lista com %, sem busca)
```

`confidence_min = 0.5`. Com `p_unknown` alto o painel mostra "oponente ainda nao apareceu" com a %.

### 6.4 Ordenacao das opcoes (runas e alternativas de item)

WR ajustada (encolhimento para a WR do matchup): `wr_adj = (wins + k * wr_base) / (games + k)`, `k = shrink_k = 100`, `wr_base = summary.win_rate` (ou 0.5 sem summary). Ordena por `wr_adj` decrescente; empate por `games`. O painel mostra sempre `win_rate` bruta e `games`; `wr_adj` nao vai para o estado. Entradas com `games < min_games_option` vao para o fim com `low_sample: true`.

`core_order` nao usa `wr_adj`: em cada slot fica o item mais comprado (maior `n`) ainda nao escolhido nos slots anteriores; as alternativas do slot sao ordenadas por `wr_adj`. Assim o arsenal segue a ordem real de compra e o WR aparece ao lado.

### 6.5 Exemplos calculados com a fixture `opgg_mcp/16.24/lane_meta_all.txt`

Minha rota `top`, `EPS = 0.01`, so picks (calculado em 2026-12-22 com um script fora do repositorio):

| Inimigos conhecidos | p_lane | p_unknown | Resultado |
|---|---|---|---|
| Yasuo, Mordekaiser, Lee Sin | Mordekaiser 0.969, Yasuo 0.009, Lee Sin 0.000 | 0.021 | Mordekaiser |
| Mordekaiser, Lee Sin, Ahri | Mordekaiser 0.978, outros 0.000 | 0.021 | Mordekaiser |
| Mordekaiser | 0.958 | 0.042 | Mordekaiser |
| Yasuo, Lee Sin | Yasuo 0.223, Lee Sin 0.008 | 0.769 | `uncertain` |
| Lee Sin + Mordekaiser em hover (H = 0.6) | Mordekaiser 0.714, Lee Sin 0.004 | 0.282 | Mordekaiser |

Esses valores viram testes (CA-M03) com tolerancia de 0.005.

---

## 7. Configuracao e toggles

Feature nova em `features` (spec 00 secao 5): `matchup`, padrao ligado, `risk: low`, sem `requires`.

Secao nova `[matchup]` no `config.toml` (pydantic, `extra="forbid"`, env `DRAFTSAGE_MATCHUP__<CHAVE>`):

| Chave | Padrao | Uso |
|---|---|---|
| `sources.lolalytics` | `true` | fonte 1 |
| `sources.opgg_mcp` | `true` | fonte 2 e complemento |
| `sources.mobalytics` | `true` | fonte 3 |
| `general_fallback` | `true` | RF-M11 |
| `complement_runes_opgg` | `true` | ADR-M03 |
| `lolalytics_host` | `"a3"` | ADR-M02 |
| `debounce_ms` | `250` | 3.4 |
| `eps` | `0.01` | 6.1 |
| `hover_weight` | `0.6` | 6.1 |
| `use_enemy_spells` | `false` | 6.1, depende de V-M1 |
| `confidence_min` | `0.5` | 6.3 |
| `prefetch_min_p` | `0.25` | 3.3 passo 6 |
| `min_games_option` | `50` | RF-M10 |
| `shrink_k` | `100` | 6.4 |
| `max_rune_options` | `4` | RF-M08 |
| `max_alternatives` | `3` | RF-M09 |
| `cache_ttl_h` | `12` | 4.5 |
| `prior_ttl_h` | `24` | 4.5 |
| `negative_ttl_min` | `30` | 4.5 |

Reusa de `[builds]`: `tier`, `min_games` (limite de `low_sample` do matchup), `timeout_s`, `user_agent`. Mudancas por `PATCH /v1/config` geram `config.changed`. `schema_version` sobe e a migracao do config acrescenta a secao com os padroes.

---

## 8. UI do painel (card de matchup)

Contrato de dados e a fatia 4.2; layout detalhado fica na spec 02 (tarefa T-M13). Minimo exigido:

1. **Cabecalho:** "Sua rota: Top". Com `status: uncertain`: "Oponente ainda nao apareceu (77%)". Com `no_position`: seletor de rota + lista de inimigos para fixar.
2. **Oponentes:** linha por inimigo com icone (resolvido localmente pela LCU, como nas sugestoes), barra e % de `p_lane`, marcador `hover` quando `state = hover`. Clique fixa (`POST /v1/matchup/pin`); clique no fixado desfaz. O primario fica destacado.
3. **Resumo:** "Yasuo vs Mordekaiser: 49,5% em 1.464 partidas (Lolalytics, Esmeralda+, 16.24)". Aviso de amostra pequena com `low_sample`. Com `scope: general`: "Sem dados do confronto; mostrando build geral".
4. **Runas:** ate 4 cartoes, cada um com keystone, arvores, WR e partidas, rotulo `pagina` ou `keystone` (texto de ajuda: "WR da keystone neste confronto" x "WR da pagina inteira"). Tooltip com WR por perk quando `perks` vier preenchido. Botao "Aplicar" -> `POST /v1/matchup/apply {parts:["runes"], rune_option_id}`; resultado por `action.executed` / `action.rejected` (toast).
5. **Arsenal:** linha de inicio (itens + WR), depois os itens em ordem com numero do slot, WR e partidas; a bota entra na posicao `boots.slot`. Alternativas por slot em expansao. Itens `low_sample` com opacidade reduzida. Botao "Criar item set" -> `POST /v1/matchup/apply {parts:["items"]}`.
6. Atualizacao ao vivo por `state.patch` da fatia `matchup`; nenhum polling. Valores em pt-BR (virgula decimal, separador de milhar).

---

## 9. Riscos

| Risco | Mitigacao |
|---|---|
| Endpoints internos e sem SLA (Lolalytics a3, OP.GG MCP, Mobalytics) | Breaker por fonte, validacao Pydantic com `trip=True`, cadeia com 3 fontes + build geral, fixtures para detectar mudanca |
| Host a3 trocar | ADR-M02 (descoberta pelo HTML como plano B) |
| Respostas de erro com HTTP 200 | RNF-M07, testes com as fixtures de 404 e `invalid end point` |
| `lane=all` cruzado | adaptador recusa `all`; teste |
| Confusao de indices de item (bota dentro de `summary.pick.items`, fora das listas da raiz) | ADR-M04 e teste com valores exatos da fixture |
| WR da Lolalytics nas runas ser da keystone | `basis` explicito na fatia e na UI (ADR-M03) |
| Amostras pequenas (OP.GG, matchups raros) | `low_sample`, `min_games_option`, WR ajustada so para ordenar |
| Campos de `theirTeam` (hover, feiticos) nao verificados | so picks ate V-M1; feiticos desligados |
| Corte do OP.GG lane_meta (rotas raras ausentes) | `EPS`, fallback por campeao para `nav.lanes` |
| Nome OP.GG -> id falhar (`Nunu & Willump`, `Dr. Mundo`) | normalizacao + teste com esses nomes da fixture |
| Heuristicas `H`, `EPS`, fator do Smite nao calibradas | configuraveis; Q-M3 |
| Termos de uso das fontes nao lidos | uso pessoal, baixa taxa, cache; Q-16 da spec 01 continua aberta |
| Dois imports na mesma pagina `[draftsage]` (auto_import geral e matchup) | ADR-M09: matchup so por clique; o ultimo clique vence |
| Meraki desatualizado (16.3) | ultimo recurso apenas |

---

## 10. Testes e criterios de aceite

### 10.1 Camadas

- Unitarios dos adaptadores com as fixtures de `tests/fixtures/matchup/` (respx/mocks de `ToolCaller`, como os testes de builds).
- Unitarios puros do preditor (`matchup/role.py`) e da ordenacao.
- Integracao da feature com `FakeLcu` estendido para gerar `theirTeam` (T-M11) e o `StateStore` real.
- Contrato do painel: teste de schema da fatia `matchup` (JSON Schema gerado do Pydantic) no CI do painel.
- Ao vivo (opcional, manual): `tests/live/` com 1 request a3 real; nunca entra no CI.

### 10.2 Criterios de aceite (verificaveis)

| ID | Criterio |
|---|---|
| CA-M01 | Parser Lolalytics com `yasuo_top_vs_mordekaiser_top.json`: `summary = {win_rate: 0.4945, games: 1464}`; `arsenal.start.item_ids = [1086,2003,2003]`, `games 1214`; `boots.item_id = 3006`, `slot = 2`, `games 1345`; `core_order` ids `[3153, 6673, 3031, 6333, 3026]`; slot 5 com `low_sample = true`; `runes_options` contem as paginas `[8008,9101,9104,8299,8451,8473,5005,5008,5001]` e `[8008,9111,9103,8017,8401,8473,5005,5008,5013]` com `basis = "keystone"` e `games 1354`. |
| CA-M02 | `sem_dados_status404.json` gera `NoBuildData` (breaker continua fechado); `invalid_end_point.txt` gera falha com breaker aberto; `yasuo_all_vs_mordekaiser_all.json` nunca e pedido (construtor da URL recusa `all`) e, se injetado, falha na validacao `header.lane == lane`. |
| CA-M03 | Preditor reproduz a tabela 6.5 com tolerancia 0.005 usando `opgg_mcp/16.24/lane_meta_all.txt`. |
| CA-M04 | Parser OP.GG com `lane_matchup_guide_yasuo_vs_mordekaiser_top.json`: primeira opcao de pagina com perks `[8008,9101,9104,8299,8444,8451,5005,5008,5001]`, `games 241`, `win_rate 104/241`, `basis "page"`; nada lido de `data.summary`. |
| CA-M05 | Parser Mobalytics com a fixture: 1 opcao, `win_rate = 195/401`, `games = 401`; `boots.item_id = 3006`; `core_order` comeca por `[3153, 6673]`; `win_rate` por item `null`. |
| CA-M06 | Cadeia: Lolalytics com breaker aberto -> dado da OP.GG com `source = "opgg_mcp"`; as 3 fontes falhando -> `scope = "general"` a partir da `BuildChain`; tudo falhando -> `status = "error"` sem excecao no loop. |
| CA-M07 | Cache: segunda consulta do mesmo `(fonte, patch, campeao, vs, rota, tier)` dentro do TTL nao faz requisicao (contador do mock = 1); apos o TTL faz 1 nova. |
| CA-M08 | Champ select simulada (FakeLcu): 20 eventos de sessao em 1 s com o mesmo conjunto de inimigos geram no maximo 2 publicacoes da fatia `matchup` e 1 busca. |
| CA-M09 | Troca de oponente durante a busca: o resultado antigo e descartado (a fatia final e do oponente novo). |
| CA-M10 | `POST /v1/matchup/apply` com `parts:["runes"]` e opcao valida grava a pagina `[draftsage]` pelo pipeline (auditoria `runes`, origem `user`); opcao inexistente -> 404 `not_found`; LCU desconectada -> 409. |
| CA-M11 | `POST /v1/matchup/apply` com `parts:["items"]` grava item set com uid `draftsage-157-top-vs-82`, mantendo todos os sets do usuario e o set geral `draftsage-157-top` (teste com o documento de item sets do FakeLcu). |
| CA-M12 | Orcamento de rede: uma champ select simulada completa (5 picks inimigos, 2 trocas de meu hover) faz no maximo 6 requisicoes de matchup e 1 de prior (contadores dos mocks), e nenhum par de requisicoes ao mesmo dominio fica a menos de 1 s (relogio falso). |
| CA-M13 | Fatia `matchup` valida contra o JSON Schema exportado e sem campos de nome/puuid/summonerId. |
| CA-M14 | Painel: com a fatia do exemplo 4.2, o card mostra Mordekaiser com 97,8%, 2 opcoes de runas com rotulos "keystone" e "pagina", 5 itens em ordem e a bota na posicao 2; clique em "Aplicar" envia o corpo de 4.3 (teste com msw). |

---

## 11. Plano de tarefas

| ID | Tarefa | Depende |
|---|---|---|
| T-M01 | `matchup_models.py` + JSON Schema exportado para o painel | - |
| T-M02 | Migracao `002_matchup.sql` e `matchup_cache.py` (CA-M07) | T-M01 |
| T-M03 | `lolalytics_matchup.py` (CA-M01, CA-M02), compartilhando o limiter do `LolalyticsProvider` | T-M01 |
| T-M04 | `opgg_matchup.py` (CA-M04) e verificacao V-M4 de `single_items.depth` | T-M01 |
| T-M05 | `mobalytics_matchup.py` (CA-M05) | T-M01 |
| T-M06 | `matchup_chain.py` com breakers, complemento e fallback geral (CA-M06) | T-M02 a T-M05 |
| T-M07 | `lane_priors.py` (OP.GG lane_meta, nav.lanes, Meraki) com mapeamento nome -> id | T-M02 |
| T-M08 | `role.py` e ordenacao (CA-M03) | - |
| T-M09 | Projecao `enemies[]` em `lcu/projections.py` | V-M1 para hover/feiticos |
| T-M10 | Builder de item set com blocos nomeados e uid do matchup | - |
| T-M11 | `features/matchup.py` (debounce, geracao, prefetch) + fatia no `StateStore` + feature `matchup` + `MatchupSettings`; FakeLcu com `theirTeam` (CA-M08, CA-M09, CA-M12) | T-M06 a T-M10 |
| T-M12 | `routes_matchup.py` (CA-M10, CA-M11) | T-M11 |
| T-M13 | Painel: `MatchupCard` e integracao (CA-M14); secao na spec 02 | T-M01, T-M12 |
| T-M14 | Gravar uma champ select real feita pelo usuario (`draftsage record`) para fechar V-M1 e gerar fixture de `theirTeam` | usuario |
| T-M15 | (Condicional) descoberta de `nav.api` no HTML se a3 mudar | - |

---

## 12. Questoes em aberto e verificacoes

- **V-M1.** Campos de `theirTeam` em fila real: `championPickIntent` dos inimigos e visivel? `spell1Id`/`spell2Id` vem preenchidos? Sem verificacao, so picks contam. Nao iniciar partida contra jogadores reais para verificar; depende de gravacao feita pelo usuario.
  - **Resultado parcial (2026-12-22, ao vivo, sala custom com bots, sem jogadores reais):** sala de escolha alternada (`queueId` 3110, `mutators.id` 18, `TeamBuilderDraftPickStrategy`) com 3 bots no time 200: desde a fase `PLANNING` o `theirTeam` traz `championId` dos bots (82, 64, 103), `championPickIntent = 0`, `spell1Id`/`spell2Id = 0`, `assignedPosition = ""`, `nameVisibilityType = "HIDDEN"`, `isHumanoid = false`. Sala as cegas (3100, `mutators.id` 19, `SimulPickStrategy`): todas as celulas inimigas com `championId = 0` ate o carregamento, entao nao ha oponente a prever. Bots ja nascem com campeao, por isso o hover e os feiticos de inimigos humanos continuam sem verificacao: V-M1 segue aberta para fila real (gravacao do usuario). Endpoint de bots confirmado: `GET /lol-lobby/v2/lobby/custom/available-bots` (lista `{id, name, active, botDifficulties}`) e `POST /lol-lobby/v1/lobby/custom/bots` com `{"championId": 82, "botDifficulty": "RSINTRO", "teamId": "200", "position": "TOP", "botUuid": ""}` (204; sem `position` e `botUuid` responde 400 `BAD_JSON_FORMAT`).
  - **Fluxo completo verificado na mesma sala (daemon real em modo pengu, Yasuo em hover, rota top pelo pin):** antes do pin, `my_position = "utility"` (`assigned`, preferencia do lobby) e `status = uncertain`; depois do pin, `position_source = "manual"`, Mordekaiser 96,3%, Ahri 0,2%, Lee Sin 0,2%, `p_unknown` 3,2%. Com o hover: `status = ready`, fonte Lolalytics, 16.24, `emerald_plus`, `summary` 49,45% em 1.464; 4 opcoes de runas (`lolalytics:pick`, `lolalytics:win` com `basis = keystone` e WR por perk; `opgg_mcp:1` e `opgg_mcp:0` com `basis = page`); arsenal com inicio `[1086, 2003, 2003]`, bota 3006 no slot 2 e ordem `[3153, 6673, 3031, 6333, 3026]`. `apply` de runas gravou a pagina `[draftsage] Yasuo vs Mord` com os perks da opcao (a conta nao tinha espaco: a primeira tentativa foi recusada com `no_rune_page_slot`, sem apagar pagina; no teste uma pagina do usuario foi renomeada temporariamente e restaurada); `apply` de itens gravou `draftsage-157-top-vs-82` sem mexer no set existente. `POST /riotclient/kill-and-restart-ux` durante a champ select: o painel reconectou em cerca de 4 s e o log do daemon registrou `ws.welcome` com `matchup: "waiting_champion"`. Paginas, pagina atual e item sets restaurados e conferidos; sala cancelada e fase `None` sem jogo aberto.
- **V-M2.** Lolalytics a3 aceita patch anterior (fallback de amostra, como RF-25 da spec 01) e `tier` diferente de `emerald_plus` (ex.: `all`, `platinum_plus`)? So `emerald_plus` e 16.24 foram testados.
- **V-M3.** Significado do 5o campo das listas de item da Lolalytics (minuto medio?) e de `vsWinRate`, `delta1`, `delta2`, `allWr`, `d2`. Ate la, nao expor.
- **V-M4.** `single_items[].depth` da OP.GG e mesmo o n-esimo item comprado?
- **V-M5.** Segunda entrada de `runes.stats[perkId]` e a estatistica como runa secundaria?
- **V-M6.** Filtro de rank no Mobalytics (`activeFilters.rank` veio `EmeraldPlus`, nao testado mudar).
- **V-M7.** `items.json` da CommunityDragon traz `categories` com `"Boots"` para identificar a bota no Mobalytics e na build geral? A fixture `static/16.24/items.json` esta reduzida a `{id, name}` e nao responde. **Fechada (2026-12-22):** o `items.json` real traz `categories` com `"Boots"`; o daemon usa esse campo.
- **Q-M1.** Mostrar tambem as paginas "mais vitoriosas" da OP.GG com amostra pequena (abaixo de `min_games_option`) ou esconder?
- **Q-M2.** Prefetch dos matchups dos 2 inimigos mais provaveis antes de eu escolher campeao (exige saber meu campeao provavel; hoje so com hover).
- **Q-M3.** Calibrar `hover_weight`, `EPS` e o fator do Smite com champ selects gravadas.
- **Q-M4.** Em fila flex/normal draft com rotas trocadas entre aliados, usar `assignedPosition` mesmo assim (hoje sim).
- **Q-M5.** Duplicidade de fixtures (`meraki/championrates_16.3.json` x `championrates_reduced.json`; `lolalytics/16.24/*_nav.json` x `nav` dentro da fixture de matchup): manter uma de cada na T-M07.
- **Q-M6.** Licenca: se algum trecho do draftgap for portado literalmente, incluir o aviso MIT em `licenses/`.
- **Q-M7.** Ordem de skills e feiticos do matchup no card (dados ja disponiveis nas 3 fontes).
- **Q-M8.** Usar `ep=counter` (a1) para sugerir pick contra o inimigo provavel da minha rota no ranqueador (`rules/`).
