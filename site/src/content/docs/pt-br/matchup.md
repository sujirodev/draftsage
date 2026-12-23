---
title: Matchup
description: Como o card de matchup acha o seu oponente e de onde vêm os números.
---

O card de matchup aparece no painel durante a seleção de campeões.

## Sua rota

A rota vem do `assignedPosition` da LCU. O seletor do card troca a rota. Em sala custom, a LCU usa a preferência do lobby. Se nenhuma das duas existir, o DraftSage usa a rota principal do seu campeão.

## Oponentes

Cada inimigo pickado, ou em hover quando a LCU mostra, recebe a probabilidade de ir na sua rota. Ela vem da distribuição de rotas daquele campeão. Clique num oponente para fixá-lo. Clique de novo para soltar.

## Runas

As opções de runa vêm com taxa de vitória e partidas no confronto. No Lolalytics a taxa é a da keystone. No OP.GG é a da página. "Aplicar" grava a página `[draftsage]`. Sem espaço para página nova e sem página `[draftsage]`, ele recusa e não apaga nenhuma página sua.

## Arsenal

Itens iniciais, itens em ordem de compra com taxa de vitória por slot, alternativas e situacionais. "Aplicar como item set" cria o set `[draftsage] <Campeão> vs <Oponente>` sem mexer nos seus.

## Fontes

Nesta ordem: Lolalytics, OP.GG MCP, Mobalytics. Se nenhuma tiver o confronto, o card mostra a build geral. A distribuição de rotas vem do OP.GG, depois do Lolalytics, depois do Meraki Analytics.

Cada fonte tem breaker próprio, no máximo 1 requisição por segundo por domínio e cache de 12 horas no `state.db`. Você pode desligar cada fonte. Veja [Privacidade](../privacy/).

Aplicar é sempre um clique seu. Nada é aplicado sozinho.
