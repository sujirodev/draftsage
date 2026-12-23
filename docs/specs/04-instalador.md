# Spec 04: Instalador e launcher

Data: 2026-12-21. Base: `docs/decisao-de-stack.md`, `docs/pesquisa/*.md` (em especial `injetor.md` e `riscos-e-politicas.md`), codigo do Pengu Loader no clone somente leitura (`pengu-src/pl`, branches `feat/app-hub` e `rel116`) e documentacao oficial do Inno Setup lida nesta data.

Contratos entre etapas: `docs/specs/00-visao-geral.md` e a fonte unica da verdade. Os nomes dos binarios do injetor seguem a spec 03 (`draftsage-boot.dll`, `draftsage-core.dll`); os arquivos por usuario do injetor ficam em `%LOCALAPPDATA%\draftsage\runtime\` e o log do boot em `logs\boot.log`. Onde esta spec divergir do 00, vale o 00.

Convencoes: "a verificar" marca o que nao foi confirmado em fonte primaria. `{app}` e `{commonappdata}` sao constantes do Inno Setup (`C:\Program Files\draftsage` e `C:\ProgramData`). `%LOCALAPPDATA%` e sempre o do usuario que roda o processo.

---

## 1. Objetivo e escopo

### Objetivo

Entregar o draftsage como um programa unico para Windows 11 x64: um setup assinado que instala daemon, painel, injetor e config padrao; um launcher residente (tray) que sobe com o logon, detecta o client e controla a ativacao do injetor; um atualizador seguro; e uma desinstalacao que nunca deixa o client do LoL sem abrir.

### Escopo

- Setup Inno Setup 7.1.1 por maquina (admin uma vez), x64.
- Payload: daemon PyInstaller onedir, `draftsage-core.dll` e `draftsage-boot.dll` (etapa 3), bundle do painel (etapa 2), `config.default.toml`, licencas e atribuicoes.
- Boot em `%ProgramData%\draftsage\draftsage-boot.dll` com ACL herdada (Users leitura e execucao).
- Launcher dentro do proprio executavel do daemon: subcomandos `run`, `activate`, `deactivate`, `remove-boot`, `repair`, `pengu-install`, `uninstall-cleanup`, `diag`, `update`.
- Tray com estado e acoes rapidas.
- Ativacao explicita do IFEO (`reg.exe` elevado), ponteiro por usuario, coexistencia com o Pengu.
- Modo Pengu (fase 1): copia do painel para a pasta de plugins do Pengu Loader instalado, sem IFEO.
- Auto-start por usuario (HKCU Run) com toggle.
- Deteccao do client por polling barato (lockfile + psutil).
- Atualizacao por GitHub Releases com manifesto assinado (Ed25519) e Authenticode, aplicada so com o client fechado.
- Kill switch remoto do injetor e checagem de versao de CEF antes de cada sessao.
- Exportar diagnostico local (zip sanitizado).
- Pipeline de release no GitHub Actions (build, assinatura, ISCC, manifesto).

### Fora de escopo

- Qualquer coisa no processo do jogo (`League of Legends.exe`), leitura de memoria ou automacao dentro da partida.
- Lobby reveal, dodge, desanonimizacao.
- Logica de LCU, builds, Claude e bridge (etapa 1); UI do painel (etapa 2); codigo C++ do injetor (etapa 3). Esta etapa so empacota, ativa, supervisiona e atualiza.
- Update delta, MSIX, instalacao por usuario sem admin, macOS.
- Telemetria remota na v1 (ver ADR-08). Fica so o diagnostico local.
- Varredura de perfis de outros usuarios na desinstalacao (ver ADR-09).

---

## 2. Requisitos

### Funcionais

| ID | Requisito |
|---|---|
| RF-01 | O setup instala em `{commonpf64}\draftsage` e exige admin (`PrivilegesRequired=admin`), rodando como processo de 64 bits (`SetupArchitecture=x64`). |
| RF-02 | O setup grava `draftsage-boot.dll` em `{commonappdata}\draftsage\` sem permissao explicita (ACL herdada do ProgramData) e uma copia de reparo em `{app}\draftsage-boot.dll`. |
| RF-03 | O setup NAO grava o valor IFEO. So prepara o boot. |
| RF-04 | O setup mostra, antes de concluir, a tela de politica (Riot ToS 7.1, policy do Pengu sobre automacao, aviso KR) com aceite obrigatorio. |
| RF-05 | Ao fim do setup interativo, o daemon e iniciado como o usuario original nao elevado (`runasoriginaluser`), e no primeiro run cria a entrada HKCU Run se o toggle `autostart` estiver ligado (padrao ligado). |
| RF-06 | `draftsage.exe activate` liga o injetor: se falta boot atualizado ou o IFEO nao aponta para o nosso boot, executa um unico comando elevado (`cmd /c` com `Verb=runas`) que copia o boot e grava o IFEO com `reg.exe`; depois grava o ponteiro por usuario sem admin. |
| RF-07 | `activate` recusa (codigo 20) se ja existir `Debugger` de terceiros no IFEO do `LeagueClientUx.exe`, explica o motivo e oferece o modo Pengu. Nunca sobrescreve. |
| RF-08 | `activate` recusa (codigo 21) se a versao major do CEF do client (versao de arquivo do `libcef.dll`) nao estiver em `supported_cef_majors` do ultimo manifesto valido ou da lista embutida, ou se o kill switch estiver ligado. |
| RF-09 | `deactivate` apaga so o ponteiro `%LOCALAPPDATA%\draftsage\runtime\active`, sem UAC. |
| RF-10 | `remove-boot` executa elevado `reg delete` do valor `Debugger` (so se for nosso) e depois `del` do boot, nessa ordem, encadeados com `&&`. |
| RF-11 | `repair` reinstala o boot a partir de `{app}\draftsage-boot.dll` (elevado) quando o arquivo em ProgramData sumiu, foi quarentenado ou tem versao menor. |
| RF-12 | A tray mostra estado do daemon, do client (fechado, Riot Client, LCUX aberto), do injetor (desligado, modo Pengu, ativo, recusado pelo boot, CEF incompativel, kill switch) e da atualizacao; oferece toggles rapidos, abrir logs, exportar diagnostico, verificar atualizacao, ativar/desativar e sair. |
| RF-13 | O launcher detecta o client lendo `C:\ProgramData\Riot Games\RiotClientInstalls.json` e consultando processo e lockfile com psutil, com intervalo adaptativo (padrao 5 s ocioso, 1 s com Riot Client aberto), e repassa porta e senha ao conector LCU (etapa 1). Implementado uma vez so em `lcu/discovery.py` (00-visao-geral C-24). |
| RF-14 | Antes de cada sessao do client (Riot Client detectado, LCUX ainda nao aberto), o launcher reavalia CEF e kill switch; se incompativel, apaga o ponteiro para o client abrir limpo e avisa na tray. |
| RF-15 | Modo Pengu: `pengu-install` detecta o Pengu Loader (v1.1.6 ou v1.2) e copia o bundle do painel para a pasta de plugins dele; `pengu-uninstall` remove so a nossa pasta. Nao mexe em IFEO. |
| RF-16 | O atualizador consulta o manifesto do canal (stable ou beta) no maximo a cada 6 h e sob demanda, verifica assinatura Ed25519, baixa o setup, confere SHA-256 e Authenticode (mesmo publisher do binario em execucao) e so entao oferece aplicar. |
| RF-17 | A aplicacao do update so ocorre com o usuario pedindo (tray ou `POST /v1/system/update/apply`) e com `LeagueClientUx.exe` e `LeagueClient.exe` fechados. |
| RF-18 | O daemon lanca o setup sem elevacao (o Inno se eleva sozinho), com `/SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG="<updates>\setup-<versao>.log"`, e sai. O setup espera o mutex do daemon sumir (`CheckForMutexes`, ate 30 s) e, no fim, reinicia o daemon como usuario original. |
| RF-19 | Core e painel ficam em pastas versionadas `{app}\versions\<x.y.z>\`; o ponteiro passa a apontar para a nova versao so depois do update concluido. O daemon remove versoes antigas nao referenciadas, mantendo a anterior para rollback. |
| RF-20 | Se o update falhar em qualquer etapa, o daemon mantem a versao atual, registra o motivo e mostra o link da release. |
| RF-21 | A desinstalacao: (a) se o `Debugger` for nosso (caminho completo), apaga o valor e depois a chave se ficar vazia (HKLM64); (b) apaga o boot do ProgramData (com `uninsrestartdelete` se estiver em uso); (c) chama `draftsage.exe uninstall-cleanup` como usuario original para limpar HKCU Run, ponteiro, pasta do plugin no Pengu e, se o usuario confirmar, `%LOCALAPPDATA%\draftsage` e o segredo no Credential Manager; (d) remove `{app}`, atalhos e regra de firewall se existir. |
| RF-22 | A desinstalacao nunca apaga `Debugger` de terceiros nem a chave IFEO inteira quando houver outros valores nela. |
| RF-23 | `diag` (comando unico com a etapa 1; 00-visao-geral secao 7) gera `%USERPROFILE%\Desktop\draftsage-diag-<data>.zip` com logs, versoes, estado do IFEO (leitura), `boot.log`, `libcef.dll` versao e config sem segredos. |
| RF-24 | O daemon expoe ao painel o estado do sistema via bridge (`GET /v1/system`) e aceita `POST /v1/system/activate`, `/v1/system/deactivate`, `/v1/system/update/check` e `/v1/system/update/apply`. |
| RF-25 | Instancia unica: mutex nomeado `Local\draftsage-daemon`. Segunda instancia de `run` sinaliza a primeira (mostrar tray) e sai com codigo 0. |

### Nao funcionais

| ID | Requisito |
|---|---|
| RNF-01 | Nenhum componente residente roda elevado. Elevacao so no setup, no uninstaller e nos comandos `reg`/`copy`/`del` de `activate`, `remove-boot` e `repair`. O PyInstaller NAO usa `--uac-admin`. |
| RNF-02 | Toda falha de ativacao, boot, CEF ou update resulta em client abrindo normalmente sem o painel. O draftsage nunca impede o client de iniciar. |
| RNF-03 | Ocioso (client fechado), o launcher usa menos de 1% de CPU media e menos de 80 MB de RAM (meta, medir no spike). |
| RNF-04 | Do processo do LCUX aparecer ate o conector receber a porta: menos de 3 s no modo rapido. |
| RNF-05 | Todos os PE distribuidos (setup, uninstaller, `draftsage.exe`, `.pyd`/`.dll` proprios do onedir, `draftsage-core.dll`, `draftsage-boot.dll`) assinados com Authenticode, timestamp e a mesma identidade entre versoes. |
| RNF-06 | Nenhum segredo (senha do lockfile, token do bridge, chave da Anthropic) em logs, diag ou instalador. |
| RNF-07 | `draftsage-core.dll` e `draftsage-boot.dll` com CRT estatico (`/MT`): o setup nao instala VC++ redistribuivel. |
| RNF-08 | Setup offline: nao baixa nada durante a instalacao. |
| RNF-09 | Build reproduzivel: `uv sync --frozen`, `npm ci` (a etapa 2 usa npm com `package-lock.json`), versoes fixadas de Inno e MSVC no CI. |
| RNF-10 | Comando da entrada HKCU Run com no maximo 260 caracteres. |
| RNF-11 | Textos de UI em pt-BR, sem emojis. |

---

## 3. Arquitetura

### Visao geral

```
                         GitHub Releases (canal stable / beta)
                         latest-stable.json  latest-beta.json  draftsage-x.y.z-setup.exe
                                     ^  (HTTPS, usuario comum)
                                     |
