# 01: ranqueada solo, troca de rota e Thresh top

Gravacao de 2026-12-22, inicio do cenario 15:41:30Z (`t` = 0). Fila 420, solo.

| t (s) | O que acontece |
| --- | --- |
| 0 | Lobby, preferencias UTILITY / TOP |
| 38,9 | Entra na fila (Matchmaking) |
| 67,1 | Ready-check; usuario aceita em 70,1 (o daemon nao aceitou) |
| 71,9 | Champ select (PLANNING), `assignedPosition` utility, cellId local 1 |
| 83,9 | Fase de bans: sugestoes de ban vazias |
| 104 a 149 | Sugestoes de pick para suporte: Nasus, Morgana, Caitlyn/Renekton (so maestria) |
| 141 a 142 | Inimigos aparecem (18, 16); matchup Morgana utility vs Soraka pela Lolalytics |
| 154,6 | `ongoing-position-swap` Create (SENT), pedida pelo jogador local |
| 158,6 | Troca aceita: `assignedPosition` vira top |
| 166,7 | Lock Thresh (412) top; import de runas, feiticos e item set `draftsage-412-top` |
| 172,7 | Yasuo (157) aparece; matchup Thresh top vs Yasuo: Lolalytics invalida, OP.GG responde |
| 234,0 | GameStart / InProgress (~33 min de partida, resumida) |
| 2195,9 a 2220,9 | WaitingForStats, PreEndOfGame, EndOfGame (`eog-stats-block` resumido) |

Ajustes cobertos (`docs/backlog/`, um arquivo por `AJ-nn`):

- AJ-02: sugestoes de ban vazias (xfail).
- AJ-03: sugestoes de pick ignoram a rota (xfail).
- AJ-06: troca de rota depois do lock deveria reaplicar a build. Aqui a troca foi antes do
  lock; o teste usa uma variante que muda a rota depois do lock (xfail).
- AJ-07: preferencias do lobby (UTILITY/TOP) deveriam pre-carregar builds na fila (xfail).
- AJ-08: rota manual do painel nao deveria vencer `assignedPosition` em ranqueada (xfail).
- AJ-04: sugestoes piscam entre ranqueador e advisor a cada recalculo (xfail, com
  ranqueador falso que alterna as fontes).
- AJ-11: payload invalido da Lolalytics para Thresh top vs Yasuo; o teste basico imita a falha e
  confere o fallback para OP.GG; o xfail confere que payload sem `summary` nao abre o breaker.
- AJ-01: o ready-check anterior (15:34:51Z) fica no cenario `real_queue_ready_check.jsonl`.
