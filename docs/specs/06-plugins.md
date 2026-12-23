# Spec 06: Plugins da comunidade do Pengu no injetor

Versao: 1.0 (2026-12-22). Dono: etapa 3 (injetor) para o host `https://plugins/`, o preload e a protecao do token; etapa 1 (daemon) para `plugins.json` e as rotas `/v1/plugins`; etapa 2 (painel) para a secao de plugins. Contratos que cruzam etapas estao no `00-visao-geral.md` (C-31 a C-34); quando houver divergencia, vale o 00.

Base: pesquisa `docs/pesquisa/plugins-pengu-compat.md` (Pengu 1.1.6, tag `v1.1.6`, commit 4d641f5, e amostra de 10 plugins). Esta spec muda o escopo da spec 03, que excluia plugins de terceiros (03 secao 1.3).

---

## 1. Objetivo e escopo

Permitir que quem usa o injetor do draftsage no lugar do Pengu Loader continue rodando plugins da comunidade feitos para o Pengu 1.1.6, sem abrir mao do que o draftsage protege: o token do daemon e a regra de nada automatizar por padrao.

Dentro:

- Servir a pasta de plugins em `https://plugins/` (host literal do Pengu), com as mesmas regras de resolucao e os mesmos modulos sinteticos.
- Camada JS de compatibilidade com a API do Pengu 1.1.6 no preload.
- Toggle por plugin no painel, todos desligados por padrao, aviso para os que automatizam acoes.
- Nonce de sessao e entrega do token por capacidade (painel antes dos plugins).

Fora (v1):

- Isolamento real entre plugins e painel (secao 5.3, fica para a v2).
- `Effect` (vibrancy/mica), `openDevTools`, `openPluginsFolder`, `PluginFS`/`context.fs`, imports `?dir` e JSON gravavel do Pengu 1.2, proxy `https://riotclient/`, super potato, hotkeys nativas (F12, Ctrl+Shift+R).
- Catalogo, download, atualizacao ou recomendacao de plugins. O draftsage nao distribui plugins.
- Bloqueio de endpoints por plugin (no mesmo realm nao e confiavel; secao 7).

---

## 2. Decisoes

