<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Validacao no client: lote 1

Roteiro da fase final, feita junto com o usuario depois da confirmacao dele. O codigo dos itens
esta commitado e a suite automatica passa (cenarios 01, 02 e 03 em
`daemon/tests/integration/test_replay_cenarios.py`, sem xfail de AJ-02, AJ-03, AJ-06, AJ-08,
AJ-10 e AJ-11). Entram tambem AJ-04, AJ-13, a fatia do auto-accept no painel (AJ-10), os
modos de jogo (AJ-25, cenarios 04 e 05), o aceite de convites (AJ-26, cenario 06) e as correcoes
da revisao dos itens novos (secao "Revisao"). Nada daqui foi executado no client.

## Preparacao

1. Fechar partidas em andamento; parar o daemon instalado (`draftsage stop`).
2. Atualizar o daemon e o painel a partir do `main` atual (inclui a revisao do lote 1).
3. Subir o daemon normal e conferir `GET /v1/health` com `mode: "normal"`.
4. Para os passos com replay: `scripts/replay-visual.ps1` com o cenario pedido; ao terminar,
   `scripts/replay-voltar.ps1` para voltar ao daemon normal.

## AJ-05: modo replay visual

1. `scripts/replay-visual.ps1` com `daemon/tests/scenarios/real/01-*` e `--velocidade 4`.
2. Conferir que o painel do client conecta ao daemon em replay e mostra o selo
   "REPLAY <cenario> t=mm:ss" fora da champ select.
3. Pausar, continuar e reiniciar pelo selo; o tempo do selo para, segue e volta a 00:00.
4. Durante a champ select do cenario, o client real continua no lobby (nenhuma tela muda).
5. Abrir `logs/replay-<cenario>-escritas.jsonl`: as escritas do daemon estao la.
6. Depois de reiniciar o cenario, anotar se as features repetem o import na mesma champ select.
7. `scripts/replay-voltar.ps1`: o painel volta a seguir a fase da LCU real.

## AJ-02 e AJ-03: sugestoes de ban e de pick pela rota

1. Em replay (cenarios 01, 02 e 03) ou numa partida real com `pick_ban_suggest` ligado.
2. Na vez de ban: aparecem ate 3 sugestoes, todas com motivo, nenhuma ja banida ou escolhida.
3. Na vez de pick: as sugestoes sao da rota atribuida (ex.: top no 01), sem campeoes de outra rota.
4. Repetir com a internet desligada: as sugestoes de ban continuam vindo (lane meta do cache).

## AJ-06: troca de rota recalcula e reaplica a build

1. Sala custom com bots, `auto_import` ligado, campeao travado numa rota.
2. Trocar a rota no seletor do painel: runas, feiticos e item set (`draftsage-<id>-<rota>`) da rota
   nova aparecem no client; as sugestoes mudam para a rota nova.
3. Escolher a mesma rota de novo: nada e reescrito.
4. Voltar para a rota anterior: a build dela e aplicada de novo (revisao do lote 1).
5. Trocar duas vezes rapido: a build final no client e a da ultima rota escolhida.

## AJ-08: rota atribuida vence a manual em fila com rota

1. Ranqueada ou normal draft: escolher outra rota no seletor do painel.
2. O card de matchup continua na rota atribuida, mostra a origem "atribuida" e o aviso de rota
   manual ignorada.
3. Sala custom ou blind: a rota manual vale e o card mostra a origem "manual".

## AJ-10 e AJ-01: auto-accept

1. `auto_accept` ligado, entrar na fila e deixar o daemon aceitar o ready-check.
2. `GET /v1/state`, fatia `auto_accept.last`: `outcome: "accepted"` com o atraso usado.
3. Aceitar na mao antes do atraso: `outcome: "skipped"`, `reason: "already_accepted"`.
4. Recusar na mao: `reason: "declined"`. Desligar a funcao: `reason: "feature_inactive"`.
5. Aba Funcoes do painel, abaixo do atraso: "Ultimo ready-check: aceito pelo draftsage" (ou
   "pulado" com o motivo), com o horario.

## AJ-04: sugestoes nao piscam

1. Em replay do cenario 01 ou 03 com o advisor ligado, ou numa partida real.
2. Depois da primeira lista com origem "ia", cada recalculo deixa a lista na tela com opacidade e o
   aviso "Atualizando"; ela nao troca por uma lista so de "regra" e a ordem nao muda.
3. Na passagem de ban para pick a lista de ban some (nao e reaproveitada).
4. Com varios recalculos seguidos (aliados mudando o hover rapido), a lista final e a do recalculo
   mais novo; uma resposta atrasada de um recalculo antigo nao volta para a tela (revisao do lote 1).

