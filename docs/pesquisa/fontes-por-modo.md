<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Fontes de dados por modo (ARAM, Desordem/KIWI, Arena/CHERRY)

Pesquisa de 2026-12-22 para o [AJ-25](../backlog/AJ-25.md), patch 16.24 (CommunityDragon `latest` = `16.24.8469498`). Todas as respostas abaixo vieram de requisicoes reais (no maximo 1 req/s por dominio, UA `draftsage-research/0.1`). Fixtures reduzidas em `daemon/tests/fixtures/modes/<fonte>/`. Termos de uso continuam nao lidos (Q-16 da spec 01); robots da Lolalytics e Mobalytics ja conferidos nas specs 01 e 05.

## 1. Lolalytics (host `a1`, `mega`, sem API publica)

Como o site obtem os dados: as paginas sao Qwik com SSR. O estado serializado (`<script type="qwik/json">`) traz `nav.api = {front: a1, tierlist: a1, build: a1, vs: a3, arena: a1, item: a2, keystone: a3}` e `nav.mode` (`aram`, `arena`). Os chunks JS mostram como o cliente monta as chamadas lazy:

- build/vs (chunk `q-CAHr5b0d.js`): `https://{api}.lolalytics.com/mega/?ep=<ep>&v=1&patch=&c=&lane=&tier=&queue=${nav.mode}&region=`.
- arena: `https://{api.arena}.lolalytics.com/mega/?ep=<ep>&v=1&patch=&c=&tier=&region=` (sem `lane` e sem `queue`); ep lazy visto no codigo: `arena-itemset`.

### ARAM (fila 450)

- `GET https://a1.lolalytics.com/mega/?ep=build-full&v=1&patch=16.24&c=morgana&lane=all&tier=emerald_plus&queue=aram&region=all` -> HTTP 200, mesmo formato do Rift: `header.queue = 450`, `header.lane = "middle"` (rota ficticia), `summary.pick` com `sums` ([4,32] Flash + Marca), `runes.set`, `items.start/core/item4..6` com `n` e `wr`, `skillorder`. Fixture `lolalytics/aram_build_full_morgana_16.24.json`. O provider atual serve quase sem mudanca (trocar `queue`, `lane=all`).
- Tier list ARAM: `GET https://lolalytics.com/lol/tierlist/aram/` (HTML). O estado Qwik traz as 173 linhas `{rank, tier, wr, avgWrDelta, pr, games, br}` ligadas a `cid`. Nao achei ep do `mega` para tier list (a pagina e so SSR); extrair do `qwik/json` e fragil (indices base36). Fixture `lolalytics/tierlist_aram_16.24.json` (25 primeiros).
- ARAM: Desordem (KIWI, fila 2400): a Lolalytics nao tem o modo (nenhuma mencao a Mayhem/KIWI nas paginas e chunks).

### Arena (CHERRY, fila 1750)

- `GET https://a1.lolalytics.com/mega/?ep=arena-full&v=1&patch=16.24&c=nautilus&tier=emerald_plus&region=all` -> HTTP 200, JSON com:
  - `header`: `n`, `wr`, `pr`, `br`, `rank`, `tier`, `place1..place8`. `wr` = soma das colocacoes 1 a 3 (18,1+16,5+16,3 = 50,9 ~ 50,93), ou seja top 3 de 6 times.
  - `team_h = [id, wr, d1, d2, pr, n]` e `team.middle[]`: WR por parceiro de dupla (172 campeoes para o Nautilus). Esta e a sinergia de dupla. A chave `middle` e ficticia.
  - `enemy_h`/`enemy.middle[]`: mesmo formato contra adversarios.
  - `augment.augment0..augment4`: listas `[augmentId, wr, pr, n]` (id 0 = sem augment). Os 225 ids batem com o `cherry-augments.json` do CommunityDragon (inclui ids de KIWI >= 1000, ex. 1344, 1405).
  - `startItem`, `items`, `prismatic`, `item1..item6`, `builtItemSet3`, `popularItem`, `winningItem`: `[itemId, wr, pr, n, ...]` com ids de Arena (22xxxx, 44xxxx).
  - `skill6/12/15`, `sidebar.stats`.
  - Fixture `lolalytics/arena_full_nautilus_16.24.json`.
- `ep=arena-itemset` (mesmos parametros) -> `itemSets.itemSet4[] = ["id_id_id_id", n, wins]`. Fixture `lolalytics/arena_itemset_nautilus_16.24.json`.
- `ep=build-full&queue=arena` -> HTTP 500 vazio (nao usar).
- Tier list Arena: `GET https://lolalytics.com/lol/tierlist/arena/` (HTML, SSR). Estado Qwik com 173 linhas `{rank, tier, wr, avgWrDelta, pr, games, br}`; `wr` com a mesma semantica de top 3. Fixture `lolalytics/tierlist_arena_16.24.json`. Top 3 em 16.24: Lillia 59,84, Renata 59,55, Milio 58,46.
- Alternativa estavel para a tier list: chamar `arena-full` por campeao e usar `header.wr` (173 req a 1 req/s, ~3 min, cache por patch). Mais lento, mas sem parse de HTML.

## 2. OP.GG MCP (`https://mcp-api.op.gg/mcp`, oficial, ADR-09)

`tools/list` real (fixture `opgg_mcp/tools_list.json`): 29 tools, nenhuma de Arena.

