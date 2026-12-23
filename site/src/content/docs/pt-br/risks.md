---
title: Riscos
description: O que pode dar errado com o injetor e com as automações, sem rodeio.
---

## Política da Riot e o injetor

> A política da Riot em vigor desde 06/10/2026 bloqueia, por padrão, o acesso à memória do jogo por apps de terceiros desconhecidos. O draftsage não lê nem escreve na memória do processo da partida (League of Legends.exe), do Vanguard nem do Riot Client. O injetor opcional carrega uma DLL nos processos da interface do client (LeagueClientUx.exe e seus renderers). O anúncio da Riot não diz se isso é coberto, e os termos da Riot podem considerar a modificação do client não autorizada. Não prometemos que continuará funcionando nem que sua conta estará segura. Use o injetor por sua conta e risco; sem ele, o app usa apenas a API LCU.

## A LCU não é uma API oficial

Os endpoints podem mudar a cada patch. O daemon só escreve no que está na allowlist do `PolicyGuard`. Com a partida em andamento, toda escrita é recusada.

## Automações podem dar punição

Aceitar, banir e travar automaticamente vêm desligadas e pedem um aceite separado. A política do próprio Pengu Loader diz que automação de qualquer tipo leva a banimento, e a Riot tem posição sobre ações feitas em seu nome. Uma punição é possível. Elas ficam bloqueadas na região KR.

O DraftSage só sugere. O seu clique decide. Até o aplicar do matchup e o hover ao clicar esperam por você.

## O token fica legível

O token da API local fica no seu perfil do Windows, em `%LOCALAPPDATA%\draftsage\token`, em texto puro. Outros plugins do Pengu conseguem lê-lo.

Com o injetor, os plugins da comunidade não recebem o token pelo `window` nem pelo `_bridge/config`, que usa um nonce de sessão. Mas eles rodam no mesmo contexto do painel. Isso é defesa em profundidade, não isolamento.

## Mudanças no sistema

O injetor grava um valor no registro, em Image File Execution Options, para o `LeagueClientUx.exe`. É uma mudança na máquina inteira, feita com direitos de administrador. Veja em [Instalação](../installation/) como desfazer.

## As fontes podem falhar

As fontes de build são externas. O daemon cai para a próxima e guarda cache.

## Sem endosso da Riot

O DraftSage não é endossado pela Riot Games. Veja o aviso no rodapé de todas as páginas.