| # | Decisao | Motivo |
|---|---|---|
| D-01 | Host literal `https://plugins/`, registrado como segunda fabrica de scheme no mesmo `register_scheme` | Elaina-V3 e Sona montam `//plugins/<pasta>/` sozinhos; `https://draftsage/plugins/` quebraria os dois (pesquisa 1.5) |
| D-02 | Pasta padrao `%LOCALAPPDATA%\draftsage\plugins\`; opcao de usar a pasta do Pengu (`[panel].pengu_plugins_dir` ou `%LOCALAPPDATA%\PenguLoader\plugins`) por `PATCH /v1/plugins {"source":"pengu"}` | Usuario que largou o Pengu reaproveita a pasta. A pasta `draftsage` (nosso painel publicado como plugin do Pengu, C-19) e sempre excluida, para o painel nao carregar duas vezes |
| D-03 | Todos os plugins desligados por padrao; plugin novo na pasta nao roda ate ser ligado; trocar de pasta desliga tudo | Opt-in por entrada: qualquer processo do usuario pode largar um `.js` na pasta |
| D-04 | O core so serve arquivos de plugins habilitados (allowlist por pasta da entrada) | Plugin desligado nao vira biblioteca para os ligados nem superficie de leitura |
| D-05 | Mesma guarda de traversal do scheme do painel (`is_inside`), aplicada depois do decode de URI e da resolucao | O `assets.cc` do Pengu 1.1.6 nao tem guarda |
| D-06 | ACAO restrito a origem da UX (`origin_allowed`), nao `*` como no Pengu | Mesmo criterio do `https://draftsage/` |
| D-07 | Shim JS copiado do Pengu 1.1.6 (MIT) e convertido para JS: `rcp`, `socket`, loader, load-hooks, `restartClient`, `getScriptPath`. `Toast`, `CommandBar` com UI propria leve (shadow DOM, sem SolidJS). `Effect`, `openDevTools`, `openPluginsFolder` no-op com `console.warn`; `reloadClient` = `location.reload()` | Pesquisa 2: nenhum plugin da amostra quebra com esses no-op |
| D-08 | A camada Pengu (`window.Pengu`, `rcp`, `socket`, `Toast`, `CommandBar`, load-hooks) so e instalada quando ha ao menos um plugin habilitado | Sem plugins o client fica como na spec 03 |
| D-09 | `DataStore` dos plugins em arquivo (`plugins-datastore.json`), lido pelo renderer e injetado no preload; gravacao por `POST https://draftsage/_plugins/datastore` com debounce de 250 ms | A origem da UX inclui a porta, que muda a cada sessao (V-02): `localStorage` nao persiste. Separado do storage do painel |
| D-10 | Nonce de sessao (128 bits, `BCryptGenRandom`) exigido por `/_bridge/config` no corpo de um `POST` `text/plain` | Pedido simples de CORS, sem preflight; o corpo nao aparece em `performance.getEntries` como apareceria uma query |
| D-11 | `getBridgeConfig` sai do `window.__draftsageHost` e vai no contexto do `init` do painel (`context.draftsageHost`) | Capacidade em vez de global |
| D-12 | Painel carrega e roda `init` antes de qualquer plugin; o painel guarda `fetch` e `WebSocket` nativos no topo do modulo; o preload guarda os seus | Plugin que troque `window.fetch`/`WebSocket` depois nao ve token nem nonce |
| D-13 | `meta.name` com a correcao do Pengu 1.2 (`@autor/x` em vez de `@autor`) | Bug conhecido do 1.1.6 (pesquisa 1.3) |
| D-14 | Gate `rcp.preInit('rcp-fe-common-libs')` espera os `init` dos plugins com teto de 15 s (como o 1.2) | Plugin travado nao segura o client |
| D-15 | `Pengu.version = "1.1.6"` | Plugins comparam versao; a API emulada e a 1.1.6 |

---

## 3. Core (C++)

### 3.1 `plugins.json` (C-31)

`%LOCALAPPDATA%\draftsage\plugins.json`, gravado so pelo daemon, lido pelo core no renderer e a cada pedido de `https://plugins/`:

```json
{"schema":1,"source":"draftsage","plugins_dir":"C:\\Users\\<u>\\AppData\\Local\\draftsage\\plugins","enabled":["ahri-theme/index.js"]}
```

- `plugins_dir` vazio, ausente ou relativo: o core usa `%LOCALAPPDATA%\draftsage\plugins`.
- `enabled` ausente ou arquivo ausente: nenhum plugin.
- Mudancas valem no proximo carregamento da UX (`kill-and-restart-ux` ou reload).

### 3.2 Varredura (renderer)

Igual ao `get_plugin_entries` do Pengu: `x.js` de topo, `x/index.js`, `@autor/x/index.js`; ignora nomes iniciados por `_` ou `.`, `@default` e a pasta `draftsage`. Ordem alfabetica sem caixa. A lista final e a intersecao com `enabled`.

### 3.3 Host `https://plugins/` (browser)

`common/plugins.cc` (logica pura, testada) + `core/scheme/scheme.cc`:

1. Tira a query (texto apos o primeiro `?`) e o fragmento; decodifica `%XX`; byte nulo e recusado.
2. Barra final -> `index.js`; ultimo segmento sem `.` -> tenta `<x>.js`, depois `<x>/index.js` (ambos viram modulo JS).
3. `is_inside(pasta, caminho)` depois da normalizacao; fora da pasta -> 404.
4. Caminho relativo precisa estar na pasta de uma entrada habilitada (`x/`, `@a/x/`) ou ser um `.js` de topo habilitado; senao 404.
5. Pedido de script (`RT_SCRIPT`, ou seja `import`): `?url` e imagem/midia/fonte -> modulo com a URL; `?raw` -> texto; `.css` -> modulo que injeta `<link rel=stylesheet>`; `.json` -> `JSON.parse`. Textos copiados do `assets.cc` (MIT).
6. MIME por extensao (`mime.cc`, agora com mp4, webm, mp3, ogg, wav, flac, aac, otf, eot, avif, bmp); JS e JSON `no-store`, o resto `max-age=31536000, immutable`.
7. `Range: bytes=a-b | a- | -n`: 206 com `Content-Range`; invalido ou fora do arquivo: 416. So o primeiro intervalo.