+------------------------------- sessao do usuario (nao elevado) -----------------------------+
|                                                                                              |
|  HKCU\...\Run  --->  draftsage.exe run --idle   (PyInstaller onedir, {app}\daemon\)          |
|                      +-----------------------------------------------------------+           |
|                      | launcher/   tray, mutex Local\draftsage-daemon, CLI       |           |
|                      | client_watch/  RiotClientInstalls.json + psutil + lockfile|---+       |
|                      | activation/    winreg (leitura) | reg.exe runas (escrita) |   |       |
|                      | updater/       manifesto Ed25519, sha256, Authenticode    |   |       |
|                      | pengu_mode/    copia do painel para plugins do Pengu      |   |       |
|                      | diag/          zip sanitizado                              |   |       |
|                      |----------------- etapa 1 (mesmo processo) -----------------|   |       |
|                      | lcu/  features/  builds/  llm/  bridge (127.0.0.1+token)  |<--+       |
|                      +-----------------------------------------------------------+           |
|                          |  escreve                         ^ HTTP/WS 127.0.0.1             |
|                          v                                  |                               |
|   %LOCALAPPDATA%\draftsage\  runtime\  bridge.json  token  config.toml  logs\                |
|                          ^ le                               |                               |
+--------------------------|-----------------------------------|-------------------------------+
                           |                                   |
  LeagueClient.exe --CreateProcess--> [IFEO HKLM64 Debugger]    |
                                           |                    |
                rundll32 "%ProgramData%\draftsage\draftsage-boot.dll", #6000  (etapa 3)
                                           | le active, verifica assinatura do draftsage-core.dll
                                           v
                LeagueClientUx.exe  <-- {app}\versions\x.y.z\draftsage-core.dll  --> serve {app}\versions\x.y.z\panel\
                (CEF 108)                                      painel (etapa 2) ------------+

  Maquina (admin, so setup/uninstall/activate/remove-boot/repair):
    {app} = C:\Program Files\draftsage\        daemon\ draftsage-boot.dll(copia) versions\x.y.z\{draftsage-core.dll,panel\}
    C:\ProgramData\draftsage\draftsage-boot.dll          (ACL herdada: Users RX)
    HKLM64\...\Image File Execution Options\LeagueClientUx.exe  Debugger (so via activate)
```

### Componentes e responsabilidades

| Componente | Onde | Responsabilidade |
|---|---|---|
| `installer/setup.iss` | Inno Setup 7.1.1 | Payload, ACL, pagina de politica, `[Code]` de IFEO e boot na desinstalacao, espera do mutex, reinicio do daemon. |
| `draftsage/launcher/` | daemon | Entrada `__main__`, parse de subcomandos, mutex, codigos de saida, sobe tray e TaskGroup do daemon. |
| `draftsage/launcher/tray.py` | daemon | Icone e menu (pystray 0.19.5 + Pillow, ou Win32 via ctypes; decisao no spike T-03). Roda em thread propria; fala com o loop asyncio por `loop.call_soon_threadsafe`. |
| `draftsage/activation/` | daemon | Leitura do IFEO por `winreg` (`KEY_WOW64_64KEY`), comparacao de caminho, montagem do comando elevado, ponteiro, leitura de `boot.log`, versao do boot. |
| `draftsage/client_watch/` | daemon | Descoberta da instalacao, estado do client, versao do `libcef.dll`, eventos `client_up`/`client_down` para o conector LCU. |
| `draftsage/updater/` | daemon | Manifesto, verificacao, download, Authenticode, aplicacao, rollback, kill switch. |
| `draftsage/pengu_mode/` | daemon | Deteccao do Pengu e copia do painel. |
| `draftsage/diag/` | daemon | Zip sanitizado. |
| `ci/release.yml` | GitHub Actions | Build das 3 partes, assinatura, ISCC, manifesto assinado, upload. |

### Fluxos principais

**Instalacao**

1. Usuario roda `draftsage-x.y.z-setup.exe` (UAC).
2. Pagina de politica com aceite. Se `LeagueClientUx.exe` estiver aberto, aviso: o boot sera trocado no proximo reboot.
3. Copia `{app}\daemon\`, `{app}\versions\x.y.z\`, `{app}\draftsage-boot.dll`, `{commonappdata}\draftsage\draftsage-boot.dll` (`restartreplace uninsrestartdelete`).
4. `[Run]` postinstall: `draftsage.exe run --first-run` como usuario original.
5. Primeiro run: cria `%LOCALAPPDATA%\draftsage\`, `config.toml` a partir do padrao, `bridge.json`, entrada HKCU Run; tela de boas-vindas que oferece: modo Pengu (se detectado), ativar injetor, ou nada.

**Ativacao do injetor**

1. `activate` le IFEO. Se `Debugger` existe e nao e nosso: codigo 20.
2. Verifica CEF e kill switch: codigo 21 se bloqueado.
3. Se boot em ProgramData falta ou tem versao menor que `{app}\draftsage-boot.dll`, ou IFEO nao aponta para o nosso boot: um prompt UAC com `cmd /c "copy /y ... && reg add ... /f"`.
4. Grava `active` (temp + rename, UTF-8 sem BOM) com `{app}\versions\x.y.z`.
5. Estado vira `active`; a injecao vale a partir do proximo launch do LCUX.

**Sessao do client**

1. `client_watch` ve `RiotClientServices.exe` ou `LeagueClient.exe`: muda para polling rapido e reavalia CEF/kill switch (RF-14).
2. `LeagueClientUx.exe` sobe (com ou sem injecao), lockfile aparece: conector LCU (etapa 1) conecta.
3. Se ativo, o painel no client se conecta ao bridge lendo `bridge.json` via core (etapa 3) ou via plugin Pengu.
4. Client fecha: volta ao polling ocioso; updates pendentes podem ser aplicados.

**Atualizacao**

```
daemon (usuario) -- GET latest-<canal>.json + .sig --> verifica Ed25519
   -> versao > atual e min_launcher_version <= atual ? -> GET setup.exe -> sha256 -> Authenticode (mesmo publisher)
   -> estado "pronto" (tray + GET /v1/system)
   -> usuario pede aplicar e client fechado
   -> ShellExecute "open" setup.exe /SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG=...
   -> daemon sai (libera mutex)
