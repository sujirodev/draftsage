<!-- SPDX-License-Identifier: GPL-3.0-only -->
# 04: Arena, ready-checks aceitos pelo daemon e Nautilus

Gravacao `20261222-160318`, inicio do cenario 19:05:20Z (`t` = 0). Fila 1750, `gameMode` CHERRY,
mapa 30. Arena com 18 jogadores em 6 trios.

| t (s) | O que acontece |
| --- | --- |
| 10,9 | Lobby da Arena (1 membro) |
| 12,8 | Fila (Matchmaking) |
| 59,1 a 100,1 | Tres ready-checks aceitos pelo daemon (64,1; 75,5; 90,2); todos voltam para a fila com `StrangerNotReady` |
| 248,1 | Ready-check aceito pelo daemon em 252,5 (`EveryoneReady`) |
| 253,6 | Champ select 1 (cell local 4): fase de ban simultaneo, ban 122 em 276,6 |
| 293 a 298,9 | Picks com id -3: intent -3 da cell 5 e depois a cell local trava -3 (`current-champion` -3) |
| 314,3 | Champ select apagada, volta para a fila sem partida |
| 315,1 a 331,0 | Mais dois ready-checks aceitos pelo daemon (318,8 e 331,0) |
| 333,1 | Champ select 2 (cell local 3); trio visivel nas cells 3, 4 e 5 |
| 339,1 | Parceiro (cell 5) mostra intent 901; trava 901 em 392,7 |
| 366,9 | Ban 122 da cell local |
| 387,3 a 388,1 | Intent e lock Nautilus (111); build `error` e matchup com rota inferida utility |
| 424,1 | GameStart / InProgress (~28 min de partida, resumida) |
| 2095,6 | `gameclient-eog-stats-block` com `augmentPlatformIds` dos 18 jogadores |
| 2095,7 | WaitingForStats, PreEndOfGame (o convite do cenario 06 chega logo depois) |

Formato real (detalhes em `docs/backlog/AJ-25.md`):

- `myTeam` tem as 18 cells (todas `team` 1) e `theirTeam` vem vazio. So o trio do usuario vem
  `nameVisibilityType` VISIBLE com puuid; os outros 15 vem HIDDEN e sem puuid.
- Ban por cell (acao `ban` simultanea) com `bans.numBans` 0 e listas vazias.
- Feiticos da Arena 2201/2202 em `spell1Id`/`spell2Id`.
- No fim, so o `gameclient-eog-stats-block` (o `eog-stats-block` comum nao vem).

Ajustes cobertos: AJ-25 (sem rota, sem import de runas/feiticos, ids <= 0 sem consulta a fontes,
bans por taxa de vitoria; xfail) e AJ-10 (aceite pelo daemon ao vivo: basico).