## AJ-13: botao Testar da secao Claude

1. Aba Funcoes, secao Claude, clicar em Testar.
2. O botao vira "Testando..." desabilitado e aparece o aviso de espera logo abaixo, visivel sem
   rolar.
3. Ao terminar: "Respondeu via <backend>, modelo <modelo>, em N ms". Sem backend: "Teste falhou:"
   com a mensagem do daemon.

## AJ-11: Lolalytics sem summary

1. Em replay do cenario 01 (Thresh top vs Yasuo), ou num confronto raro real.
2. O card de matchup mostra dado de outra fonte (OP.GG) ou "sem dados", sem erro.
3. `logs/daemon.jsonl`: aparece `matchup.no_data` da Lolalytics, sem `matchup.invalid_payload`,
   e os confrontos seguintes continuam consultando a Lolalytics (breaker fechado).

## AJ-17: status do advisor

1. Reiniciar o daemon com a chave ou o CLI do Claude configurado.
2. A secao Claude do painel mostra "iniciando" e depois "pronto", sem passar por "desligado".
3. Mudar uma opcao do advisor: o status segue "pronto" durante a reconfiguracao.
4. Sem chave e com backend CLI: a funcao nao aparece como "sem chave da API".

## AJ-25: modos de jogo (ARAM, Arena)

1. Replay visual dos cenarios 04 (Arena) e 05 (ARAM: Desordem) com `scripts/replay-visual.ps1`
   e, depois, partidas reais dos dois modos.
2. Na champ select o painel mostra "Modo: Arena (trios, sem rotas)" ou "Modo: ARAM (sem rotas)";
   `GET /v1/state` tem a fatia `mode` e `champ_select.mode` iguais.
3. Arena: sem card de matchup nem de build; sugestoes de ban com "de top 3 na Arena" e nenhuma ja
   banida; card "Arena" com o trio (lock ou hover do parceiro) e as duplas, que mudam a cada hover
   do parceiro. Pick -3 (escolha especial) nao gera aviso `builds.provider_failed` no log.
4. Arena ao travar: nenhuma escrita em `/lol-perks` nem em `my-selection`; aparece o item set
   `[draftsage] <campeao> Arena` (mapa 30) se a Lolalytics responder.
5. ARAM: card "Build de ARAM" sem rota; ao travar (ou trocar de campeao) runas e item set
   `draftsage-<id>-aram` no mapa 12, feiticos sem Teleporte.
6. Aba Funcoes, tabela "Por modo": desmarcar "Importar runas" no ARAM e conferir que a proxima
   partida de ARAM nao grava runas; caixas cinza onde a funcao nao se aplica.
7. Sala custom de ARAM com bots, para ver escrita real sem fila. A VERIFICAR: se o client deixa
   criar sala personalizada no Abismo Uivante com bots, e qual `queueId` a sessao traz (a tarefa
   citou 3200/3210 como exemplo; nenhum dos dois foi visto nas gravacoes). Sem fila conhecida, o
   modo vem do `gameMode` ARAM da sessao do gameflow: conferir em `GET /v1/state` que `mode.mode`
   e `champ_select.mode` dizem `aram` e anotar `queue_id` e `game_mode` vistos. Se nao der para
   criar a sala, ficar com a partida real de ARAM.
8. ARAM com troca de campeao (banco ou troca com aliado) e volta ao campeao anterior: a build do
   campeao atual fica no client a cada troca, inclusive na volta (revisao do lote 1).
9. Import manual pelo painel na champ select de ARAM ou Arena: so a build do modo da champ select;
   pedido de outro modo responde 409 `unsupported_mode` (revisao do lote 1).

## AJ-26: aceitar convite de amigo

1. Aba Funcoes: ligar "Aceitar convites de amigos" (aceite de risco) e, na secao Convites, marcar
   um amigo. Conferir que marcar o amigo sozinho nao liga a automacao.
2. Com voce sozinho e fora de fila (fase None ou Lobby, sem buscar partida), o amigo marcado envia
   convite pelo client dele.
3. Entre 1,5 e 4,5 s o daemon aceita: `logs/daemon.jsonl` com `invites.accepted`, toast "Convite de
   <amigo> aceito automaticamente." e voce no lobby do amigo. Anotar o status do POST em
   `/lol-lobby/v2/received-invitations/{id}/accept` (o caminho nunca foi visto ao vivo; se vier 404,
   trocar `INVITE_ACCEPT_PATH` em `daemon/src/draftsage/lcu/policy.py`).
4. Amigo nao marcado convida: nada acontece, sem toast.
5. Voce num lobby com outra pessoa e o amigo marcado convida: nao aceita, motivo "voce esta num
   grupo com outras pessoas".