setup (eleva por UAC) -> espera mutex -> instala versions\y.y.y, daemon\, boot (se maior)
   -> [Run] draftsage.exe run --post-update y.y.y  (runasoriginaluser)
daemon novo -> se ativo, regrava ponteiro para versions\y.y.y -> limpa versoes antigas
```

**Desinstalacao**

```
uninstaller (admin) -> exec draftsage.exe uninstall-cleanup (usuario original, a verificar no uninstaller, ver Q-07)
   -> RemoveIfeoIfOurs (HKLM64: valor Debugger, depois chave se vazia)
   -> DeleteFile boot ProgramData (falhou: uninsrestartdelete)
   -> remove {app}, atalhos, dir vazio do ProgramData
```

### Decisoes (ADR curtas)

**ADR-01. Instalador Inno Setup 7.1.1 por maquina.**
Decisao: Inno Setup 7.1.1 com `PrivilegesRequired=admin`, `SetupArchitecture=x64`, copiando o desenho do `build/setup.iss` do Pengu v1.2.
Motivo: o IFEO fica em HKLM e o alvo dele precisa estar numa pasta que usuario comum nao grava; so um instalador por maquina garante uma desinstalacao que remove o IFEO antes da DLL.
Rejeitadas: Tauri 2.13.1 + NSIS (mais uma stack, sidecar espera binario unico, o proprio Pengu saiu do Tauri na v1.2); Velopack 1.2.161 (per-user, hook de uninstall sem elevacao e com 30 s, IFEO pode sobrar apontando para nada); MSIX (nao grava HKLM real); WiX 7.0.1 (exige aceitar a OSMF EULA e nao traz vantagem para um unico pacote).

**ADR-02. Launcher, tray e updater dentro do daemon Python.**
Decisao: um unico `draftsage.exe` (PyInstaller 6.22.3 onedir, `--noconsole`, bootloader recompilado) e daemon, launcher, tray e atualizador.
Motivo: uma linguagem a menos, um processo residente. Rejeitadas: launcher .NET 10 (bom, mas e a quinta stack) e Tauri (idem, mais WebView2). Revisitar se a tray em Python se mostrar instavel no spike T-03.

**ADR-03. IFEO via rundll32 + draftsage-boot.dll fixo em ProgramData, ativacao explicita.**
Decisao: valor `rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000`, gravado so por `activate` com `reg.exe` elevado; leitura por `winreg`. Ponteiro por usuario em `%LOCALAPPDATA%\draftsage\runtime\active`.
Motivo: exe proprio como Debugger foi quarentenado pelo Defender (Pengu, `pengu-boot.exe`); escrita direta por API em IFEO dispara heuristica (comentario do `IfeoAction.cs`); ligar/desligar sem UAC depois da primeira vez.
Rejeitadas: IFEO apontando para `{app}` (remover a pasta quebra o client); symlink `version.dll` na pasta do LoL (mexe na instalacao da Riot, sujeito a reparo do client).

**ADR-04. Desinstalacao apaga o valor Debugger, nao a chave inteira.**
Conflito: o `setup.iss` do Pengu usa `RegDeleteKeyIncludingSubkeys` na chave `LeagueClientUx.exe`. Decisao: `RegDeleteValue(HKLM64, IfeoKey, 'Debugger')` e depois `RegDeleteKeyIfEmpty` (funcoes conferidas na doc do Inno). Motivo: a chave pode ter outros valores (por exemplo mitigacoes ou flags de outra ferramenta); apagar so o que e nosso e mais seguro.

**ADR-05. Coexistencia com o Pengu: recusa, nunca sobrescreve.**
Decisao: `activate` recusa se houver `Debugger` de terceiros. Conflito com o `IfeoAction.cs` do Pengu, que trata qualquer valor que nao seja o seu como "nao ligado" e regrava. Nos nao seguimos isso: oferecemos o modo Pengu. Na comparacao, "nosso" e o caminho completo `C:\ProgramData\draftsage\draftsage-boot.dll` entre aspas apos `rundll32` (case-insensitive, normalizado), nunca so o nome do arquivo.

**ADR-06. Reinicio do daemon pelo setup com `runasoriginaluser`, nao `runascurrentuser`.**
Conflito: a pesquisa de boas praticas e a arquitetura citam `runascurrentuser` como forma de rodar o app sem elevacao, copiando o `[Run]` do Pengu. A doc do Inno diz o contrario: `runascurrentuser` herda as credenciais do Setup ("typically, full administrative privileges"); `runasoriginaluser` usa as credenciais de antes do UAC e e o padrao de `postinstall`, mas nao tem efeito se o Setup foi iniciado ja elevado. Decisao: `[Run]` com `runasoriginaluser` e o daemon lanca o setup sem elevacao (`ShellExecute` com verbo `open`), deixando o proprio Inno pedir o UAC. Assim o daemon reiniciado roda como usuario comum (RNF-01). Se o usuario rodar o setup com "Executar como administrador", o daemon nao e iniciado pelo setup; o HKCU Run cuida do proximo logon e a tela final diz para abrir pelo menu Iniciar.

**ADR-07. Assinatura do update: Ed25519 proprio no manifesto + Authenticode no setup.**
Decisao: manifesto JSON assinado com Ed25519 (biblioteca `cryptography` 51.0.1, chave publica embutida no daemon, duas chaves aceitas para rotacao), `sha256` do setup no manifesto, e `WinVerifyTrust` com checagem de que o publisher do setup e igual ao do `draftsage.exe` em execucao.
Rejeitadas: ISSigTool do Inno (ainda "technology preview", formato pode mudar); minisign 2.0.1 (exige binario externo ou implementacao do formato; Ed25519 direto e equivalente e cabe no Python). So TLS: insuficiente se o repositorio ou o token de release vazar.

**ADR-08. Sem telemetria remota na v1.**
Conflito: a arquitetura propoe telemetria opt-in com endpoint proprio. Decisao: v1 so tem `diag` local; nada sai da maquina alem de manifesto, download e as chamadas da etapa 1. Motivo: nao ha endpoint, o projeto pode ser so de uso pessoal (Q-02), e telemetria em ferramenta que roda junto do client conta contra a reputacao. Revisitar com sentry-sdk 3.1.0 opt-in se o projeto for publico.

**ADR-09. Dados por usuario de outras contas ficam.**
Decisao: o uninstaller limpa so o usuario original. Itens de outras contas (`active`, Run, config) ficam inertes porque o IFEO e o boot sao removidos; a entrada Run de outra conta aponta para um exe que nao existe e o Windows apenas falha ao iniciar. Registrado como limitacao conhecida (Q-06).

**ADR-10. Pastas versionadas para core e painel.**
Decisao: `{app}\versions\<x.y.z>\` com `draftsage-core.dll` e `panel\`; o daemon (`{app}\daemon\`) nao e versionado porque esta parado durante o update. Motivo: `draftsage-core.dll` fica mapeado no LCUX; sobrescrever no lugar falha. O boot so e trocado quando a versao de arquivo aumenta, com `restartreplace`.

**ADR-11. Auto-start por HKCU Run escrito pelo daemon.**
Decisao: valor `draftsage` em `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` = `"C:\Program Files\draftsage\daemon\draftsage.exe" run --idle`, gravado pelo daemon nao elevado no primeiro run e pelo toggle. Rejeitada: o boot iniciar o daemon quando o LCUX abre (rundll32 lancando exe pode virar heuristica de AV, e o daemon precisa existir sem injetor). O instalador nunca grava HKCU (over-the-shoulder UAC grava no perfil errado).

**ADR-12. CEF lido do arquivo, nao do core.**
Decisao: o launcher le a versao de arquivo de `<pasta do LoL>\libcef.dll` (`win32api.GetFileVersionInfo`, pywin32 312) antes de cada sessao. Motivo: permite bloquear a injecao antes do client abrir, sem depender de o core ter rodado. O core continua com sua checagem propria (`cef_version_info`). Versao local conferida na pesquisa: `108.4.13+ga98cd4c+chromium-108.0.5359.125`.

---

## 4. Contratos com as outras etapas

### 4.1 Paths (consolidados em 00-visao-geral C-02 a C-05, que prevalece)

| Item | Caminho | Dono escrita | Leitores |
|---|---|---|---|
| Instalacao | `C:\Program Files\draftsage\` (`{commonpf64}\draftsage`) | setup | todos |
| Daemon | `{app}\daemon\draftsage.exe` (onedir) | setup | Run, setup |
| Core e painel | `{app}\versions\<x.y.z>\draftsage-core.dll`, `{app}\versions\<x.y.z>\panel\` | setup | boot, core |
| Manifesto do painel | `{app}\versions\<x.y.z>\panel\manifest.json` | build etapa 2 | daemon, core |
| Copia de reparo do boot | `{app}\draftsage-boot.dll` | setup | `repair`, `activate` |
| Boot | `C:\ProgramData\draftsage\draftsage-boot.dll` | setup, `activate`/`repair` elevados | Windows (IFEO) |
| Dados do usuario | `%LOCALAPPDATA%\draftsage\` (platformdirs `user_data_dir("draftsage", appauthor=False)`, a confirmar com a spec 01) | daemon | todos |
| Ponteiro | `%LOCALAPPDATA%\draftsage\runtime\active` | daemon | boot |
| Log do boot | `%LOCALAPPDATA%\draftsage\logs\boot.log` | boot | daemon |
| Bridge | `%LOCALAPPDATA%\draftsage\bridge.json` | daemon | core/preload, plugin Pengu (via daemon) |
| Config | `%LOCALAPPDATA%\draftsage\config.toml` | daemon | daemon |
| Estado do injetor | `%LOCALAPPDATA%\draftsage\runtime\injector-status.json` | core | daemon |
| Logs do daemon | `%LOCALAPPDATA%\draftsage\logs\` | daemon | `diag` |
| Updates baixados | `%LOCALAPPDATA%\draftsage\updates\` | daemon | daemon |

### 4.2 Com a etapa 3 (injetor)

- IFEO: chave `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe` (vista de 64 bits), valor `Debugger` `REG_SZ`:
  ```
  rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000
  ```
  O caminho e gravado expandido (sem `%ProgramData%`), como o Pengu faz com `BootStubInstaller.InstalledPath`.
- `draftsage-boot.dll` exporta o ordinal 6000 (`_BootstrapEntry`, via `.def`), compilado com `/MT`, com `FileVersion` no recurso de versao (o launcher compara versoes por ele).
- Ponteiro `active`: uma linha, UTF-8 sem BOM, caminho absoluto do diretorio que contem `draftsage-core.dll`. Exemplo: `C:\Program Files\draftsage\versions\0.4.0`. Ausente, vazio, relativo ou sem `draftsage-core.dll`: o boot lanca o client sem injecao e escreve o motivo em `boot.log`.
- `boot.log`: texto UTF-8, uma linha por recusa, a ultima linha nao vazia que nao comeca com `WARNING` e o "ultimo motivo" (mesmo contrato do `ActivePointer.ReadLastRefusal` do Pengu). Exemplo: `2026-12-21T19:02:11Z draftsage-core.dll signature invalid`.
- O boot verifica a assinatura propria (ECDSA P-256 numa secao do `draftsage-core.dll`, chave do draftsage, nunca a do Pengu) e o Authenticode antes de injetar.
- `runtime\injector-status.json`, escrito pelo core a cada injecao. Schema final em 00-visao-geral C-06 (une esta proposta com a da spec 03 4.3; o exemplo abaixo e a proposta original):
  ```json
  {
    "schema": 1,
    "core_version": "0.4.0",
    "cef_version": "108.4.13+ga98cd4c+chromium-108.0.5359.125",
    "cef_major": 108,
    "pid": 12345,
    "injected_at": "2026-12-21T19:02:13Z",
    "renderer_hooked": true,
    "panel_loaded": true,
    "error": null
  }
  ```
- Painel servido pelo core a partir de `<diretorio do ponteiro>\panel\`.
- Codigos de saida que o boot NAO usa: o boot sempre deixa o client abrir.

### 4.3 Com a etapa 1 (daemon)

- Mesmo executavel. Esta etapa e dona de `draftsage/launcher`, `activation`, `client_watch`, `updater`, `pengu_mode`, `diag` e da secao `[system]` da config; a etapa 1 e dona do resto.
- `client_watch` publica para o conector LCU (interface interna):
  ```python
  @dataclass(frozen=True)
  class ClientInfo:
      install_dir: Path       # pasta do LoL
      pid: int                # LeagueClientUx.exe
      port: int
      password: SecretStr
      protocol: str           # "https"
      source: Literal["lockfile", "cmdline"]

  class ClientWatch(Protocol):
      async def wait_up(self) -> ClientInfo: ...
      async def wait_down(self) -> None: ...
      def state(self) -> Literal["closed", "riot_client", "lcux"]: ...
  ```
- Descoberta do client: um so componente, `lcu/discovery.py` da etapa 1, implementa `ClientWatch`/`ClientInfo` abaixo (00-visao-geral C-24); `client_watch/` desta etapa fica so com a leitura da versao do `libcef.dll` e a reavaliacao de CEF/kill switch.
- Mutex `Local\draftsage-daemon` criado no inicio de `run`; o setup usa o mesmo nome em `AppMutex` e `CheckForMutexes`.
- `bridge.json` (ACL herdada do perfil do usuario), gerado no primeiro run:
  ```json
  {"schema": 1, "name": "draftsage", "host": "127.0.0.1", "port": 48410, "token": "<token_urlsafe(32)>", "pid": 8812, "version": "0.4.0", "api_version": "1.0.0", "started_at": "2026-12-21T18:00:00Z"}
  ```
  Schema final em 00-visao-geral C-07: regravado a cada start e removido no shutdown limpo; porta 48410-48419 (provisoria).
- Chave da Anthropic: so keyring (servico `draftsage`, usuario `anthropic_api_key`, a confirmar com a spec 01). O instalador nao pergunta nem grava.
- Codigos de saida da CLI (tabela unificada com a etapa 1 em 00-visao-geral secao 7, que acrescenta 3 = config invalida, 4 = sem porta livre, 5 = migracao falhou):

| Codigo | Significado |
|---|---|
| 0 | Sucesso (ou nada a fazer) |
| 1 | Erro inesperado (ver log) |
| 2 | Uso invalido da CLI |
| 10 | UAC negado ou cancelado |
| 11 | Comando elevado falhou (codigo do `cmd` no log) |
| 12 | `draftsage-boot.dll` ausente em `{app}` |
| 13 | Falha ao gravar ou apagar o ponteiro |
| 20 | Debugger de terceiros no IFEO |
| 21 | CEF incompativel ou kill switch |
| 22 | Client aberto (operacao exige client fechado) |
| 30 | Update: manifesto ou assinatura invalidos |
| 31 | Update: download, sha256 ou Authenticode falharam |
| 40 | Pengu nao encontrado ou versao nao suportada |

### 4.4 Com a etapa 2 (painel)

- Bundle entregue pelo build da etapa 2 em `panel/` com `index.js` (ES module) e `manifest.json`:
  ```json
  {"schema": 1, "name": "draftsage-panel", "version": "0.4.0", "entry": "index.js", "api_major": {"min": 1, "max": 1}, "host_api": 1, "sha256": "<hash>", "built_at": "...", "target": "chrome108"}
  ```
  Formato unificado com a spec 02 em 00-visao-geral C-18 (o daemon checa compatibilidade pelo `api_major`, sem `min_daemon`).
- Modo Pengu: o mesmo bundle copiado para `<plugins do Pengu>\draftsage\` (sem namespace, por causa do bug de `meta.name` no Pengu v1.1.6; spec 02 ADR-08 e 00-visao-geral C-19). O daemon grava ali a copia do `bridge.json` (C-09).
- Bridge (servido pelo daemon, implementado na etapa 1, payload definido aqui). Todas as rotas exigem `Authorization: Bearer <token>`.

`GET /v1/system`:
```json
{
  "version": "0.4.0",
  "channel": "stable",
  "mode": "injector",
  "activation": {
    "state": "active",
    "boot_installed": true,
    "boot_version": "0.4.0.0",
    "ifeo": "ours",
    "last_boot_refusal": null
  },
  "client": {"state": "lcux", "cef_version": "108.4.13", "cef_major": 108, "cef_supported": true},
  "update": {"state": "ready", "available_version": "0.5.0", "notes_url": "https://github.com/<org>/draftsage/releases/tag/v0.5.0"},
  "kill_switch": false,
  "autostart": true
}
```
Valores: `mode` em `none|pengu|injector`; `activation.state` em `off|active|blocked_cef|blocked_kill_switch|foreign_debugger|boot_missing`; `ifeo` em `absent|ours|foreign`; `client.state` em `closed|riot_client|lcux`; `update.state` em `none|checking|downloading|ready|applying|error`.

`POST /v1/system/update/check` -> `202` e evento WS `system.changed` (00-visao-geral secao 4).
`POST /v1/system/update/apply` -> `202` se o client estiver fechado; `409 {"error":{"code":"client_open","message":"..."}}` se aberto (formato de erro em 00-visao-geral C-13) (o painel so roda com o client aberto, entao na pratica agenda: o daemon aplica quando o client fechar, se `apply_on_client_exit` for `true` no corpo).
`POST /v1/system/activate` -> `202`, resultado pelo evento `system.activation` com o codigo da tabela 4.3.
`POST /v1/system/deactivate` -> `200`.
Evento WS: `{"type":"system.changed","data":<GET /v1/system>}`.

### 4.5 Manifesto de update (contrato publico)

Arquivos por release no GitHub Releases: `draftsage-<versao>-setup.exe`, `latest-<canal>.json`, `latest-<canal>.json.sig` (assinatura Ed25519 de 64 bytes em base64 sobre os bytes exatos do JSON). URL fixa do canal: `https://github.com/<org>/draftsage/releases/latest/download/latest-stable.json` para stable; beta por URL de um release fixo `channel-beta` atualizado pelo CI (a verificar se a URL `latest/download` ignora prereleases, ver Q-11).

