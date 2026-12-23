# draftsage

Nota historica: o projeto se chamava lol-agent. Paginas de runas e item sets `[lol-agent]` criados por versoes antigas continuam reconhecidos como do draftsage e sao renomeados para `[draftsage]` quando reutilizados.

Assistente local para o champ select do League of Legends. Tem quatro partes:

- `daemon/`: processo Python que fala com o client pela LCU (lockfile + REST + WebSocket WAMP), importa runas, feiticos e item sets, sugere picks e bans e expoe uma API local em `http://127.0.0.1:48410/v1`.
- `painel/`: painel que roda dentro do client (como plugin do Pengu Loader ou pelo nosso injetor) e conversa com o daemon.
- `injector/`: injetor opcional (`draftsage-boot.dll` e `draftsage-core.dll`, C++) que carrega o painel na interface do client sem o Pengu Loader. Altera o registro do Windows (IFEO); ver "Riscos".
- `installer/`: setup do Windows (Inno Setup) que instala o daemon, a bandeja e, se voce escolher, o injetor.

Specs em `docs/specs/` (o `00-visao-geral.md` vale sobre as outras).

Licenca GPL-3.0-only (`LICENSE`). Codigo de conduta em [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Componentes de terceiros em `THIRD_PARTY_NOTICES.md`. Privacidade (o que sai da maquina) em [PRIVACY.md](PRIVACY.md). Code signing policy em [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md). Checklist de publicacao em `docs/publicacao.md`.

## Instalacao

Para usar, sem compilar nada: baixe `draftsage-<versao>-setup.exe` na pagina de releases e execute (pede administrador uma vez; instala para todos os usuarios). O setup:

1. Mostra o aviso de riscos e mudancas no sistema (`installer/policy-pt-BR.txt`, aceite obrigatorio) e a politica de privacidade ([PRIVACY.md](PRIVACY.md)).
2. Pergunta como mostrar o painel no client:
   - **Ativar o injetor** (padrao): grava o valor `Debugger` do `LeagueClientUx.exe` em `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options` apontando para `C:\ProgramData\draftsage\draftsage-boot.dll`. Se ja houver um valor de outro programa (Pengu Loader), ele e guardado em `HKLM\SOFTWARE\draftsage\IfeoBackup` e volta na desinstalacao.
   - **Usar o Pengu Loader**: copia o painel para `<plugins do Pengu>\draftsage\` e devolve o registro ao Pengu (se havia backup).
   - **Nao mexer agora**: so o daemon; o injetor pode ser ligado depois pela bandeja.
3. Oferece desligar as consultas de builds a servicos de terceiros (Lolalytics, OP.GG, Mobalytics, Meraki; Data Dragon e CommunityDragon nao tem como desligar, ver [PRIVACY.md](PRIVACY.md)) e iniciar com o Windows (valor `draftsage` em `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, ligado por padrao).
4. Instala em `C:\Program Files\draftsage\` (`daemon\draftsage.exe`, `daemon\draftsage-cli.exe`, `versions\<versao>\` com core e painel, licencas) e o boot em `C:\ProgramData\draftsage\` (pasta so de administradores). DLL em uso pelo client aberto e movida para `C:\Windows\Temp` e apagada no proximo reinicio; o setup nunca fecha o client.
5. Inicia o `draftsage.exe` sem privilegios de administrador. Ele fica na bandeja com o estado do client e do injetor e as acoes "Abrir o League (painel)", "Injetor ligado" (liga e desliga para o seu usuario; UAC so se o registro ainda nao tiver o nosso valor), "Iniciar com o Windows", "Abrir pasta de logs" e "Sair".

Instalacao silenciosa (tarefas `injector`, `pengu` ou `nomode`, mais `sources` e `autostart`):

```powershell
draftsage-0.1.0-setup.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS="injector,sources,autostart"
```

Desinstalacao: Configuracoes > Aplicativos > draftsage, ou `"C:\Program Files\draftsage\unins000.exe"` (`/VERYSILENT /SUPPRESSMSGBOXES`, mais `/PURGEDATA` para apagar os dados). Ela para o daemon, devolve o IFEO ao Pengu (se havia backup e a DLL dele existe) ou apaga o nosso valor (nunca mexe em valor de outro programa), remove `C:\Program Files\draftsage`, `C:\ProgramData\draftsage`, a entrada de inicializacao e o painel da pasta do Pengu, e pergunta se apaga tambem `%LOCALAPPDATA%\draftsage` e a chave da Anthropic.

Linha de comando (`draftsage-cli.exe`, ao lado do `draftsage.exe`): `activate`, `deactivate`, `pengu-install`, `pengu-uninstall`, `autostart on|off`, `stop`, `self-test`, alem dos comandos do daemon abaixo.

Gerar o setup a partir do codigo (Inno Setup 7.1.1 instalado, builds do injetor e do painel feitos):

```powershell
pwsh scripts/build-installer.ps1    # PyInstaller (daemon/draftsage.spec) + payload + ISCC
# saida: build\installer\draftsage-<versao>-setup.exe
```

## Requisitos para desenvolver

- Windows 11 x64, League of Legends instalado. Testado so no Windows 11 x64 e no client 16.24.848.5056 (CEF 108) com Pengu Loader 1.1.6. O Windows 10 nao foi testado.
- `uv` (Python 3.13 e instalado pelo proprio uv) para o daemon.
- Node.js e npm para o painel.
- Pengu Loader 1.1.6 ativo, se quiser o painel dentro do client.

## Daemon

```powershell
cd daemon
uv sync
uv run draftsage run                 # sobe a API e espera o client
uv run draftsage print-token         # token da API (Bearer)
uv run draftsage config get features
uv run draftsage config set features.read_only true
```

Com o painel no Pengu, rode o daemon em modo `pengu` para ele copiar o `bridge.json` (porta e token) para a pasta do plugin:

```powershell
uv run draftsage config set system.mode pengu
# ou so nesta execucao:
$env:DRAFTSAGE_SYSTEM__MODE = "pengu"; uv run draftsage run
```

Dados ficam em `%LOCALAPPDATA%\draftsage\` (`config.toml`, `token`, `bridge.json`, `state.db`, `logs\`). Para parar: `POST /v1/shutdown` com o token, ou Ctrl+C no console.

Testes:

```powershell
uv run pytest -q          # sem os marcadores live e tls
uv run ruff check .
uv run mypy
uv run pytest -m live -s  # precisa do client aberto; ver tests/live
```

Progresso e previsao de fim (AJ-31): a suite grava `daemon/.test-progress.json` a cada teste e
o painel grava `painel/.test-progress.json`. Em segundo plano, rode com saida sem buffer e
acompanhe pelo script:

```powershell
$env:PYTHONUNBUFFERED = '1'; uv run pytest -q > pytest.log
pwsh scripts/test-progress.ps1 -Watch   # daemon 212/431 (49%), 0 falhas, faltam ~1min30s, ...
```

## Painel

```powershell
cd painel
npm ci
npm run build          # gera dist/index.js e dist/manifest.json
npm run install-dev    # copia para %LOCALAPPDATA%\PenguLoader\plugins\draftsage
npm test
```

Depois de instalar, reinicie a UI do client (ou feche e abra o client). O painel le o `bridge.json` da pasta do plugin; sem ele, procura o daemon nas portas 48410 a 48419 e mostra "Nao pareado". Para desenvolver sem o daemon real ha um mock: `npm run mock`.

## Injetor

Alternativa ao Pengu: o nosso `draftsage-boot.dll` + `draftsage-core.dll` (`injector/`, spec 03) carregam o painel em `https://draftsage/panel/`. Os dois modos sao exclusivos (o IFEO de `LeagueClientUx.exe` so tem um `Debugger`). Para usar, prefira o instalador (secao Instalacao). Para desenvolver sem gerar o setup, use os scripts de dev, sempre num PowerShell 7 **elevado** (com o draftsage instalado, pare antes o daemon instalado com `draftsage-cli.exe stop`):