6. Convite recebido na fila, na champ select ou em partida: nao aceita; se ainda estiver pendente
   quando a fase voltar para Lobby, aceita.
7. Desmarcar o amigo durante o atraso: nada aceito e nenhum aviso (revisao do lote 1).

## Revisao do lote 1 (itens novos)

Correcoes com teste automatico; falta ver no client:

1. Sugestoes de ban e de pick nao trazem campeao com intent declarado por aliado (ex.: duo na
   flex do cenario 02): `champ_select.ally_pick_intent_ids` no estado.
2. Arena: o hover da minha vez de ban nao conta como meu campeao nas duplas evitadas; as
   sugestoes de ban seguem a maior taxa de top 3 e nao mudam ao passar o cursor no ban.
3. Na champ select sem modo conhecido (sala custom com fila fora da tabela) o painel mostra os
   cards do Rift, como o daemon, e nao os do modo da partida anterior.
4. Convite: se o lobby atual nao puder ser lido no aceite, o daemon nao aceita (motivo "nao deu
   para ler o lobby atual"), para nao tirar voce de um grupo.

## Registro

Para cada item: data, fila ou cenario usado, resultado (ok ou falhou) e, se falhou, o log do
daemon (`logs/daemon.jsonl`) do intervalo. Item aprovado vira "feito" no `README.md` do backlog.

## Resultado (2026-12-22 e 2026-12-23)

Executado pelo agente com a maquina liberada pelo usuario (sem fila, sem Co-op vs IA, sem TFT).
Daemon de dev do `main` (e831712, 36a7621), painel identico ao servido (sha256 af7dcab5...).
Suite: daemon 434 passed, 2 xfailed (ruff e mypy limpos); painel 116 testes, typecheck e build ok.
Escritas do replay: `%LOCALAPPDATA%\draftsage\logs\replay-<cenario>-escritas.jsonl`. Sala custom:
`evidencias/validacao-lote1-custom-2026-12-23.log`. Runas e item sets da LCU real conferidos
contra um snapshot antes e depois dos replays (iguais) e restaurados apos as salas custom.

| Item | Resultado | Evidencia e observacoes |
| --- | --- | --- |
| Preparacao | ok | daemon normal (`mode: normal`), `ws.welcome` do painel a cada recarga da UX |
| AJ-05 | ok (parcial) | `evidencias/AJ-05-selo-pausado.png` (so o estado pausado); pausar, continuar e reiniciar pela API do selo, nao pelos botoes (o clique por script no CEF nao chega); reiniciar volta ao primeiro evento (`t` do cenario, 00:10 no 04, correcao e831712); client real ficou no lobby; escritas so no FakeLcu (porta do FakeLcu no log, nenhuma na 16594); reiniciar o 03 na mesma champ select: NAO COMPROVADO (no `daemon.log`, depois do reinicio de 18:26:30Z a acao de pick ainda estava aberta as 18:26:45Z e o daemon parou as 18:26:55Z; nao ha prova de que o lock em t=185,8 foi tocado de novo, entao a falta de escrita nova nao mostra nada); `replay-voltar.ps1` ok |
| AJ-02 | ok em replay | `AJ-02-sugestoes-ban-cenario01.png`, `AJ-02-intent-aliado-fora-picks-ia-cenario02.png`; sala custom 3110: bans vazios (bannable com 1 campeao), vira AJ-33; sem internet: NAO TESTADO |
| AJ-03 | ok | `AJ-03-sugestoes-pick-suporte-cenario01.png`, `AJ-03-sugestoes-pick-topo-apos-troca-cenario01.png`; custom 3110 com top manual: Renekton, Yasuo, Zac |
| AJ-04 | ok em replay | `AJ-04-atualizando-lista-ia-cenario02.png`, `AJ-04-lista-ia-apos-recalculo-cenario02.png`; resposta atrasada so em teste automatico |
| AJ-06 | ok (custom 3110, Garen) | lock em top grava runas, feiticos e `draftsage-86-top`; middle reaplica (`[draftsage] Garen middle`); middle de novo nao escreve; volta para top reaplica; duas trocas rapidas terminam em top |
| AJ-08 | ok | ranqueada (replay 01): `AJ-08-rota-manual-ignorada-ranqueada.png`; custom 3110: `position_source: manual` com `assignedPosition` utility |
| AJ-10 e AJ-01 | ok | ao vivo pelo daemon: 2026-12-22 8 POSTs `ready-check/accept` 204 entre 19:06:24Z e 20:27:54Z (atraso 1,7 a 4,4 s) e ranqueada 2026-12-23 15:20:46Z (3629 ms); aba Funcoes: `AJ-10-ultimo-ready-check-aceito-ao-vivo.png`; replay 04 pausado em 00:59,5: POST de aceite no FakeLcu, `outcome: accepted`, 4494 ms (`AJ-10-replay04-aceito-pelo-draftsage.png`); aceite manual, recusa e funcao desligada ao vivo: NAO TESTADO (exigem fila real) |
| AJ-11 | ok | `AJ-11-thresh-vs-yasuo-opgg-cenario01.png`; `matchup.no_data` da Lolalytics em 21:34:16Z, sem `invalid_payload`, consultas seguintes a Lolalytics com 200 |
| AJ-13 | ok | `AJ-13-testar-aguardando.png`, `AJ-13-testar-resultado.png`; `POST /v1/advisor/test` em 2026-12-23: claude_cli, haiku, 3443 ms |
| AJ-17 | ok no daemon | tres subidas do daemon: `advisor.status` lido por polling de `GET /v1/state` (nao no painel) foi `starting` e depois `ready` em 2 a 4 s, sem `disabled`; texto "iniciando"/"pronto" no painel: NAO COMPROVADO (sem print); reconfiguracao do advisor e item 4: NAO TESTADO |
| AJ-25 | ok em replay e custom | Arena: `AJ-25-arena-ban-top3-cenario04.png`, `AJ-25-arena-pick-trio-cenario04.png`, `AJ-25-arena-lock-nautilus-cenario04.png`, so o item set `[draftsage] Nautilus Arena` (mapa 30), sem `/lol-perks` nem `my-selection`, sem `builds.provider_failed` no replay; ARAM: `AJ-25-aram-build-morgana-cenario05.png`; sala custom 3200 (fila listada como Available; 3210, 3220 e 3270 tambem): `mode` e `champ_select.mode` aram, queue 3200, game_mode ARAM, lock Morgana grava `[draftsage] Morgana ARAM` e `draftsage-25-aram` (mapa 12), feiticos 4 e 32 (sem Teleporte), import manual de Rift responde 409 `unsupported_mode`; tabela Por modo e troca de campeao em ARAM real: NAO TESTADO |
| AJ-26 | ok ao vivo (usuario) | 2026-12-22 22:18:45Z: POST `/lol-lobby/v2/received-invitations/{id}/accept` 204, atraso 3159 ms, amigo marcado; replay 06: aceite so no FakeLcu; itens 4 a 7: NAO TESTADO (exigem outra pessoa) |
| Revisao 1 e 2 | ok em replay | intent de aliado fora (cenario 02); Arena sem mudar bans no hover (cenario 04) |
| Revisao 3 e 4 | NAO TESTADO | painel preso na aba Funcoes (clique por script nao chega ao CEF); convite exige outra pessoa |

Achados: o teste de vazamento falhava porque o `daemon.jsonl` da gravacao (gravador ainda ligado)
passou a ter o log do daemon em replay, com os valores falsos (36a7621); ready-check transitorio de
sala custom aparece como "aceite recusado: policy_blocked" (AJ-32, o PolicyGuard barrou, nada
escrito); bans vazios em sala custom (AJ-33). Na sala ARAM o cancelamento chegou tarde e o jogo
abriu: fechado com WM_CLOSE, fase None.

## Verificacao independente (2026-12-23)

Conferencia das evidencias citadas acima, sem repetir a validacao.

- Comprovado pelos arquivos: escritas do replay so no FakeLcu (portas 27425 e 29351 no
  `daemon.log`; o log do client real fica em fase None nas janelas dos replays de hoje); AJ-06 e
  AJ-25 ARAM custom (log `evidencias/validacao-lote1-custom-2026-12-23.log` e escritas na 16594 so
  entre 18:12Z e 18:18Z); AJ-08 custom (`position_source: manual`); AJ-03 custom (58, 157, 154);
  AJ-11 (`matchup.no_data` 21:34:16Z, Lolalytics seguinte com 200); AJ-10/AJ-01 (aceite real
  15:20:46Z, 3629 ms, ranqueada 420; replay 04 17:57:07Z); AJ-26 (aceite 204 22:18:45Z, 3159 ms);
  AJ-13 e AJ-25 Arena pelos prints.
- Suite do daemon rodada de novo nesta verificacao: 434 passed, 2 skipped, 2 xfailed.
- Rebaixado: AJ-05 passo 6 (reiniciar nao repete o import) e AJ-17 no painel, para NAO COMPROVADO.
- Pagina de runas: o snapshot inicial (tirado as 17:43Z, depois da ranqueada) ja tinha a
  643429350 `[draftsage] Morgana utili` como atual, porque o import da ranqueada das 15:22Z trocou a
  pagina; a restauracao para esse estado bate com o snapshot. A pagina 2013571382 "Nasus" esta
  intacta, mas nao e a atual.