```json
{
  "schema": 1,
  "channel": "stable",
  "version": "0.5.0",
  "published_at": "2026-12-21T18:00:00Z",
  "setup_url": "https://github.com/<org>/draftsage/releases/download/v0.5.0/draftsage-0.5.0-setup.exe",
  "sha256": "<64 hex>",
  "size": 41234567,
  "min_launcher_version": "0.3.0",
  "min_config_schema": 2,
  "supported_cef_majors": [108],
  "injector_kill_switch": false,
  "notes_url": "https://github.com/<org>/draftsage/releases/tag/v0.5.0",
  "key_id": "k1"
}
```

Regras: rejeitar se a assinatura falhar, se `key_id` nao estiver na lista embutida, se `version` for menor ou igual a atual (anti-downgrade), se `published_at` for anterior ao ultimo manifesto aceito, ou se `setup_url` nao comecar com `https://github.com/<org>/draftsage/releases/download/`. `supported_cef_majors` e `injector_kill_switch` valem mesmo quando nao ha versao nova (o manifesto e consultado tambem para isso). Sem rede, vale o ultimo manifesto aceito (cache em `updates\last-manifest.json`) e, sem cache, a lista embutida no build.

### 4.6 Setup.iss (contrato com o CI)

`ISCC.exe /DPayloadDir=<dir> /DOutputDirectory=<dir> /DMyAppVersion=<x.y.z> installer\setup.iss`. O payload esperado:
```
<PayloadDir>\daemon\draftsage.exe (+ _internal\)
<PayloadDir>\draftsage-core.dll
<PayloadDir>\draftsage-boot.dll
<PayloadDir>\panel\ (index.js, manifest.json; sem assets, C-18)
<PayloadDir>\config.default.toml
<PayloadDir>\licenses\ (LICENSE, THIRD_PARTY_NOTICES.txt com o MIT do Pengu)
```