- `lol_get_champion_analysis`: `game_mode` em `ranked | flex | urf | aram | nexus_blitz`; `position` obrigatorio mesmo no ARAM (enviado `support`, a resposta volta com posicao `NONE`). Morgana ARAM: 100.945 jogos, WR 0,51, runas, feiticos [4,32], itens iniciais/core/botas. Amostras de core pequenas (48 jogos). Fixture `opgg_mcp/aram_champion_analysis_morgana.txt`.
- `lol_list_aram_augments(champion_id)`: augments por campeao com `tier` (so 3+), `performance` e `popular`. Ids sao os de KIWI do CommunityDragon (1344 Final Form, 2043 Nature is Healing). Serve para ARAM: Desordem. Fixture `opgg_mcp/aram_augments_25.txt`.
- `lol_list_items(map=ARENA_MAP_1)`: 231 itens de Arena (catalogo, sem estatistica). Fixture `opgg_mcp/items_arena_map1.json`.
- Nao ha tier list de ARAM/Arena (`lol_list_lane_meta_champions` so tem rotas) nem sinergia de Arena (`lol_get_champion_synergies` e por rota do Rift).

## 3. Mobalytics (GraphQL interno)

- `gameMode: ARAM` no filtro de `champion` -> build real (Morgana: [4,32], runas, itens; 20.577 jogos, patch 16.24). Fixture `mobalytics/aram_morgana.json`.
- `gameMode: ARENA` aceito, mas devolveu `patch: "16.9"`, `wins: 0` e `spells: null`: dado velho, nao usar.
- Introspeccao desligada; valor invalido de enum devolve 422 com o nome do enum (`GameMode`).
- O site tem tier list de sinergias da Arena (`mobalytics.gg/lol/tier-list/arena-synergies`, achada por busca); a query GraphQL dela nao foi verificada.

## 4. CommunityDragon (catalogos)

- Augments: `https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/default/v1/cherry-augments.json` (600 entradas: `id`, `nameTRA`, `rarity` `kSilver|kGold|kPrismatic`, `augmentSmallIconPath`). Cobre Arena e KIWI (171 com `augmentNameId` `ARAM_*`; icones em `UX/Cherry` ou `UX/Kiwi`). Os 56 ids distintos de `augmentPlatformIds` da gravacao 20261222-160318 (eog da Arena, fila 1750) estao TODOS nele: 1344 Final Form (prismatico, icone Kiwi), 1405 Speed Demon (prata, Kiwi), 102 Don't Chase (prata), 92 Vulnerability (ouro). A Arena atual usa tambem augments de KIWI. Fixture `communitydragon/cherry_augments_gravacao.json`.
- `https://raw.communitydragon.org/latest/cdragon/arena/en_us.json` (225 augments com `apiName`, `desc`, `dataValues`): NAO serve como catalogo, faltam 8 dos ids gravados (393, 1322, 1325, 1344, 1405, 2009, 2010, 2043). Util so para descricoes com valores.
- Icones: caminho `/lol-game-data/assets/...` mapeia para `https://raw.communitydragon.org/latest/plugins/rcp-be-lol-game-data/global/default/` + caminho em minusculas sem o prefixo (regra usual do CDragon; conferir ao implementar).
- Itens: `.../global/default/v1/items.json` tem os ids de Arena (220000..220007 "Prismatic Item"/consumiveis, 223084 Heartsteel, 223111 Mercury's Treads, 447109 Cruelty, 443061 Force Of Entropy) e todos os `itemID` vistos na Live Client Data da gravacao. Fixture `communitydragon/items_arena_amostra.json`.

## 5. Cadeia recomendada por modo

| Modo | Build (runas, feiticos, itens) | Tier list / bans | Sinergia | Augments | Catalogo |
|---|---|---|---|---|---|
| ARAM (450) | Lolalytics `build-full&queue=aram&lane=all` -> OP.GG MCP `game_mode=aram` -> Mobalytics `gameMode: ARAM` | Lolalytics `/lol/tierlist/aram/` (SSR) ou `header.wr` por campeao | composicao: sem fonte verificada | nao se aplica | items.json (mapa 12) |
| Desordem (KIWI, 2400) | OP.GG MCP `game_mode=aram` (a confirmar se mistura com KIWI) -> Lolalytics ARAM como aproximacao | sem fonte | sem fonte | OP.GG `lol_list_aram_augments` | cherry-augments.json |
| Arena (1750) | Lolalytics `arena-full` (itens, prismaticos, skills; sem runas/feiticos) | Lolalytics `/lol/tierlist/arena/` ou `arena-full.header.wr` | Lolalytics `arena-full.team` | Lolalytics `arena-full.augment*` | cherry-augments.json + items.json |

Cache separado por modo e patch. Arena depende de uma unica fonte (Lolalytics, endpoint nao documentado): o painel deve degradar para "sem dados" sem quebrar o resto.

## 6. Pendencias

- Termos de uso da Lolalytics e Mobalytics (Q-16).
- Confirmar se o OP.GG `game_mode=aram` agrega ARAM normal e Desordem juntos (sem parametro de fila).
- Mobalytics arena-synergies e MetaSRC (tem `/lol/arena/` com augments e top 3) como fontes reserva: endpoints nao verificados.
- Projetos open source de Arena: a busca nao achou repositorio com dados de sinergia; so listas estaticas de ids (darkintaqt.com/blog/arena-augments).
- Tier list sem parse de HTML: nao ha ep `mega` conhecido para tier list; validar o custo de 173 chamadas `arena-full` por patch.
- Significado de `d1`/`d2` em `team`/`enemy` e dos campos extras de `item1..6` (5o campo) nao confirmado.
