# 02: flex em grupo, Caitlyn bottom vs Kai'Sa

Gravacao de 2026-12-22, inicio do cenario 16:18:45Z (`t` = 0), logo depois do fim do
cenario 01 (snapshot em EndOfGame).

| t (s) | O que acontece |
| --- | --- |
| 4,4 | Lobby (solo, 420, UTILITY / TOP) |
| 46,6 | Amigo entra no lobby; em 62,6 a fila muda para flex (440) |
| 111,4 a 116,3 | Fila iniciada e cancelada |
| 119,4 | Preferencias viram FILL / UNSELECTED |
| 133,6 a 140,8 | Segunda fila cancelada (outro amigo vai entrar) |
| 151,3 a 155,5 | Terceiro membro entra; preferencias BOTTOM / FILL |
| 163,6 | Fila (Matchmaking) |
| 335,7 | Ready-check; usuario aceita em 337,3 (~1,5 s) |
| 341,6 | Champ select, `assignedPosition` bottom, cellId local 5 |
| 379 a 387 | Sugestoes de pick: Nasus, Caitlyn, Renekton (ranker e depois advisor) |
| 419,9 | Lock Caitlyn (51); import `draftsage-51-bottom` |
| 446,7 | Kai'Sa (145) aparece; matchup: parser da Lolalytics quebrou (startSet vazio), OP.GG responde |
| 516,8 | GameStart / InProgress (~36 min, resumida) |
| 2703,0 a 2714,4 | Fim de jogo |

Ajustes cobertos (`docs/backlog/`, um arquivo por `AJ-nn`):

- AJ-02 e AJ-03 (xfail): bans vazios, Nasus/Renekton sugeridos para bottom.
- AJ-07 (xfail): preferencias mudam varias vezes no lobby antes da fila; nada e pre-carregado.
- AJ-09: crash do parser com startSet vazio (corrigido em 9d568a9, contrato em
  `test_matchup_providers.py`); o teste imita a falha ao vivo e confere o fallback OP.GG.
- AJ-10 (xfail): auto-accept agendou e pulou com `ready_check_over` porque o usuario aceitou
  antes; o motivo do pulo ainda nao aparece no estado.
