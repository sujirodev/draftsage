---
title: Privacidade
description: O que sai da sua máquina, para quem, e o que fica local. Não há telemetria.
---

- Não há telemetria, analytics, relatório de erro automático nem servidor do projeto. Nada é enviado ao autor.
- O daemon escuta só em `127.0.0.1`. O painel conversa apenas com ele.
- Nenhuma fonte recebe o seu nome de invocador, Riot ID, PUUID nem token.
- Toda requisição mostra ao serviço o seu endereço IP e o User-Agent `draftsage/<versão> (+uso pessoal)`. Cada serviço tem a própria política de privacidade.

## O que sai da máquina

| Destino | Quando | O que recebe |
|---|---|---|
| `ddragon.leagueoflegends.com` | Ao iniciar e quando muda o patch | `GET /api/versions.json`, sem parâmetros. Não tem como desligar. |
| `raw.communitydragon.org` | Quando muda o patch | `GET` dos arquivos estáticos do patch (campeões, perk styles, feitiços, itens), sem parâmetros. Não tem como desligar. |
| `lolalytics.com` (`a1`, `a3`) | Build de um campeão, confronto de rota, distribuição de rotas | Patch, campeão, rota, faixa de elo (padrão `emerald_plus`), fila e, no confronto, o campeão e a rota do oponente. Desliga com `builds.sources.lolalytics`. |
| `mcp-api.op.gg` | Build, confronto, meta de rotas | Nome do cliente `draftsage` e versão, modo de jogo, campeão, posição, faixa e, no confronto, os dois campeões. Desliga com `builds.sources.opgg_mcp`. |
| `mobalytics.gg` | Build e confronto | Uma requisição GraphQL com campeão, função, patch, rank e, no confronto, o oponente. Desliga com `builds.sources.mobalytics`. |
| `cdn.merakianalytics.com` | Distribuição de rotas, só quando as outras fontes falham | `GET` de um arquivo estático, sem parâmetros. É o plano B. Com as outras fontes desligadas, não é consultado. |
| `api.anthropic.com` | Só com `features.advisor` ligado (padrão: desligado) e a sua própria chave | Sua chave de API e uma mensagem com a ação (pick ou ban), sua posição, ids dos campeões aliados, inimigos e banidos e até 10 candidatos com números. Texto livre só se você digitar uma pergunta. |
| `127.0.0.1` | Sempre | A LCU do client e a API local do daemon. Não sai da sua máquina. |

As respostas de builds ficam em cache por 12 horas (`builds.cache_ttl_h`). Cada domínio recebe no máximo 1 requisição por segundo. Se você desligar todas as fontes de build, o daemon não busca builds. O Data Dragon e o CommunityDragon continuam sendo usados para os nomes de campeões, runas e itens.

## O que fica na sua máquina

Em `%LOCALAPPDATA%\draftsage\`:

| Item | Conteúdo |
|---|---|
| `config.toml` | Suas preferências. |
| `token` | O token da API local, em texto puro. |
| `bridge.json` | Porta e token para o painel. |
| `state.db` | Caches, `audit_log`, `llm_usage` e `risk_acks`. |
| `static\` | Dados estáticos do jogo. |
| `logs\` | Logs locais. PUUID, token e nomes são ocultados. |
| `runtime\` | Estado do injetor. |

A chave da Anthropic, se você cadastrar uma, fica no Gerenciador de Credenciais do Windows, nunca em arquivo. A inicialização com o Windows usa `HKCU\...\Run`. O injetor usa uma chave IFEO no `HKLM`.

O daemon lê do client: a conta logada, a seleção de campeões, maestrias, páginas de runas e item sets. Esses dados são usados só localmente e não saem da máquina, salvo o que está na tabela acima.

## Como desligar

- Advisor Claude: vem desligado. Desligue no painel ou com `draftsage config set features.advisor false`. Apague a chave com `DELETE /v1/secrets/anthropic`.
- Fontes de build: `builds.sources.lolalytics`, `builds.sources.opgg_mcp`, `builds.sources.mobalytics` e as equivalentes em `matchup.sources` no `config.toml`.
- No setup, desmarque "Buscar builds e estatísticas em serviços de terceiros".
- Para parar tudo: feche o daemon (`POST /v1/shutdown`) e desinstale.

O texto completo está em `PRIVACY.md`, no repositório.
