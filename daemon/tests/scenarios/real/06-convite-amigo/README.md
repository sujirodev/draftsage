<!-- SPDX-License-Identifier: GPL-3.0-only -->
# 06: convite de amigo recebido e aceito

Gravacao `20261222-160318`, inicio do cenario 19:40:20Z (`t` = 0), logo depois da Arena do
cenario 04. Sem partida e sem Live Client Data (`live.jsonl.gz` vazio).

| t (s) | O que acontece |
| --- | --- |
| 0 | PreEndOfGame da Arena |
| 10,5 | `/lol-lobby/v2/received-invitations` Update com um convite `Pending` (ainda em PreEndOfGame) |
| 10,8 | `gameclient-eog-stats-block` Delete |
| 11,0 | Fase Lobby: o client cria o lobby proprio da Arena (1750, 1 membro, usuario lider) |
| ~16 | Usuario aceita o convite no client |
| 16,4 | `received-invitations` vazio e lobby do amigo (2400, KIWI, mapa 12, 2 membros, usuario nao lider) |
| 16,4 a 16,8 | Oscilacao: lobby volta ao da Arena, convite reaparece `Pending`, depois `[]` e lobby do amigo de novo |

Formato do convite (`received-invitations` e uma lista): `invitationId` (uuid), `invitationType`
`party`, `state` `Pending`, `canAcceptInvitation`, `isSelfInvite`, `fromPuuid`, `fromSummonerId`,
`fromSummonerName` (vazio), `restrictions` (lista), `timestamp` (texto em ms, hora do envio) e
`gameConfig` com `gameMode`, `inviteGameType`, `mapId` e `queueId`.

Ajustes cobertos: AJ-26 (aceite automatico do convite de amigo marcado; xfail). O basico confere
o formato e que, sem a funcao ligada, o daemon nao escreve nada em `received-invitations`.
