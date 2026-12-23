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