---

## 5. Stack e dependencias

| Item | Versao | Uso | Fonte |
|---|---|---|---|
| Inno Setup | 7.1.1 (2026-10-28; 7.2.0 e pre-release) | Setup x64, `[Code]`, SignTool | https://github.com/jrsoftware/issrc/releases/tag/is-7_1_1 (conferido com `gh` nesta data) |
| pyinstaller | 6.22.3 (2026-09-12, Python >=3.8,<3.16) | Onedir do daemon | https://pypi.org/project/pyinstaller/6.22.3/ |
| pyinstaller-hooks-contrib | 2026.11 | Hooks de terceiros | https://pypi.org/project/pyinstaller-hooks-contrib/2026.11/ |
| nuitka | 4.4.4 | Plano B de empacotamento | https://pypi.org/project/nuitka/4.4.4/ |
| uv | 0.14.0 | Lock e build | https://pypi.org/project/uv/0.14.0/ |
| psutil | 7.2.2 | Processos e linha de comando | https://pypi.org/project/psutil/7.2.2/ |
| pywin32 | 312 (Python >=3.9) | Mutex, versao de arquivo, `WinVerifyTrust` (a verificar se exposto; senao ctypes em `wintrust.dll`), ShellExecute | https://pypi.org/project/pywin32/312/ |
| cryptography | 51.0.1 (2026-12-04, Python >=3.9) | Verificacao Ed25519 do manifesto | https://pypi.org/project/cryptography/51.0.1/ |
| pystray | 0.19.5 (2023-09-17, sem release depois) | Tray (candidato, spike T-03) | https://pypi.org/project/pystray/0.19.5/ |
| Pillow | 13.0.0 (2026-10-16, Python >=3.11) | Icone da tray (dependencia do pystray) | https://pypi.org/project/pillow/ |
| platformdirs | 4.16.0 | Paths por usuario (ja na stack) | `docs/decisao-de-stack.md` |
| keyring | 25.7.0 | Remover segredo no cleanup (ja na stack) | `docs/decisao-de-stack.md` |
| httpx2 | 2.18.1 | Download do manifesto e do setup (mesma stack da etapa 1; nao confundir com httpx 0.29.0) | https://pypi.org/project/httpx2/2.18.1/ |
| anthropic | 2.24.0 (depende de httpx2 e, no win32, de truststore) | Vai no bundle; afeta coleta do PyInstaller | https://pypi.org/project/anthropic/2.24.0/ |
| signtool | Windows SDK (versao do runner, a verificar) | Authenticode | https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options |
| signpath/github-action-submit-signing-request | v1 | Assinatura no CI se a SignPath aceitar | `pengu-src/pl/.github/workflows/release.yml` |
| sentry-sdk | 3.1.0 | Nao usado na v1 (ADR-08) | https://pypi.org/project/sentry-sdk/3.1.0/ |

Funcoes e diretivas do Inno conferidas na doc oficial nesta data: `RegDeleteValue`, `RegDeleteKeyIfEmpty`, `CheckForMutexes`, `AppMutex`, `CloseApplications`, `SignTool`, `SignedUninstaller`, `SetupArchitecture`, flags `runasoriginaluser`/`runascurrentuser`, parametros `/SILENT`, `/VERYSILENT`, `/SUPPRESSMSGBOXES`, `/NORESTART`, `/CLOSEAPPLICATIONS`, `/LOG=`.

Pontos de atencao ja conhecidos: `truststore` (dependencia do anthropic no Windows) nao pode injetar globalmente no `ssl` a ponto de afetar o contexto TLS da LCU com `riotgames.pem` (a verificar no spike T-02); nao ha hook verificado para httpx2 no hooks-contrib, entao o bundle precisa de teste de importacao.

---

## 6. Estrutura de pastas e arquivos