### 3.4 Rotas novas em `https://draftsage/`

| Rota | Metodo | Comportamento |
|---|---|---|
| `/_bridge/config` | POST, corpo = nonce | Origem da UX obrigatoria (403 `forbidden_origin`); nonce diferente ou ausente: 403 `nonce_required`; resto igual a C-09 |
| `/_plugins/datastore` | POST, corpo JSON (objeto) | Grava `plugins-datastore.json` (atomico, teto 8 MB, 413 acima) |
| `/_plugins/status` | POST, corpo JSON | Grava `runtime\plugins-status.json` (teto 64 KB): `{schema, ts, plugins, loaded, failed:[{entry, stage, error}]}`. Sem plugins, grava listas vazias |

### 3.5 Nonce

Gerado no `hook_browser_process`, guardado em `ctx().nonce`, posto no `extra_info` do browser principal (`draftsage_nonce`, ao lado de `draftsage_main`). O renderer le em `on_browser_created` e troca o marcador no texto do preload antes do eval. Falha do gerador deixa o nonce vazio e vazio nunca casa (painel fica "nao pareado", client abre normal).

---

## 4. Preload (JS)

Ordem no `preload.js`:

1. Captura `fetch` e `WebSocket` nativos.
2. Storage do painel (`localStorage`, prefixo `draftsage:`), `getBridgeConfig` privado (async, usa o `fetch` capturado e o nonce).
3. `window.__draftsageHost` congelado e nao gravavel: `{kind, version, hostApi, storage}`, sem `getBridgeConfig`.
4. `window.DataStore` sobre o arquivo (D-09), com `flush()` da API 1.2.
5. Com plugins habilitados: load-hooks, `rcp`, `socket` (WAMP da UX com o `WebSocket` capturado), `window.Pengu`, `window.os`, funcoes globais, `Effect` no-op, `Toast`, `CommandBar` (Ctrl+K).
6. `import('https://draftsage/panel/index.js')`, `init(context)` com `context = {rcp, socket, meta, draftsageHost: {getBridgeConfig}}`, `load` no evento `load`.
7. Depois do painel: `import('https://plugins/<entrada>')` em paralelo, `init({rcp, socket, meta?})`, `load`/`default` no `load`. Log `Loaded plugin "<entrada>".` / `Failed to <stage> plugin` no console (aparece no `LeagueClientUx.log`). Status gravado por `/_plugins/status`.

O painel recebe `rcp` e `socket` quando a camada esta instalada, entao `observeLcu` passa a funcionar no injetor nesse caso.

---

## 5. Protecao do token do daemon

### 5.1 O que a v1 garante

- Um plugin nao obtem o token por `window.__draftsageHost` (nao tem `getBridgeConfig`; o objeto e congelado e a propriedade do `window` nao e gravavel).
- Um plugin nao obtem o token por `fetch('https://draftsage/_bridge/config')` (GET ou POST sem o nonce: 403). O nonce nunca vai para o `window`, para o DOM, para URL nem para storage.
- Um plugin que troque `window.fetch` ou `window.WebSocket` depois da carga nao ve as chamadas do painel ao daemon (Bearer e `hello`), porque painel e preload usam as referencias nativas capturadas antes.
- `getBridgeConfig` e assincrona com `await` (nao passa por `Promise.prototype.then` trocavel).

### 5.2 O que a v1 nao garante (limite honesto)

