---
title: Funções
description: O que o DraftSage faz hoje, com o padrão de cada função.
---

Esta lista cobre só o que existe hoje no código.

| Função | Padrão | O que faz |
|---|---|---|
| Importar runas | ligado | Grava a build numa página de runas própria, `[draftsage]`. Nunca apaga uma página sua. |
| Importar feitiços | ligado | Define os feitiços de invocador. O Flash vai em D por padrão. |
| Importar item sets | ligado | Acrescenta um item set `[draftsage]` sem apagar os seus. |
| Importar build ao travar | ligado | Aplica runas, feitiços e itens quando você trava o campeão. |
| Sugestões de pick e ban | ligado | Até 3 campeões com motivo, a partir do seu pool de maestria. |
| Hover ao clicar | ligado | Clicar numa sugestão só faz hover. Nunca trava. |
| Matchup | ligado | Estima o oponente da sua rota e mostra runas e itens com a taxa de vitória do confronto. Aplicar é um clique. Veja [Matchup](../matchup/). |
| Advisor Claude | desligado | Exige a sua própria chave da Anthropic. Tem teto de gasto diário. |
| Plugins da comunidade | desligado | Com o injetor, roda plugins feitos para o Pengu Loader 1.1.6. Cada plugin começa desligado. |

## Advisor Claude

O advisor envia o contexto do pick ou do ban para a API da Anthropic e mostra a resposta. A chave fica no Gerenciador de Credenciais do Windows. O teto diário é `advisor.daily_cap_usd`. O que é enviado está em [Privacidade](../privacy/).

## Plugins da comunidade

Com o injetor, plugins feitos para o Pengu Loader 1.1.6 rodam sem o Pengu. Coloque-os em `%LOCALAPPDATA%\draftsage\plugins\` e ligue cada um no painel. O DraftSage não revisa nem distribui plugins. A API `Effect`, `openDevTools`, `openPluginsFolder` e as APIs do Pengu 1.2 não fazem nada.

## Limites

- Com a partida em andamento, toda escrita no client é recusada.
- Sem dodge, sem sair da seleção de campeões e sem lobby reveal.
- Chave de somente leitura: `POST /v1/readonly {"enabled": true}` ou `features.read_only = true` bloqueia toda escrita no client.

## Automações

Aceitar a partida, banir e travar automaticamente existem. Vêm desligadas. Só ligam depois de você aceitar um aviso de risco separado e ficam bloqueadas na região KR. Leia [Riscos](../risks/) antes.