```
draftsage/
  installer/
    setup.iss                    # Inno Setup 7.1.1
    policy-pt-BR.txt             # texto da pagina de politica (RF-04)
    Portuguese.isl               # se o Inno nao trouxer pt-BR pronto (a verificar em compiler:Languages)
    assets/icon.ico
  daemon/src/draftsage/
    launcher/
      __init__.py
      cli.py                     # subcomandos e codigos de saida
      mutex.py                   # Local\draftsage-daemon
      tray.py
      autostart.py               # HKCU Run
      first_run.py
    activation/
      ifeo.py                    # leitura winreg KEY_WOW64_64KEY, classificacao ours/foreign/absent
      elevate.py                 # ShellExecuteEx runas cmd /c, captura de exit code
      pointer.py                 # active (temp + replace, UTF-8 sem BOM)
      boot.py                    # versao do boot, boot.log
    client_watch/
      installs.py                # RiotClientInstalls.json
      watcher.py                 # psutil + lockfile, intervalo adaptativo
      cef.py                     # versao do libcef.dll
    updater/
      manifest.py                # schema pydantic + Ed25519
      keys.py                    # chaves publicas embutidas (k1, k2)
      download.py
      authenticode.py
      apply.py
      versions.py                # limpeza de {app}\versions
    pengu_mode/
      detect.py
      install.py
    diag/
      export.py
      redact.py
    system_api.py                # payload de GET /v1/system (rotas registradas no bridge da etapa 1)
  daemon/draftsage.spec          # spec do PyInstaller (onedir, noconsole, version-file)
  daemon/version_info.txt
  scripts/
    build-daemon.ps1
    build-release.ps1            # junta payload e chama ISCC
    sign-all.ps1
    make-manifest.py             # gera e assina latest-<canal>.json
    new-update-key.py            # gera par Ed25519 (uso offline)
  .github/workflows/release.yml
  tests/installer/               # testes Pester ou pytest de ponta a ponta em VM (ver secao 9)
```

Layout instalado:

```
C:\Program Files\draftsage\
  daemon\draftsage.exe, _internal\...
  versions\0.4.0\draftsage-core.dll
  versions\0.4.0\panel\index.js, manifest.json
  draftsage-boot.dll                       # copia de reparo
  config.default.toml
  licenses\
  unins000.exe, unins000.dat
C:\ProgramData\draftsage\draftsage-boot.dll
%LOCALAPPDATA%\draftsage\
  bridge.json, token, config.toml, state.db
  runtime\active, runtime\disabled, runtime\boot-state.json, runtime\injector-status.json
  logs\daemon.log (rotativo), logs\boot.log
  updates\last-manifest.json, draftsage-0.5.0-setup.exe, setup-0.5.0.log
```

---

## 7. Configuracao, toggles e defaults

Secao `[system]` do `config.toml` (pydantic-settings, mesma fonte da etapa 1; env `DRAFTSAGE_SYSTEM__<CHAVE>`):

| Chave | Tipo | Padrao | Efeito |
|---|---|---|---|
| `autostart` | bool | `true` | Cria/remove a entrada HKCU Run. |
| `start_minimized` | bool | `true` | `run --idle` sem janela, so tray. |
| `mode` | `none`/`pengu`/`injector` | `none` | Modo de UI no client. Mudar para `injector` chama `activate` (UAC na primeira vez) e exige confirmacao com aviso. |
| `update_channel` | `stable`/`beta` | `stable` | Canal do manifesto. |
| `update_check` | bool | `true` | Consulta periodica do manifesto (tambem traz kill switch e CEF suportado). |
| `update_check_interval_h` | int | `6` | Intervalo minimo entre consultas. |
| `update_auto_download` | bool | `true` | Baixa e verifica em segundo plano; aplicar sempre exige pedido do usuario. |
| `update_apply_on_client_exit` | bool | `false` | Se o usuario pediu aplicar com o client aberto, aplica quando ele fechar. |
| `poll_idle_s` | float | `5.0` | Intervalo do watcher sem Riot Client. |
| `poll_active_s` | float | `1.0` | Intervalo com Riot Client aberto. |
| `honor_kill_switch` | bool | `true` | Desligar so para depuracao; fica fora da UI. |
| `diag_include_config` | bool | `true` | Inclui config sem segredos no zip. |

Defaults das funcoes de jogo (auto-accept, pick/ban automatico desligados com aviso; import e sugestoes ligados) sao da etapa 1; o setup so instala o `config.default.toml` que os contem.

Primeiro run: `mode = none` sempre; a tela de boas-vindas oferece as opcoes, com o aviso de politica (RF-04) repetido antes de ativar o injetor.

---

## 8. Seguranca, riscos e politicas

### Politica Riot, Vanguard e Pengu

- Injetar UI no client e, pela letra dos ToS da Riot (secao 7.1 item 11, "unauthorized third party programs, including mods"), um mod nao autorizado. Nao ha declaracao oficial da Riot sobre o Pengu nem sobre o escopo do Vanguard no LCUX. Por isso: modo `none` por padrao, ativacao explicita com aviso, desativacao em um clique, e o daemon funciona sem injetor.
- Automacao no champ select e citada como bannable pela policy do Pengu; o instalador nao liga nada disso (defaults da etapa 1).
- Contas KR: o aviso de politica menciona a proibicao historica de apps LCU na Coreia. O bloqueio efetivo e da etapa 1 (depende da regiao vinda da LCU); o instalador nao tem como saber a regiao antes do client abrir.
- Nada no `League of Legends.exe`: o IFEO e so do `LeagueClientUx.exe`, o watcher nunca abre handle com escrita em processo da Riot (psutil so le nome, pid, cmdline).
- Kill switch remoto permite desligar a injecao em todos os usuarios sem nova versao se um patch quebrar o client ou a Riot mudar de postura.

### Riscos tecnicos

| Risco | Mitigacao |
|---|---|
| IFEO sobrevive ao uninstall e o client para de abrir | Setup x64, `HKLM64` explicito, valor removido antes da DLL, teste de aceite CA-05. `repair` e `remove-boot` disponiveis pela CLI e pelo menu Iniciar. |
| Pasta do boot gravavel por usuario (escalada, execucao cruzada) | Sem `Permissions` no `[Dirs]`; teste CA-03 com `icacls`. Nenhuma pasta compartilhada com escrita para todos. |
| Ponteiro adulterado aponta para DLL arbitraria | Boot verifica assinatura propria e Authenticode do core (etapa 3); falha abre o client limpo. |
| Antivirus quarentena boot/core/exe | rundll32 + DLL, `reg.exe` para escrita, tudo assinado, bootloader do PyInstaller recompilado, envio ao portal de falso positivo da Microsoft como desenvolvedor a cada release, VirusTotal no CI. `repair` reinstala o boot. |
| Smart App Control bloqueia `.pyd`/`.dll` nao assinados do onedir | Assinar todos os PE do onedir (RNF-05). |
| Update malicioso (repo ou token comprometido) | Ed25519 com chave fora do repo, `sha256`, Authenticode com mesmo publisher, anti-downgrade, prefixo fixo de URL. |
| Update com client aberto (arquivos mapeados) | Exige client fechado, pastas versionadas, `restartreplace` no boot. |
| Daemon rodando elevado | `runasoriginaluser`, lancar setup sem `runas`, sem `--uac-admin`; teste CA-09 confere o token do processo. |
| Vazamento de segredos em logs/diag | Filtro de redacao (senha do lockfile, `Authorization`, token do bridge, `sk-ant-`), teste CA-13 com segredos sinteticos. |
| Conflito com Pengu | Recusa de ativacao com Debugger de terceiros; uninstall compara caminho completo. |
| Falta de VC++ | `/MT` no core e no boot; teste em VM limpa. |
| Reputacao do certificado | Mesma identidade sempre, nada de comportamento PUA (sem telemetria oculta, sem auto-start escondido: aparece em Configuracoes > Apps de inicializacao). |

### Assinatura de codigo

- Azure Artifact Signing: pela pesquisa, so individuos nos EUA e Canada. Para pessoa fisica no Brasil, opcoes: SignPath Foundation (gratuita para OSS com criterios proprios, pode recusar uma ferramenta de injecao) ou certificado OV comercial em token/HSM (custo a verificar). Sem certificado, o projeto so pode ser distribuido para uso pessoal, com SmartScreen e Smart App Control avisando ou bloqueando. Ver Q-01.
- Chave Ed25519 do manifesto: gerada offline, privada fora do GitHub (ou em secret de environment protegido com aprovacao manual, ver Q-09). Duas chaves publicas embutidas (`k1` ativa, `k2` reserva) para rotacao.

### Licencas

`licenses\THIRD_PARTY_NOTICES.txt` com o MIT do Pengu Loader (core e boot derivados, `setup.iss` como referencia), headers do CEF (licenca BSD do CEF, arquivo a conferir no submodulo) e as licencas das dependencias Python coletadas no build.

---

## 9. Testes e criterios de aceite

### Estrategia

