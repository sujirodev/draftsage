# Politica de privacidade

Versao de 2026-12-22, valida para o draftsage 0.1.0.

## Resumo

- O draftsage nao tem telemetria, analytics, relatorio de erro automatico nem servidor
  proprio. Nada e enviado para o autor do projeto.
- O daemon roda na sua maquina e so escuta em `127.0.0.1`. O painel conversa apenas com
  esse daemon local.
- Ele faz requisicoes para servicos de terceiros para buscar dados publicos de builds e
  estatisticas. Essas requisicoes levam so dados do jogo (campeao, rota, patch, faixa de
  elo), nunca seu nome de invocador, Riot ID, PUUID, regiao da conta, historico ou o token
  da LCU. Nem todas podem ser desligadas: o Data Dragon e o CommunityDragon (nomes de
  campeoes, runas e itens, e a versao do patch) sao sempre consultados, sem opcao de
  desligar, e em toda requisicao o servico ve o seu endereco IP e o User-Agent.
- O envio para a Anthropic (Claude) so acontece se voce ligar o "Advisor Claude". Vem
  desligado. Ele usa a sua propria chave de API ou, sem chave, o Claude Code instalado na
  sua maquina e logado na sua conta (ver a tabela abaixo).

## O que fica na sua maquina

Em `%LOCALAPPDATA%\draftsage\`: `config.toml` (suas preferencias), `token` (token da API
local), `bridge.json` (porta e token para o painel), `state.db` (cache de builds, gasto
diario do advisor e estado das funcoes), `static\` (dados estaticos do jogo), `logs\`
(logs locais, com o token e a chave mascarados) e `runtime\` (estado do injetor). A chave
da Anthropic, se voce cadastrar uma, fica no Gerenciador de Credenciais do Windows, nunca
em arquivo. Nada disso e enviado para fora.

O daemon le dados do client do League (LCU) pela interface local do proprio client: conta
logada, champ select, maestrias, paginas de runas e item sets. Esses dados sao usados so
localmente e nao saem da maquina.

## O que sai da maquina

Todas as requisicoes HTTP de builds usam o User-Agent `draftsage/<versao> (+uso pessoal)`
(configuravel em `builds.user_agent`). Como em qualquer requisicao pela internet, cada
servico ve o seu endereco IP. Os servicos tem as proprias politicas de privacidade.

| Servico | Quando | O que a requisicao contem |
|---|---|---|
| Data Dragon (`ddragon.leagueoflegends.com`, Riot Games) | Ao iniciar e quando muda o patch | `GET /api/versions.json`, sem parametros. |
| CommunityDragon (`raw.communitydragon.org`) | Quando muda o patch | `GET` dos arquivos estaticos do patch (`champion-summary`, `perkstyles`, `summoner-spells`, `items`), sem parametros. |
| Lolalytics (`a1.lolalytics.com`, `a3.lolalytics.com`) | Build de um campeao, confronto de rota e distribuicao de rotas | Query string com `ep=build-full`, `v=1`, `patch`, `c` (campeao), `lane`, `tier` (faixa de elo configurada, padrao `emerald_plus`), `queue=ranked` e, conforme o caso, `region=all` ou `vs` e `vslane` (campeao e rota do oponente). |
| OP.GG MCP (`mcp-api.op.gg/mcp`) | Build de um campeao, confronto de rota e meta de rotas | Chamada MCP com nome do cliente `draftsage` e versao, e argumentos da ferramenta: `game_mode=ranked`, `champion`, `position`, `tier`, `lang=en_US`, `desired_output_fields`, `client_app=draftsage/<versao>`; no confronto, `my_champion` e `opponent_champion`; na meta de rotas, `position=all`. |
| Mobalytics (`mobalytics.gg/api/lol/graphql/v1/query`) | Build de um campeao e confronto | `POST` GraphQL com as variaveis `slug` (campeao), `role`, `patch`, `rank` e, no confronto, o campeao oponente. |
| Meraki Analytics (`cdn.merakianalytics.com`) | Distribuicao de rotas, se as outras fontes falharem (so com pelo menos uma de `matchup.sources` ligada) | `GET /riot/lol/resources/latest/en-US/championrates.json`, sem parametros. |
| Anthropic (`api.anthropic.com`) | So com "Advisor Claude" ligado e chave cadastrada (`advisor.backend` `api` ou `auto`), a cada sugestao de pick/ban ou pergunta livre | Sua chave de API e uma mensagem com: acao (pick ou ban), sua posicao, ids dos campeoes aliados, inimigos e banidos, e ate 10 candidatos ja filtrados localmente com numeros (score, taxa de vitoria, partidas, taxa de pick, taxa de vitoria no confronto, conforto pela maestria). Se voce fizer uma pergunta livre no painel, o texto dela vai junto. O uso fica sujeito aos termos da Anthropic e ao teto diario `advisor.daily_cap_usd`. Sem chave, com `advisor.backend` `auto` ou `claude_cli`, o daemon chama o programa `claude` (Claude Code) da sua maquina, que fala com a Anthropic pela sua conta; o conteudo e o mesmo e o draftsage nao le a sua credencial. |

Respostas de builds ficam em cache no `state.db` por 12 horas (`builds.cache_ttl_h`), o que
reduz as requisicoes. Cada dominio tem no maximo 1 requisicao por segundo.

## Como desligar

- Advisor Claude: desligado por padrao. Desligue no painel ou com
  `draftsage config set features.advisor false`; apague a chave com
  `DELETE /v1/secrets/anthropic`.
- Na instalacao: desmarque "Buscar builds e estatisticas em servicos de terceiros".
- Fontes de build: `builds.sources.lolalytics`, `builds.sources.opgg_mcp`,
  `builds.sources.mobalytics` e as equivalentes em `matchup.sources` no `config.toml`.
  Com todas desligadas, o daemon nao busca builds nem confrontos (o painel fica sem build,
  sem cair para uma build geral); a distribuicao de rotas tambem nao consulta o Meraki.
- Data Dragon e CommunityDragon nao tem opcao de desligar: continuam sendo consultados para
  a versao do patch e os nomes de campeoes, runas e itens. Para evitar essas requisicoes,
  feche o daemon.
- Para parar tudo: feche o daemon (`POST /v1/shutdown`) e desinstale.

## Onde isso aparece para o usuario

- Este arquivo, linkado no `README.md` e na pagina de releases.
- O `README.md` descreve cada funcao e as fontes externas (secoes "Funcoes" e "Matchup").
- O painel mostra a fonte de cada build ("Lolalytics", "OP.GG", "Mobalytics") e o estado
  do Advisor (por exemplo "chave da Anthropic ausente").
- O instalador mostra esta politica durante a instalacao, como exigem os termos da
  SignPath Foundation, e tem a tarefa "Buscar builds e estatisticas em servicos de
  terceiros": desmarcada, ela desliga todas as chaves `builds.sources.*` e
  `matchup.sources.*` (Lolalytics, OP.GG e Mobalytics; sem elas a distribuicao de rotas
  tambem nao consulta o Meraki). Uma copia fica em `C:\Program Files\draftsage\licenses\`.

## Contato

Abra uma issue no repositorio do projeto.