Plugins rodam no mesmo realm JS e na mesma origem do painel. As camadas acima sao defesa em profundidade, nao isolamento: um plugin malicioso pode ler o DOM do painel (shadow root aberto), envenenar prototipos usados pelo painel antes de chamadas futuras (`Response.prototype.json`, `JSON.parse`, `Headers`) ou importar o modulo do painel. Exemplos achados na revisao, por leitura do codigo (nao testados ao vivo): trocar `WebSocket.prototype.send` ve o `hello` com o token a cada reconexao; um getter em `Object.prototype` para um membro ausente do `RequestInit` (ex.: `integrity`) ou para `then` recebe como `this` o objeto com o nonce ou com o token quando o painel chama `getBridgeConfig` de novo (reconexao depois de o daemon reiniciar). O item de `getBridgeConfig` em 5.1 so cobre a troca de `Promise.prototype.then`; a protecao real e a da 5.3. Um plugin ja tem, por construcao, acesso total a LCU do usuario. O que se protege e o que o daemon acrescenta (IA, dados locais, acoes com efeito).

### 5.3 v2: isolamento real

Mover a parte do painel que fala com o daemon para um iframe de origem `https://draftsage` (origem diferente da pagina do client), com `/_bridge/config` aceitando so essa origem e o resto do painel falando com o iframe por `postMessage` validado. Plugins nao leem o DOM nem o realm de um iframe de outra origem.

### 5.4 Lado do daemon (vale mesmo se 5.1 falhar)

Sem mudanca nesta fase: o token nunca devolve a chave da Anthropic (C-21); automacoes exigem aceite (C-26); teto diario do advisor.

---

## 6. Daemon e painel

### 6.1 Rotas (C-32)

| Rota | Corpo | Resposta |
|---|---|---|
| `GET /v1/plugins` | - | `{source, plugins_dir, dir_exists, restart_required, plugins:[{id, name, author, description, version, link, automation:[...], remote_code, enabled, loaded, error}]}` |
| `PUT /v1/plugins/{id}` (`id` = entrada, ex. `ahri-theme/index.js`, pode vir com `%2F`) | `{enabled, ack_risk?}` | o plugin; 404 `not_found` (fora da pasta, `draftsage`, `@default`, oculto); 409 `risk_ack_required` ao ligar plugin com `automation` sem `ack_risk` |
| `PATCH /v1/plugins` | `{source: "draftsage"\|"pengu"}` | a lista; trocar de fonte zera `enabled` |

- Metadados do cabecalho JSDoc (`@name`, `@author`, `@description`, `@version`, `@link`) nos primeiros 4 KB da entrada.
- `automation`: lista de acoes detectadas por texto nos `.js/.mjs/.cjs/.ts` da pasta do plugin (ate 400 arquivos de ate 2 MB, sem `node_modules`): aceitar partida, entrar na fila, pick/ban/lock, convites, honra, fechar o client. E aviso, nao garantia: codigo ofuscado ou baixado em tempo de execucao escapa.
- `remote_code`: import de CDN (`cdn.jsdelivr.net`, `unpkg.com`, `esm.sh`, `raw.githubusercontent.com`) ou `new Function(`.
- `loaded`/`error` e `restart_required` vem de `runtime\plugins-status.json` (ultima sessao da UX).

### 6.2 Painel

Secao "Plugins da comunidade" abaixo das funcoes, so no host `draftsage`: aviso fixo, pasta, um toggle por plugin, marcas "automatiza" e "baixa codigo da internet", "carregado"/"falhou" da ultima sessao, e botao "Reiniciar interface" (`POST /riotclient/kill-and-restart-ux`) quando `restart_required`. Ligar plugin com `automation` abre o mesmo dialogo de risco das automacoes, com o texto do plugin.

---

## 7. Riscos