- Unitarios (pytest 9.2.0, sem Windows real quando possivel): classificacao do Debugger (`ours/foreign/absent`, aspas, maiusculas, barras, caminho com espacos), montagem do comando elevado (golden strings), ponteiro (sem BOM, atomico), parse e verificacao do manifesto (assinatura valida, invalida, `key_id` desconhecido, downgrade, URL fora do prefixo), redacao de segredos, maquina de estados do watcher com psutil falso, regra de CEF e kill switch.
- Integracao em Windows (runner `windows-latest`): build do onedir e teste de importacao (`draftsage.exe --self-test` importando httpx2, truststore, anthropic, cryptography, pystray), ISCC, instalacao silenciosa `/VERYSILENT`, checagem de arquivos, ACL e registro, desinstalacao silenciosa. O IFEO pode ser testado no runner com um executavel ficticio no lugar do `LeagueClientUx.exe` (a chave e por nome de imagem), sem precisar do client.
- Manual em VM limpa Windows 11 (Hyper-V e Windows Sandbox nao existem no Windows 11 Home desta maquina; usar VirtualBox ou outra VM, a verificar) e na maquina real com o client: ativacao, sessao, update, uninstall, coexistencia com Pengu v1.1.6.
- Antivirus: Defender com protecao em tempo real e Smart App Control (se disponivel na VM), VirusTotal do setup e dos PE.

### Criterios de aceite

| ID | Criterio verificavel |
|---|---|
| CA-01 | Depois do setup, `reg query "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Image File Execution Options\LeagueClientUx.exe" /v Debugger /reg:64` nao retorna valor nosso (setup nao ativa). |
| CA-02 | `C:\ProgramData\draftsage\draftsage-boot.dll` e `C:\Program Files\draftsage\draftsage-boot.dll` existem com o mesmo SHA-256. |
| CA-03 | `icacls C:\ProgramData\draftsage\draftsage-boot.dll` nao mostra `BUILTIN\Users` nem `Everyone` com `(W)`, `(M)` ou `(F)`. |
| CA-04 | `draftsage.exe activate` com IFEO vazio: um unico prompt UAC; depois o valor e exatamente `rundll32 "C:\ProgramData\draftsage\draftsage-boot.dll", #6000` e `active` contem `C:\Program Files\draftsage\versions\<versao>` sem BOM; codigo de saida 0. |
| CA-05 | Ativado e depois desinstalado: o valor `Debugger` nao existe, `draftsage-boot.dll` sumiu do ProgramData (ou esta em `PendingFileRenameOperations` se o client estava aberto) e o client abre normalmente. |
| CA-06 | Com `Debugger = rundll32 "C:\Program Files\Pengu Loader\core.dll", #6000` preexistente: `activate` sai com 20, o valor fica identico, e o uninstall tambem o deixa identico. |
| CA-07 | Chave IFEO com outro valor alem do nosso `Debugger`: o uninstall remove so `Debugger` e a chave continua com o outro valor. |
| CA-08 | `deactivate` nao abre UAC, apaga `active` e o proximo launch do client nao carrega o painel (boot.log registra ponteiro ausente ou nao registra nada, conforme spec 03). |
| CA-09 | Processo `draftsage.exe` iniciado pelo setup, pelo HKCU Run e apos update tem token nao elevado (`TokenElevation` = 0, conferido por script). |
| CA-10 | Segunda execucao de `draftsage.exe run` sai com 0 em menos de 2 s e nao cria segundo icone de tray. |
| CA-11 | Manifesto com um byte alterado: update recusado com codigo 30; setup com sha256 diferente: 31; setup assinado por outro publisher: 31. |
| CA-12 | Manifesto com `supported_cef_majors: [109]` e client com CEF 108: `active` e apagado antes do launch, o client abre sem painel, a tray mostra "CEF incompativel" e o daemon continua conectado a LCU. Mesmo resultado com `injector_kill_switch: true`. |
| CA-13 | `diag` sobre logs que contem senha do lockfile, `Authorization: Basic ...`, token do bridge e uma chave `sk-ant-...` sinteticos gera zip sem nenhuma dessas strings (busca binaria). |
| CA-14 | Update de 0.4.0 para 0.5.0 com client fechado: um prompt UAC, `versions\0.5.0` criado, `active` aponta para 0.5.0, `versions\0.4.0` mantido, daemon novo rodando nao elevado, `config.toml` preservado. |
| CA-15 | Tentativa de aplicar update com `LeagueClientUx.exe` aberto: `409 client_open` no bridge e nada e executado. |
| CA-16 | Watcher: com client fechado, CPU media do daemon < 1% em 10 min; com client abrindo, `ClientInfo` entregue em < 3 s apos o lockfile aparecer. |
| CA-17 | Modo Pengu com Pengu v1.1.6 instalado: o painel aparece em `<pasta do Pengu>\plugins\draftsage\index.js`; IFEO intocado; uninstall remove so essa pasta. |
| CA-18 | `signtool verify /pa /all` passa em todos os PE de `{app}` e no setup (quando houver certificado). |
| CA-19 | VM limpa sem VC++ redistribuivel: ativacao e injecao funcionam (sem erro do rundll32). |
| CA-20 | Uninstall com "manter config" desmarcado: `%LOCALAPPDATA%\draftsage` removido, entrada HKCU Run removida, segredo `draftsage` ausente do Credential Manager. |

---

## 10. Plano de implementacao

Estimativas para uma pessoa, em dias uteis. Ordem pensada para ter algo instalavel cedo.

| # | Tarefa | Entrega testavel | Est. |
|---|---|---|---|
| T-01 | Esqueleto `launcher/cli.py` com subcomandos vazios, codigos de saida, mutex | CA-10 | 0,5 |
| T-02 | Spike PyInstaller onedir com anthropic/httpx2/truststore/cryptography/pywin32, bootloader recompilado, `--self-test`; checar se truststore altera o `ssl` global | Relatorio no PR + teste de importacao no CI | 1,5 |
| T-03 | Spike tray: pystray 0.19.5 vs Win32 ctypes no onedir; decidir | Icone com menu e atualizacao de estado vinda do loop asyncio | 1 |
| T-04 | `client_watch` (RiotClientInstalls.json, psutil, lockfile, fallback cmdline, intervalo adaptativo) + versao do `libcef.dll` | Unitarios + CA-16 manual | 1,5 |
| T-05 | `activation/ifeo.py` e `pointer.py` (leitura, classificacao, ponteiro atomico) | Unitarios | 1 |
| T-06 | `activation/elevate.py` + `activate`/`deactivate`/`remove-boot`/`repair` | CA-04, CA-06, CA-08 no runner com exe ficticio | 1,5 |
| T-07 | `setup.iss` minimo: payload, boot em ProgramData, `[Code]` de remocao (ADR-04), `AppMutex`, `runasoriginaluser` | CA-01, CA-02, CA-03, CA-05, CA-07 | 1,5 |
| T-08 | Pagina de politica no setup e tela de boas-vindas no primeiro run | Revisao manual do texto | 1 |
| T-09 | `autostart.py` + toggle + `first_run.py` | CA-09 (Run) | 0,5 |
| T-10 | `uninstall-cleanup` (Run, ponteiro, plugin Pengu, LOCALAPPDATA opcional, keyring) e chamada pelo uninstaller | CA-20 | 1 |
| T-11 | `pengu_mode` (deteccao v1.1.6 pelo Debugger/pasta, v1.2 por `%LOCALAPPDATA%\.pengu`, copia do bundle) | CA-17 | 1 |
| T-12 | `system_api.py` + rotas no bridge (com a etapa 1) | Testes FastAPI TestClient | 1 |
| T-13 | Manifesto: schema, Ed25519, cache, anti-downgrade; `scripts/new-update-key.py` e `make-manifest.py` | CA-11 (parte manifesto) | 1,5 |
| T-14 | Download, sha256, Authenticode (mesmo publisher) | CA-11 completo | 1,5 |
| T-15 | Aplicacao do update (launch sem runas, `CheckForMutexes` no `InitializeSetup`, `--post-update`, ponteiro, limpeza de versoes) | CA-14, CA-15 | 2 |
| T-16 | Kill switch e CEF antes de cada sessao | CA-12 | 0,5 |
| T-17 | `diag` com redacao | CA-13 | 1 |
| T-18 | Tray completa (estados, toggles, acoes) | Checklist manual | 1 |
| T-19 | CI de release: uv, PyInstaller, CMake/MSVC `/MT`, build do painel, assinatura, ISCC, manifesto, upload | Release de teste num repositorio privado | 2 |
| T-20 | Rodada em VM limpa + maquina real com client + Defender/VirusTotal + envio ao portal da Microsoft | CA-05, CA-18, CA-19 e checklist | 1,5 |

