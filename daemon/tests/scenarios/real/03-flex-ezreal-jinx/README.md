# 03: flex em grupo, Ezreal bottom vs Jinx

Gravacao de 2026-12-22, inicio do cenario 17:04:10Z (`t` = 0), logo depois do fim do
cenario 02 (snapshot em EndOfGame).

| t (s) | O que acontece |
| --- | --- |
| 5,3 | Lobby flex (440) com um amigo, preferencias BOTTOM / FILL |
| 89,8 | Terceiro membro entra |
| 93,9 | Fila (Matchmaking) |
| 100,7 | Ready-check; usuario aceita em 101,8 (~1,1 s) |
| 104,8 | Champ select, `assignedPosition` bottom, cellId local 1 |
| 136 a 151 | Sugestoes de pick: Nasus, Morgana/Renekton, Caitlyn (ranker, depois advisor) |
| 173,0 | Jinx (222) aparece; matchup aguarda o campeao |
| 185,8 | Lock Ezreal (81); import `draftsage-81-bottom`; matchup vs Jinx pela Lolalytics |
| 286,9 | GameStart / InProgress (~10 min, resumida) |
| 864,8 a 891,8 | Fim de jogo e fase None |

Ajustes cobertos (`docs/backlog/`, um arquivo por `AJ-nn`):

- AJ-02 e AJ-03 (xfail): bans vazios, Nasus/Morgana/Renekton sugeridos para bottom.
- Caminho feliz do matchup: Lolalytics responde sem fallback.