- ToS e politica do Pengu: metade da amostra automatiza aceite, pick/ban/lock, honra ou convites. O draftsage nao bloqueia (mesmo realm), so avisa e exige aceite; nao distribui nem recomenda plugins.
- Codigo remoto: plugins que importam de CDN rodam codigo que nao esta na pasta; marcado como `remote_code`.
- Pasta gravavel pelo usuario: mitigado pelo opt-in por entrada (D-03). Um processo do usuario que edite `plugins.json` ja tem o mesmo poder que o usuario.
- `DataStore` compartilhado entre plugins (como no Pengu): um plugin le e grava as chaves dos outros.
- Contrato interno da Riot (`riotPlugin.announce:*`, `registrationHandler`, `_endpoint` do socket): muda e quebra Pengu e nos ao mesmo tempo.
- Licencas: so copiamos o JS e os shims MIT do Pengu (com aviso em `THIRD_PARTY_NOTICES.md`). Plugins AGPL/GPL da amostra so sao executados a partir da pasta do usuario, nunca copiados.

---

## 8. Testes e verificacao

- ctest (`injector_tests`): `parse_plugins_config`, `get_string_array`, varredura com pasta temporaria, resolucao (barra final, sem extensao, query, decode, traversal cru/codificado/`%5c`/`%00`), allowlist, shims, `parse_range`, `nonce_equals`, MIME novos.
- pytest: `tests/unit/test_plugins.py` (varredura, metadados, automacao, padrao desligado, aceite, 404, troca de fonte, status) e `tests/integration/test_plugins_api.py` (rotas com o daemon em processo).
- vitest: `tests/components/plugins.test.tsx` (lista, aviso, PUT, dialogo de risco, falha reverte) e `tests/unit/draftsage-host.test.ts` (token so do contexto; `fetch` trocado depois nao ve a ponte).

### 8.1 Verificacao ao vivo (2026-12-22, client 16.24, CEF 108)

- Plugins da amostra em `%LOCALAPPDATA%\draftsage\plugins`: `ahri-theme` (CSS + asset), `FriendsNotifier` (`init` + `socket.observe` + `DataStore`), `acrylic-league-theme` (`Effect.apply` + CSS). Ligados por `PUT /v1/plugins/...`, UX reiniciada pelo `injector-activate.ps1`.
- `LeagueClientUx.log`: `Compatibilidade Pengu 1.1.6 ativa, 4 plugin(s)`, `Loaded plugin` para os 4, aviso de `Effect.apply("mica")` ignorado; `plugins-status.json` com 4 carregados e 0 falhas; painel com `ws.welcome` no `daemon.log`.
- Plugin espiao temporario (`zz-spy`): `__draftsageHost` sem `getBridgeConfig` e congelado (troca ignorada); `GET` e `POST` com nonce errado ou vazio em `/_bridge/config`: 403 `nonce_required`; traversal por `https://plugins/` e por `/panel/..`: 404; plugin desligado: 404; asset CSS de plugin ligado: 200. Com `window.fetch` e `window.WebSocket` trocados pelo espiao, o daemon foi reiniciado e o painel reconectou (`ws.welcome`) sem nenhuma chamada ao daemon passar pelo espiao; o token nao apareceu em nada que o espiao gravou. Espiao removido e plugins desligados no fim.

---

## 9. Pendencias

- P-01. `RT_SCRIPT` para `import()` dinamico no CEF 108: confirmado indiretamente (o `import './theme.css'` dos temas carregou sem erro de MIME). Falta teste dedicado de `?raw`, `?url` e `.json`.
- P-02. CSP do `index.html` do LCUX com imports de `https://cdn.jsdelivr.net` (plugins com codigo remoto): nao testado.
- P-03. `Range` em midia real (tema com video): coberto so por teste de unidade.
- P-04. Conversao do `datastore` do Pengu (XOR com chave publica) para `plugins-datastore.json`: nao implementada.
- P-05. Plugins do Pengu 1.2 (`context.fs`, `Settings.register`): ausentes; os da amostra degradam.
- P-06. Isolamento por iframe (5.3).
