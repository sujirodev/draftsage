# Publicacao e inscricao na SignPath Foundation

Checklist do que so o mantenedor pode fazer. Base: `docs/pesquisa/signpath.md` (termos
lidos em 2026-12-22; a pagina de termos da SignPath esta marcada como "Draft").

O que ja esta pronto no repositorio:

- `LICENSE` (texto oficial da GPL-3.0, baixado de gnu.org) e cabecalho
  `SPDX-License-Identifier: GPL-3.0-only` nos fontes proprios.
- `THIRD_PARTY_NOTICES.md` com todas as dependencias e licencas conferidas.
- `CODE_SIGNING_POLICY.md` com a frase de credito, papeis (placeholders), aprovacao manual
  e MFA.
- `PRIVACY.md` com o que sai da maquina; links no `README.md`, que tambem tem o aviso legal
  da Riot.
- VERSIONINFO das DLLs com `ProductName = draftsage` e `ProductVersion = FileVersion =`
  conteudo de `injector/VERSION`.
- `.github/workflows/ci.yml` (testes, sem segredos), `.github/workflows/release.yml`
  (runners `windows-2025` hospedados pelo GitHub; assina em duas etapas e cria o Release como
  rascunho) e `.signpath/draftsage-binaries.xml` e `.signpath/draftsage-setup.xml`.

## 1. Repositorio

- [ ] Ativar MFA na conta do GitHub (obrigatorio para todo o time).
- [ ] Criar o repositorio publico `draftsage` (sem README/LICENSE gerados pelo GitHub, para
      nao conflitar).
- [ ] Preencher os placeholders `<PREENCHER: ...>` em `CODE_SIGNING_POLICY.md` com o
      usuario real do GitHub (Authors, Reviewers, Approvers) e commitar.
- [ ] Conferir o texto do `README.md` antes do primeiro push (descricao, riscos, aviso da
      Riot) e decidir se mantem `GPL-3.0-only` ou troca para `GPL-3.0-or-later` (basta
      trocar o identificador SPDX nos cabecalhos, no `pyproject.toml` e no
      `package.json`).
- [ ] `git remote add origin ...` e `git push -u origin main`.
- [ ] Em Settings: ativar a protecao da `main` (bloquear force push e delecao; exigir PR
      para contribuicoes externas) e exigir aprovacao para workflows de forks.
- [ ] Conferir que o primeiro run do `ci` passou. Um `workflow_dispatch` do `release` serve de
      dry-run: sem `SIGNPATH_PROJECT_SLUG`, os jobs `assinar-binarios` e `assinar-setup`
      aparecem como pulados e nada e publicado.

## 2. Release publico (exigido antes de aplicar)

A SignPath so aceita projeto "already released in the form that should be signed".

- [ ] Hoje o pacote e um zip com as DLLs do injetor, o painel e o wheel do daemon. Decidir
      se o primeiro release sera esse zip ou se espera o instalador (spec 04) e o
      `draftsage.exe` do PyInstaller. O formato do release deve ser o mesmo que sera
      assinado depois.
- [ ] Antes de publicar qualquer binario que mexa no IFEO para usuario final: aviso
      explicito da mudanca no registro e desinstalacao que desfaz tudo (termos da
      SignPath: "Announce system changes" e "Uninstallation").
- [ ] Criar a tag `vX.Y.Z` igual a `injector/VERSION` (o CI recusa tag diferente).
- [ ] Criar o GitHub Release com o artefato do CI, descrevendo a funcionalidade e com
      links para `CODE_SIGNING_POLICY.md` e `PRIVACY.md` (a pagina de download precisa
      mostrar a "Code signing policy").

## 3. Reputacao e mencoes externas

A Foundation exige reputacao verificavel; um relato de terceiro (fev/2026) diz que pediram
mencoes externas e recusaram por evidencia fraca.

- [ ] Juntar mencoes que nao sejam do proprio autor: posts no Reddit (r/leagueoflegends,
      r/summonerschool), foruns, Discord de comunidade, videos, artigos.
- [ ] Ter usuarios reais e issues/discussoes publicas no repositorio.
- [ ] Guardar os links para colar no formulario ou responder por e-mail.

## 4. Formulario

- [ ] Preencher https://signpath.org/apply (campos exatos nao confirmados; espere URL do
      repositorio, licenca, URL de release/download, descricao e contato).
- [ ] Na descricao, deixar claro: injetor carrega so a UI do painel no `LeagueClientUx.exe`,
      nao toca no jogo nem no Vanguard; codigo derivado do PenguLoader (MIT, projeto ja
      assinado pela Foundation) mantido neste repositorio com atribuicao; sem telemetria.
- [ ] Responder os e-mails da Foundation (prazo nao publicado; relato de ~1,5 mes).

## 5. Depois da aprovacao

- [ ] Entrar na organizacao do SignPath com MFA.
- [ ] No projeto: conferir a repository URL; criar as duas artifact configurations colando
      `.signpath/draftsage-binaries.xml` (slug `draftsage-binaries`) e
      `.signpath/draftsage-setup.xml` (slug `draftsage-setup`). Os slugs estao fixos em
      `.github/workflows/release.yml`.
- [ ] Signing policies `test-signing` e `release-signing`: submitter = usuario de CI,
      "Verify origin" ligado, branches permitidas `main` e tags `v*` (conferir como o
      SignPath trata tags), approvers = voce, aprovacao manual na `release-signing`.
- [ ] Restricoes de metadados: product name `draftsage` e product version igual em todos
      os arquivos.
- [ ] Gerar o API token do usuario de CI.
- [ ] No GitHub (Settings > Secrets and variables > Actions):
  - segredo `SIGNPATH_API_TOKEN`;
  - variavel `SIGNPATH_ORGANIZATION_ID`;
  - variavel `SIGNPATH_PROJECT_SLUG` (e esta que liga os jobs de assinatura);
  - environment `release` (Settings > Environments) com revisor obrigatorio: os dois jobs de
    assinatura usam ele; o segredo pode ficar no environment.
- [ ] Rodar o `release` manualmente (workflow_dispatch) para testar o fluxo de assinatura sem
      criar Release. O workflow usa so a policy `release-signing`; se quiser testar antes
      com `test-signing`, troque `signing-policy-slug` no `release.yml` em um commit de teste.
- [ ] Validar que o XML passou sem ajustes (pontos nao confirmados: formato aceito em
      `product-version`/`file-version` frente ao VERSIONINFO `0.1.0`, e o `min-matches="0"`
      do `daemon/draftsage.exe`).

## 6. Cada release

- [ ] Atualizar a versao em `injector/VERSION`, `daemon/pyproject.toml` (e
      `daemon/src/draftsage/__init__.py`) e `painel/package.json` (o CI recusa versoes
      diferentes).
- [ ] Atualizar tambem `__version__` em `daemon/src/draftsage/__init__.py` e `CLIENT_VERSION`
      em `painel/src/bridge/client.ts` (`scripts/check-version.ps1` confere os cinco).
- [ ] Criar a tag `vX.Y.Z`; o `release` envia dois signing requests com `release-signing`
      (primeiro os executaveis, depois o setup).
- [ ] Aprovar o environment `release` no GitHub e cada signing request no SignPath, conferindo
      commit e run.
- [ ] O `release` cria o GitHub Release como rascunho (setup, zip portatil e `SHA256SUMS`,
      com atestacao). Conferir os arquivos e publicar. Sem assinatura, ele sai como
      prerelease com aviso de binarios nao assinados.
