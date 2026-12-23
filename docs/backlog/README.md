<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Backlog de ajustes

Itens que sairam do uso real e das pendencias das fases anteriores. Um arquivo por item
(`AJ-nn.md`). Anotacoes rapidas continuam entrando em `docs/ajustes-pendentes.md` (caixa de
entrada) e viram item aqui com o proximo numero livre. Ids sao estaveis: nunca renumerar.

## Regras

- **Prioridade.** P0: afeta a partida real ou dado do usuario (aceite perdido, build errada
  gravada, runas/item sets apagados, vazamento). P1: sugestao ou informacao errada ou ausente na
  champ select, sem escrita errada. P2: UX, visual, desempenho ou ferramenta de teste. P3: release,
  infraestrutura e pendencias sem efeito na partida.
- **Esforco.** P: ate meio dia. M: 1 a 2 dias. G: 3 dias ou mais.
- **Status.** pendente, em andamento, em validacao (feito, falta ver ao vivo), a verificar ao vivo
  (so verificacao), feito.
- **Teste.** Item que um cenario reproduz em teste automatico tem teste em `daemon/tests/integration/test_replay_cenarios.py`
  marcado `xfail(strict=True, reason="AJ-nn: ...")`. Ao resolver, o teste passa a passar, o
  `strict` derruba a suite e o xfail tem de sair no mesmo commit. Conferir o motivo com
  `uv run pytest tests/integration/test_replay_cenarios.py --runxfail`.
- **Validacao em 3 niveis** (AJ-05): teste automatico com cenario, replay visual no client real e,
  quando houver escrita real na LCU, sala custom com bots. Nunca Co-op vs IA.

Cenarios (`daemon/tests/scenarios/real/`, partidas de 2026-12-22): `01` ranqueada solo com troca de
rota e Thresh top vs Yasuo; `02` flex em grupo, Caitlyn vs Kai'Sa; `03` flex, Ezreal vs Jinx;
`04` Arena (1750) com ready-checks aceitos pelo daemon, pick -3 e augments no fim de jogo; `05` ARAM:
Desordem (2400, mapa 12) com troca para Morgana; `06` convite de amigo recebido e aceito.
`real_queue_ready_check.jsonl` e o ready-check das 15:34:51Z que o auto-accept nao aceitou.

## Itens

| Id | Titulo | Area | Tipo | Prioridade | Esforco | Status | Cenarios |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [AJ-01](AJ-01.md) | Auto-accept nao aceitou o ready-check real | daemon | bug | P0 | M | feito (4df8324); falta aceite ao vivo (AJ-10) | `real_queue_ready_check.jsonl` |
| [AJ-02](AJ-02.md) | Sugestoes de ban vazias | daemon | bug | P1 | M | feito (6184e2f); revisao do lote 1 (e7e896b): intent de aliado fora das sugestoes | 01, 02, 03 |
| [AJ-03](AJ-03.md) | Sugestoes de pick ignoram a rota | daemon | bug | P1 | M | feito (5265133) | 01, 02, 03 |
| [AJ-04](AJ-04.md) | Painel pisca entre sugestoes do ranqueador e do advisor | painel | UX | P2 | P | em validacao: codigo feito (ce2d8a7, revisao e7e896b); falta ver no client | 01, 03 |
| [AJ-05](AJ-05.md) | Modo replay visual no client real | daemon | melhoria | P1 | G | feito (858189d) | nenhum (toca todos) |
| [AJ-06](AJ-06.md) | Troca de rota deve recalcular tudo e reaplicar a build | daemon | bug | P0 | M | em validacao: codigo feito (11f2a24); falta ver no client | 01 (variante com troca depois do lock) |
| [AJ-07](AJ-07.md) | Preferencias do lobby e troca de posicao pre-carregam builds | daemon | melhoria | P2 | M | pendente | 01, 02 |
| [AJ-08](AJ-08.md) | Rota manual do painel vence assignedPosition | daemon | bug | P1 | P | em validacao: codigo feito (d235869); falta ver no client | 01 |
| [AJ-09](AJ-09.md) | Parser Lolalytics quebra com startSet contendo pedaco vazio | daemon | bug | P1 | P | feito (9d568a9) | 02 |
| [AJ-10](AJ-10.md) | Auto-accept: aceite pelo daemon ao vivo e motivo do pulo no estado | daemon | melhoria | P1 | P | em validacao: codigo feito (34de4a4, painel 9e65ea9); falta aceite ao vivo | 02 |
| [AJ-11](AJ-11.md) | Payload invalido da Lolalytics (Thresh top vs Yasuo) abre o breaker | daemon | bug | P1 | P | feito (c8c4045) | 01 |
| [AJ-12](AJ-12.md) | Gravador sem respostas das fontes externas | gravador | melhoria | P2 | M | pendente | nenhum (afeta todos) |
| [AJ-13](AJ-13.md) | Botao Testar da secao Claude sem feedback | painel | UX | P2 | P | em validacao: codigo feito (6f5b508); falta ver no client | nenhum |
| [AJ-14](AJ-14.md) | Secao Plugins da comunidade nunca vista no client | painel | UX | P2 | P | a verificar ao vivo | nenhum |
| [AJ-15](AJ-15.md) | Card de matchup nunca visto no client real | painel | UX | P2 | P | a verificar ao vivo | 01, 02, 03 (so replay visual) |
| [AJ-16](AJ-16.md) | Advisor via CLI lento na primeira chamada | daemon | melhoria | P2 | P | pendente | nenhum |
| [AJ-17](AJ-17.md) | Status do advisor "disabled" na inicializacao e a cada reconfiguracao | daemon | bug | P2 | P | feito (a847bc6) | nenhum (evidencia em `daemon.jsonl` da gravacao bruta) |
| [AJ-18](AJ-18.md) | Icones de runas no card de matchup | painel | melhoria | P3 | P | pendente | nenhum |
| [AJ-19](AJ-19.md) | JSON Schema das fatias do estado para o CI do painel | daemon | melhoria | P3 | M | pendente | nenhum |
| [AJ-20](AJ-20.md) | Updater com manifesto Ed25519 | instalador | melhoria | P3 | G | pendente | nenhum |
| [AJ-21](AJ-21.md) | Assinatura do desinstalador | instalador | melhoria | P3 | P | pendente | nenhum |
| [AJ-22](AJ-22.md) | Pengu fora da pasta padrao e Pengu 1.2 | instalador | melhoria | P3 | M | pendente | nenhum |
| [AJ-23](AJ-23.md) | Limpeza por usuario no desinstalador | instalador | bug | P3 | M | pendente | nenhum |
| [AJ-24](AJ-24.md) | Suite de testes lenta com os replays | daemon | melhoria | P3 | P | pendente | nenhum |
| [AJ-25](AJ-25.md) | Suporte por modo de jogo (ARAM, Arena e variantes); ids de campeao <= 0 | daemon, painel | melhoria | P1 | G | em validacao: codigo feito (36edc4e, revisao 79b39b2 e e7e896b); falta ver no client (lote 1) | 04, 05 |
| [AJ-26](AJ-26.md) | Aceitar convites automaticamente de amigos escolhidos | daemon, painel | melhoria | P2 | M | em validacao: codigo feito (75b295d, revisao 5ad2a4d); endpoint de aceite a verificar ao vivo (lote 1) | 06 |
| [AJ-27](AJ-27.md) | Cobrir o TFT standalone (client Unreal separado), sem injecao | daemon, janela propria | melhoria | P2 | G | pesquisa e testes de leitura feitos; desenho a decidir | nenhum (gravacao tft-*.jsonl) |

