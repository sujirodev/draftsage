---
title: Como funciona
description: As partes do DraftSage e como elas conversam, em alto nível.
---

O DraftSage tem quatro partes. A primeira roda sozinha. As outras são formas opcionais de mostrar o painel dentro do client.

| Parte | O que é |
|---|---|
| Daemon | Um processo Python. Fala com o client do League, lê builds e estatísticas, aplica runas e item sets e serve uma API local. |
| Painel | Um plugin JavaScript que desenha o card de matchup e as configurações dentro do client. |
| Injetor | Duas DLLs, um boot e um core. Carregam o painel na interface do client sem o Pengu Loader. |
| Instalador | Um instalador Inno Setup, mais a bandeja, a inicialização com o Windows e a linha de comando dentro do executável do daemon. |

## O daemon

O daemon acha o client lendo o lockfile e a lista de processos. Depois fala com o client pela LCU: REST para requisições e um WebSocket WAMP para eventos. Ele acompanha a seleção de campeões e a fase do jogo.

Ele serve uma API local em `http://127.0.0.1:48410/v1`. Se a porta estiver ocupada, tenta as seguintes até 48419. Escuta só em `127.0.0.1`. Toda rota, exceto `GET /v1/health`, exige um token Bearer. Os eventos chegam ao painel por um WebSocket em `/v1/events`.

Para builds, consulta as fontes descritas em [Matchup](../matchup/), guarda cache em SQLite e espaça as requisições por domínio. O advisor Claude é opcional e usa a sua própria chave da Anthropic.

Antes de qualquer escrita no client, um guarda de política confere a escrita numa allowlist. Ele recusa escritas durante a partida e quando a chave de somente leitura está ligada.

## Onde o painel roda

A configuração `system.mode` escolhe como o painel chega à interface do client.

- `none`: roda só o daemon. É o padrão.
- `pengu`: o painel é um plugin do Pengu Loader 1.1.6. O daemon copia o `bridge.json` para a pasta do plugin.
- `injector`: o boot e o core do próprio DraftSage carregam o painel.

`pengu` e `injector` se excluem, porque o Windows aceita um só valor `Debugger` para o `LeagueClientUx.exe`.

## O injetor

O injetor usa a chave Image File Execution Options. Quando o client abre o `LeagueClientUx.exe`, o Windows executa antes o `rundll32` com o `draftsage-boot.dll`. O boot lê um pequeno arquivo de estado e confere o core. Em seguida abre a interface do client e injeta o `draftsage-core.dll` no processo da interface e nos renderers.

O core confere a versão do CEF. Só o CEF 108 é suportado. Em qualquer outra versão ele recusa os hooks e o client abre normal.

Dentro do renderer, o core serve o painel em `https://draftsage/panel/`. O painel é importado como módulo ES e recebe o endereço da API e o token por uma requisição que leva um nonce de sessão.

Medidas de segurança:

- Um arquivo de kill switch desliga a injeção.
- Um circuit breaker desliga a injeção depois de 3 inícios seguidos sem relatório de saúde do core.
- O script de ativação faz rollback sozinho se o painel não conectar em 90 s.

O injetor nunca toca no `League of Legends.exe`, no Vanguard nem no Riot Client.

## Arquivos na sua máquina

Cada usuário tem `%LOCALAPPDATA%\draftsage\`. A lista está em [Privacidade](../privacy/). O programa fica em `C:\Program Files\draftsage\` e a DLL de boot em `C:\ProgramData\draftsage\`, onde só administradores gravam.

## Plugins da comunidade

Com o injetor, plugins escritos para o Pengu Loader 1.1.6 podem carregar depois do painel, a partir de `https://plugins/`. Cada um começa desligado e só liga por escolha sua. Veja [Funções](../features/) e os limites do token em [Riscos](../risks/).
