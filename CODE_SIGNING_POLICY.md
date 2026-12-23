# Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

> Estado atual: a inscricao na SignPath Foundation ainda nao foi aprovada. Ate la, os
> releases do draftsage sao publicados **sem assinatura**. Esta politica vale a partir do
> primeiro release assinado.

## O que e assinado

So os binarios PE compilados pelo nosso CI no GitHub Actions (runners hospedados pelo
GitHub), a partir deste repositorio:

- `draftsage-boot.dll` e `draftsage-core.dll` (injetor, `injector/`);
- `draftsage.exe` (daemon), `draftsage-cli.exe` e o setup `draftsage-<versao>-setup.exe`: o
  CI ja empacota o daemon com PyInstaller e compila o setup com Inno Setup
  (`scripts/build-installer.ps1`, chamado em `.github/workflows/release.yml`). A lista segue
  `.signpath/draftsage-binaries.xml` (DLLs e executaveis) e `.signpath/draftsage-setup.xml`
  (o setup). A assinatura e em duas etapas: primeiro os executaveis, depois o setup compilado
  com eles. Hoje nenhum desses arquivos e assinado.

Todos tem no VERSIONINFO `ProductName = draftsage` e a mesma `ProductVersion` dentro de um
build. Binarios de terceiros (por exemplo DLLs do Python) entram no pacote sem a nossa
assinatura. Arquivos JavaScript do painel nao sao PE e nao recebem Authenticode.

O codigo derivado do PenguLoader (MIT) esta incorporado e mantido neste repositorio, com
atribuicao em `THIRD_PARTY_NOTICES.md`. Nenhum binario pronto do PenguLoader e assinado
por nos.

## Papeis


| Papel | Quem | Responsabilidade |
|---|---|---|
| Authors (committers) | [sujirodev](https://github.com/sujirodev) | Podem alterar o codigo sem revisao adicional. |
| Reviewers | [sujirodev](https://github.com/sujirodev) | Revisam toda mudanca enviada por quem nao e committer (pull requests de terceiros), incluindo workflows e scripts de build. |
| Approvers | [sujirodev](https://github.com/sujirodev) | Aprovam manualmente cada signing request no SignPath. |

Se a equipe crescer, esta tabela passa a apontar para o time/grupo do GitHub
correspondente.

## Regras

1. **Aprovacao manual:** todo signing request de release e aprovado manualmente por um
   Approver no SignPath. Nao ha aprovacao automatica de release.
2. **Origem verificavel:** o signing request sai do workflow `.github/workflows/release.yml`,
   so com runners hospedados pelo GitHub, a partir de uma tag `v*` criada na branch `main`.
   As artifact configurations usadas estao em `.signpath/draftsage-binaries.xml` e
   `.signpath/draftsage-setup.xml`.
3. **Revisao:** mudancas de quem nao e committer entram por pull request e so com revisao
   de um Reviewer. A branch `main` deve ter protecao contra push forcado e exigir PR
   para contribuicoes externas.
4. **MFA:** todos os membros da equipe usam autenticacao multifator no GitHub e no
   SignPath.
5. **Sem recursos proibidos:** o draftsage nao contem malware, nao identifica nem explora
   vulnerabilidades e nao contorna medidas de seguranca do ambiente (anti-cheat, Vanguard,
   verificacao de integridade do client). O injetor so carrega a interface do painel na UI
   do client (`LeagueClientUx.exe`) e nao toca no processo do jogo.
6. **Mudancas no sistema:** a ativacao do injetor altera o registro do Windows (Image File
   Execution Options de `LeagueClientUx.exe`). A ativacao acontece por tres caminhos: o
   instalador (tarefa "Ativar o injetor", marcada por padrao, depois do aviso de riscos e
   mudancas no sistema), o item "Injetor ligado" da bandeja e do `draftsage-cli.exe
   activate` (`daemon/src/draftsage/launcher/activation.py`), e os scripts de desenvolvedor
   `scripts/injector-activate.ps1` e `scripts/injector-deactivate.ps1` (README, secao
   "Injetor"). A desinstalacao e o `scripts/injector-deactivate.ps1` removem o valor
   `Debugger` do IFEO, e so se ele for o nosso. Desmarcar "Injetor ligado" e rodar
   `draftsage-cli.exe deactivate` apenas apagam o ponteiro de runtime, e o IFEO continua
   gravado.

## Privacidade

O draftsage nao tem telemetria. Ele so envia dados para servicos externos para buscar
builds e estatisticas publicas (Lolalytics, OP.GG, Mobalytics, Meraki Analytics, Data
Dragon, CommunityDragon) e, somente se o usuario ligar o Advisor, para a Anthropic (com a
propria chave de API do usuario ou pelo Claude Code dele). Detalhes de cada requisicao em [PRIVACY.md](PRIVACY.md).