## Ordem de execucao proposta

### Lote 1: P0/P1 que afetam a proxima partida

1. [AJ-03](AJ-03.md) Sugestoes de pick ignoram a rota (P1, M)
2. [AJ-06](AJ-06.md) Troca de rota deve recalcular tudo e reaplicar a build (P0, M)
3. [AJ-02](AJ-02.md) Sugestoes de ban vazias (P1, M)
4. [AJ-08](AJ-08.md) Rota manual do painel vence assignedPosition (P1, P)
5. [AJ-11](AJ-11.md) Payload invalido da Lolalytics (Thresh top vs Yasuo) abre o breaker (P1, P)
6. [AJ-10](AJ-10.md) Auto-accept: aceite pelo daemon ao vivo e motivo do pulo no estado (P1, P)
7. [AJ-05](AJ-05.md) Modo replay visual no client real (P1, G)

Primeiro AJ-03 (filtro de rota), base de AJ-06 e AJ-02. AJ-06 e o unico P0 aberto: build
errada aplicada na partida real. AJ-08 e AJ-11 sao pequenos. AJ-10 fecha na proxima fila sem aceite
manual. AJ-05 (decidido com o usuario) entra no lote para validar os demais no client.

### Lote 2: P2 de UX e qualidade das sugestoes

1. [AJ-04](AJ-04.md) Painel pisca entre sugestoes do ranqueador e do advisor (P2, P)
2. [AJ-17](AJ-17.md) Status do advisor "disabled" na inicializacao e a cada reconfiguracao (P2, P)
3. [AJ-13](AJ-13.md) Botao Testar da secao Claude sem feedback (P2, P)
4. [AJ-16](AJ-16.md) Advisor via CLI lento na primeira chamada (P2, P)
5. [AJ-07](AJ-07.md) Preferencias do lobby e troca de posicao pre-carregam builds (P2, M)
6. [AJ-12](AJ-12.md) Gravador sem respostas das fontes externas (P2, M)
7. [AJ-14](AJ-14.md) Secao Plugins da comunidade nunca vista no client (P2, P)
8. [AJ-15](AJ-15.md) Card de matchup nunca visto no client real (P2, P)

AJ-14 e AJ-15 sao verificacoes visuais e saem junto com o replay visual (AJ-05).

### Lote 3: P3 (release e infraestrutura)

1. [AJ-19](AJ-19.md) JSON Schema das fatias do estado para o CI do painel (P3, M)
2. [AJ-18](AJ-18.md) Icones de runas no card de matchup (P3, P)
3. [AJ-24](AJ-24.md) Suite de testes lenta com os replays (P3, P)
4. [AJ-21](AJ-21.md) Assinatura do desinstalador (P3, P)
5. [AJ-20](AJ-20.md) Updater com manifesto Ed25519 (P3, G)
6. [AJ-22](AJ-22.md) Pengu fora da pasta padrao e Pengu 1.2 (P3, M)
7. [AJ-23](AJ-23.md) Limpeza por usuario no desinstalador (P3, M)

Sem impacto na partida; puxar quando for preparar release.