```powershell
pwsh scripts/build-injector.ps1        # compila Release e roda os testes
cd painel; npm run build; cd ..        # gera painel\dist
pwsh scripts/injector-activate.ps1     # instala, ativa e reinicia a UI do client
pwsh scripts/injector-deactivate.ps1 -Restart   # volta exatamente para o Pengu
```

O que o `injector-activate.ps1` faz:

1. Salva o `Debugger` atual (ex.: o do Pengu) em `injector\backup-ifeo-pengu.txt` (fora do git).
2. Copia o boot para `C:\ProgramData\draftsage\draftsage-boot.dll`, o core para `C:\Program Files\draftsage\versions\<versao>\draftsage-core.dll` e o `painel\dist` para `...\versions\<versao>\panel\` (so o que mudou; DLL em uso e renomeada para `*.old-*` e trocada).
3. Grava `%LOCALAPPDATA%\draftsage\runtime\active`, apaga `runtime\disabled` e zera o circuit breaker (`boot-state.json`).
4. Troca o IFEO para `rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000` e reinicia a UI (`kill-and-restart-ux`, e `ux-show` se ficar em `Quit`).
5. Espera ate 90 s (`-TimeoutSec`) o `ws.welcome` do painel no `daemon.log`. Se nao vier, faz rollback sozinho: volta o IFEO do backup e reinicia a UI.

Opcoes: `-NoRestart` (so instala e ativa), `-Config Debug`. O `injector-deactivate.ps1` so mexe no IFEO se o valor atual for o nosso; nao apaga arquivos do Pengu nem os nossos.

Estado do injetor: `%LOCALAPPDATA%\draftsage\runtime\injector-status.json` (hooks, versao do CEF, `cef_supported`) e `logs\boot.log` (recusas do boot).

Se o client nao abrir ou abrir sem o painel:

- Kill switch: crie `%LOCALAPPDATA%\draftsage\runtime\disabled` (arquivo vazio) e reinicie a UI; o boot abre o client sem injecao. Apague o arquivo para voltar.
- Circuit breaker: 3 inicios seguidos sem o core reportar saude desligam a injecao sozinhos; `injector-activate.ps1` zera o contador.
- Voltar ao Pengu: `pwsh scripts/injector-deactivate.ps1 -Restart`. Sem o script, num prompt elevado: `reg add "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe" /v Debugger /t REG_SZ /d "<conteudo de backup-ifeo-pengu.txt>" /f /reg:64`. Para ficar sem nenhum dos dois, apague o valor `Debugger` dessa chave.
- Patch novo do client com CEF diferente de 108: o core recusa os hooks (`cef_supported: false`) e o client abre normal.

### Plugins da comunidade (Pengu 1.1.6)

Com o injetor, plugins feitos para o Pengu Loader 1.1.6 rodam sem o Pengu (spec `docs/specs/06-plugins.md`):

1. Coloque o plugin em `%LOCALAPPDATA%\draftsage\plugins\` (mesma estrutura do Pengu: `x.js`, `x\index.js` ou `@autor\x\index.js`). Para usar a pasta do Pengu: `PATCH /v1/plugins {"source": "pengu"}` (a pasta `draftsage` dela nunca e carregada).
2. Ligue no painel (aba Funcoes, secao "Plugins da comunidade") ou por `PUT /v1/plugins/<entrada> {"enabled": true}`. Todos comecam desligados; plugin que automatiza acoes pede aceite de risco.
3. Reinicie a interface do client (botao no painel). O resultado da carga fica em `%LOCALAPPDATA%\draftsage\runtime\plugins-status.json` e no `LeagueClientUx.log` (`Loaded plugin`).

`Effect` (mica/acrylic), `openDevTools`, `openPluginsFolder` e as APIs do Pengu 1.2 (`context.fs`, `Settings`) nao existem: viram no-op. O draftsage nao revisa nem distribui plugins.

## Funcoes (toggles)

| Funcao | Padrao | O que faz |
|---|---|---|
| Importar runas | ligado | grava a build numa pagina propria `[draftsage]`; nunca apaga pagina sua |
| Importar feiticos | ligado | define os feiticos (Flash em D por padrao) |
| Importar item sets | ligado | acrescenta um set `[draftsage]` sem apagar os seus |
| Importar build ao travar | ligado | aplica runas, feiticos e itens quando voce trava o campeao |
| Sugestoes de pick/ban | ligado | ate 3 campeoes com motivo (pool da sua maestria; Claude opcional) |
| Hover ao clicar | ligado | clicar numa sugestao so faz hover, nunca trava |
| Matchup | ligado | na champ select, estima o oponente da sua rota e mostra runas e arsenal com WR do confronto; aplicar so por clique |
| Advisor Claude | desligado | usa chave da Anthropic (`PUT /v1/secrets/anthropic`, guardada no Credential Manager) ou, sem chave, o Claude Code logado na sua maquina (`advisor.backend`); tem teto de gasto diario (`advisor.daily_cap_usd`) |
| Aceitar partida, banir e travar automaticamente | desligado | automacoes; so ligam com aceite explicito do aviso de risco e ficam bloqueadas na regiao KR |

Kill switch: `POST /v1/readonly {"enabled": true}` (ou `features.read_only = true`) bloqueia toda escrita na LCU.

## Matchup na champ select

O card de matchup (spec `docs/specs/05-matchup.md`) aparece no painel durante a champ select:

- **Sua rota:** vem do `assignedPosition` da LCU. O seletor do card troca a rota (em sala custom a LCU usa a preferencia do lobby); sem nenhuma das duas, usa a rota principal do seu campeao.
- **Oponentes:** cada inimigo pickado (ou em hover, quando a LCU mostrar) recebe a probabilidade de ir na sua rota, a partir da distribuicao de rotas do campeao (OP.GG lane meta, depois Lolalytics e Meraki). Clicar num oponente fixa ele; clicar de novo solta.
- **Runas:** opcoes com WR e partidas no confronto (Lolalytics: WR da keystone; OP.GG: WR da pagina). "Aplicar" grava na pagina `[draftsage]`; sem espaco para pagina nova e sem pagina `[draftsage]`, recusa e nao apaga nenhuma pagina sua.
- **Arsenal:** inicio, itens em ordem de compra com WR por slot (bota na posicao indicada pela fonte), alternativas e situacionais. "Aplicar como item set" cria o set `[draftsage] <Campeao> vs <Oponente>` sem mexer nos seus.

Fontes, nesta ordem: Lolalytics (`ep=build-full` com `vs`/`vslane`), OP.GG MCP (`lol_get_lane_matchup_guide`), Mobalytics e, se nenhuma tiver o confronto, a build geral. Cada fonte tem breaker proprio, no maximo 1 requisicao por segundo por dominio e cache em `state.db` (12 h). Ajustes na secao `[matchup]` do `config.toml`.

API: `GET /v1/matchup?champion_id&vs&position`, `POST /v1/matchup/pin {"champion_id", "position"?}` e `POST /v1/matchup/apply {"champion_id", "vs", "position", "parts": ["runes", "items"], "rune_option_id"}`.

## Riscos

- A LCU nao e uma API oficial da Riot. Endpoints podem mudar a cada patch; o daemon so escreve no que esta na allowlist do `PolicyGuard` (`daemon/src/draftsage/lcu/policy.py`).
- Automacao de acoes (aceitar, banir, travar) vai contra a politica do Pengu ("Automation of any kind ... leads to ban") e contra a posicao da Riot sobre "taking actions on your behalf". Por isso ficam desligadas e pedem aceite. Use por sua conta.
- Nada roda dentro da partida: com o jogo em andamento toda escrita e recusada. O daemon nao toca no processo do jogo, no Vanguard nem no Riot Client.
- Sem dodge, sem quit de champ select e sem lobby reveal.
- O token da API fica legivel no seu perfil do Windows, e outros plugins do Pengu conseguem le-lo. No injetor, plugins da comunidade nao recebem o token pelo `window` nem pelo `_bridge/config` (nonce de sessao), mas rodam no mesmo contexto do painel: isso e defesa em profundidade, nao isolamento (spec 06 secao 5).
- Fontes de build (OP.GG MCP, Lolalytics, Mobalytics) sao externas e podem falhar; o daemon cai para a proxima e guarda cache.

A politica da Riot em vigor desde 06/10/2026 bloqueia, por padrao, o acesso a memoria do jogo por apps de terceiros desconhecidos. O draftsage nao le nem escreve na memoria do processo da partida (League of Legends.exe), do Vanguard nem do Riot Client. O injetor opcional carrega uma DLL nos processos da interface do client (LeagueClientUx.exe e seus renderers). O anuncio da Riot nao diz se isso e coberto, e os termos da Riot podem considerar a modificacao do client nao autorizada. Nao prometemos que continuara funcionando nem que sua conta estara segura. Use o injetor por sua conta e risco; sem ele, o app usa apenas a API LCU.

## Licenca e avisos legais

Copyright (C) 2026 Matheus Alves. Distribuido sob a GNU General Public License v3.0 (somente a versao 3, `GPL-3.0-only`); veja `LICENSE`. Partes derivadas do PenguLoader (MIT), MinHook (BSD-2-Clause) e headers do CEF (BSD-3-Clause) mantem seus avisos; lista completa em `THIRD_PARTY_NOTICES.md`.

Code signing policy: [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md). Free code signing provided by SignPath.io, certificate by SignPath Foundation (quando a inscricao for aprovada; ate la os releases nao sao assinados).

draftsage isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.

draftsage nao e endossado pela Riot Games e nao reflete as opinioes de ninguem oficialmente envolvido na producao ou na gestao das propriedades da Riot Games. Riot Games e todas as propriedades associadas sao marcas comerciais ou marcas registradas da Riot Games, Inc.
