<!-- SPDX-License-Identifier: GPL-3.0-only -->
# 05: ARAM: Desordem, troca Aurelion Sol por Morgana

Gravacao `20261222-160318`, inicio do cenario 19:40:37Z (`t` = 0). Fila 2400, `gameMode` KIWI,
mapa 12. Grupo de 2 formado pelo convite do cenario 06 (o usuario nao e lider).

| t (s) | O que acontece |
| --- | --- |
| 0 | Lobby do amigo (2400, KIWI, 2 membros) |
| 16,8 | Fila (Matchmaking) |
| 29,3 | Ready-check; aceito em ~31 sem `action.executed` do daemon |
| 34,1 | Champ select (cell local 9), 5 contra 5, `theirTeam` com campeoes 0 |
| 39 a 46 | Banco (`benchChampions`) cresce de 1 para 6 campeoes enquanto os aliados recebem os seus; `allowRerolling` true, `rerollsRemaining` 0 |
| 49,0 | Campeao atribuido ao usuario: Aurelion Sol (136), acao de pick ja `completed` |
| 51,8 | Import ao vivo de runas, feiticos [4, 12] e item set `draftsage-136-middle` (mapa 11) |
| 58,1 | Troca com o aliado da cell 5: `trades` com `state` SENT |
| 60,1 | Troca feita: usuario com Morgana (25), `current-champion` 25 |
| 64,7 | Novo import de Rift: `draftsage-25-middle`; matchup com rota inferida utility |
| 80,9 | GameStart / InProgress (~20 min de partida, resumida) |
| 1303,5 | `eog-stats-block` comum (queueType KIWI) |
| 1330,8 | EndOfGame |

Ajustes cobertos: AJ-25 (sem rota, build de ARAM com item set do mapa 12 e sem Teleporte; xfail).
O basico confere fases, champ select (cell 9, campeao final 25 depois da troca) e o aceite.