Total estimado: cerca de 24 dias uteis. T-02 e T-03 podem mudar ADR-02; T-19 depende das etapas 2 e 3 terem build no CI.

---

## 11. Questoes em aberto

| ID | Questao |
|---|---|
| Q-01 | Certificado de assinatura para pessoa fisica no Brasil: SignPath Foundation aceita este projeto (criterios em signpath.org/terms e /apply ainda nao lidos por completo)? Senao, qual OV comercial e custo? Sem certificado, a distribuicao fica restrita a uso pessoal. |
| Q-02 | Projeto open source publico ou uso pessoal? Afeta assinatura, canal de update e a revisao da ADR-08. |
| Q-03 | Tray: pystray 0.19.5 (parado desde 2023-09) ou Win32 direto? Decisao no spike T-03. |
| Q-04 | PyInstaller 6.22.3 onedir ou Nuitka 4.4.4 standalone: medir falso positivo com binarios assinados (T-02, T-20). |
| Q-05 | Fechada em 00-visao-geral C-06: arquivo `runtime\injector-status.json`, exposto pelo daemon em `GET /v1/system`. |
| Q-06 | Uninstall multiusuario: aceitar sobras inertes de outras contas (ADR-09) ou varrer `C:\Users\*\AppData\Local\draftsage`? |
| Q-07 | O `Exec` do uninstaller com `ewWaitUntilTerminated` consegue rodar `uninstall-cleanup` como usuario original? A doc lida cobre `runasoriginaluser` so em `[Run]`; para o uninstaller pode ser preciso `ExecAsOriginalUser` (existencia no contexto de uninstall a verificar) ou fazer a limpeza por usuario em `[Code]` direto (HKCU e `{localappdata}` do usuario que rodou o uninstall, que pode ser o admin errado no over-the-shoulder). |
| Q-08 | Pasta de plugins do Pengu: v1.1.6 usa `<pasta do loader>\plugins` (ou a chave `plugins_dir` do arquivo `config`), conferido em `core/src/config.cc` e `loader/Main/Config.cs` do branch `rel116`; v1.2 usa `config::loader_dir()`, que prefere o diretorio de dados conhecido quando existe `config` nele e cai para a pasta do modulo. O valor exato de `known_data_dir()` (esperado `%LOCALAPPDATA%\.pengu`) e como localizar a pasta da v1.1.6 quando o IFEO estiver desligado (registro de desinstalacao?) ainda precisam ser confirmados. |
| Q-09 | Chave Ed25519: offline com assinatura manual do manifesto, ou secret de environment protegido no GitHub Actions? Procedimento de rotacao `k1` -> `k2`. |
| Q-10 | Contas KR: o aviso do setup basta, com o bloqueio na etapa 1? |
| Q-11 | URL estavel do canal beta: `releases/latest/download` ignora prereleases (comportamento do GitHub a verificar); alternativa e um release fixo `channel-beta` reescrito pelo CI. |
| Q-12 | Comportamento em conta padrao sem admin local (UAC pede credencial de outra conta): o `activate` funciona porque o ponteiro e por usuario, mas o `cmd /c` elevado roda como o admin; confirmar que nao grava nada no perfil errado. Tambem confirmar a interacao do HKCU Run com a chave `StartupApproved` das Configuracoes do Windows 11. |
| Q-13 | Idioma do setup: o Inno 7.1.1 traz `BrazilianPortuguese.isl` em `compiler:Languages`? (a verificar na instalacao). |
| Q-14 | `WinVerifyTrust` e a extracao do publisher: via pywin32 312 ou ctypes em `wintrust.dll`/`crypt32.dll`? Definir no T-14. |

---

## 12. Estado da implementacao (2026-12-22, versao 0.1.0)

Feito nesta fase (o resto do plano da secao 10 continua pendente):

- T-01/T-02: `daemon/draftsage.spec` (PyInstaller 6.22.3 onedir, versionado). Dois executaveis no mesmo `_internal\`: `draftsage.exe` (sem console; sem argumentos roda `run --idle`) e `draftsage-cli.exe` (com console). `config.default.toml`, `riotgames.pem`, migracoes SQL e `icon.ico` embutidos; `collect_submodules` de `draftsage`, `uvicorn` e `keyring.backends`; VERSIONINFO com ProductName `draftsage` e a versao do `pyproject.toml`. `draftsage-cli.exe self-test` confere imports (anthropic, mcp, keyring Windows, uvicorn ws) e arquivos embutidos. Medido nesta maquina: build 70 s, onedir 72 MB (cada exe tem 15 MB porque o PYZ vai embutido nos dois), setup 41,8 MB, self-test 4,5 s, `/v1/health` respondendo 1,8 a 2,5 s depois do fim do setup, 85 MB de working set com o client aberto (acima da meta de 80 MB da RNF-03, que e para client fechado; nao medido fechado).
- T-03 (Q-03 fechada): bandeja em Win32 puro via ctypes (`launcher/tray.py`), sem pystray nem Pillow.
- T-05/T-06 parcial: `launcher/activation.py` (`activate` com UAC por `reg.exe` so quando o IFEO nao existe, codigos 10, 11, 12, 13, 20; `deactivate` so apaga o ponteiro). `remove-boot`, `repair`, CEF e kill switch remotos: pendentes.
- T-07/T-08/T-09/T-10: `installer/setup.iss` e `installer/policy-pt-BR.txt`; `setup-user`, `autostart`, `uninstall-cleanup`, `pengu-install`/`pengu-uninstall` e `stop` no CLI.
- T-19 parcial: `.github/workflows/build.yml` instala o Inno 7.1.1 (SHA-256 e Authenticode conferidos), roda `scripts/build-installer.ps1` e poe `daemon\` e `installer\draftsage-<versao>-setup.exe` no zip enviado a SignPath (`.signpath/artifact-configuration.xml`).

Desvios desta spec, por pedido da fase e pelos termos da SignPath (`docs/pesquisa/signpath.md` secao 1.2):

- RF-03/ADR-05: o setup tem a tarefa "Ativar o injetor", que grava o IFEO com `reg.exe` (elevado pelo proprio setup) mesmo com Debugger de terceiros; o valor anterior vai para `HKLM\SOFTWARE\draftsage\IfeoBackup` e a desinstalacao o restaura se a DLL dele ainda existir (senao apaga o nosso valor). A tarefa "Usar o Pengu Loader" faz o inverso. O `activate` do CLI e da bandeja continua recusando Debugger de terceiros (codigo 20).
- Privacidade: `PRIVACY.md` e a pagina de informacoes do setup e a tarefa `sources` desliga todas as fontes de terceiros (`builds.sources.*`, `matchup.sources.*`; a distribuicao de rotas passou a respeitar `matchup.sources`).
- ADR-06: o daemon e iniciado pelo setup via `explorer.exe "{app}\daemon\draftsage.exe"`, o que garante token nao elevado mesmo com o setup iniciado ja elevado (conferido: `TokenElevation = 0`).
- Q-07 fechada: `ExecAsOriginalUser` nao existe na desinstalacao (doc do Inno 7.1.1). O `uninstall-cleanup` roda como o usuario do desinstalador; no UAC over-the-shoulder limpa o perfil errado (limitacao, ADR-09).
- Q-13 fechada: o Inno 7.1.1 traz `compiler:Languages\BrazilianPortuguese.isl`.
- DLL em uso (client aberto): o setup e o desinstalador movem o boot e o core para `{win}\Temp` e agendam a remocao no reinicio. Remocao agendada dentro de `{app}` ou `{commonappdata}\draftsage` faz o Inno recusar a proxima instalacao ate reiniciar (visto ao vivo), por isso nao se usa `restartreplace`/`uninsrestartdelete`. Logo depois de mover, uma copia volta para o caminho original (o `[Files]` a sobrescreve): setup que falha ou e cancelado antes do `[Files]` nao deixa o IFEO apontando para um boot ausente, o que impediria o client de abrir (revisao: reproduzido e corrigido, `scripts/test-installer-rollback.ps1`). `CloseApplications=no`: o setup nunca fecha o client.
- O `unins000.exe` nao e assinado (o setup e assinado depois de compilado; `SignedUninstaller` exige `SignTool` no ISCC). Os PE dentro do setup tambem saem sem assinatura ate existir um segundo signing request antes do ISCC.
