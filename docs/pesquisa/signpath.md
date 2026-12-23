# Assinatura de código gratuita pela SignPath Foundation (pesquisa de 2026-12-22)

Fontes consultadas nesta data: signpath.org (home, /terms, /apply, /projects e páginas de projetos), docs.signpath.io (/trusted-build-systems/github, /projects, /origin-verification, /artifact-configuration/examples), o repositório SignPath/github-action-submit-signing-request (via `gh`), o repositório PenguLoader/PenguLoader e PenguLoader/docs (via `gh`), além de um relato de terceiro (zenn.dev) usado só para informações que as fontes oficiais não publicam. Itens que não consegui verificar estão marcados como **não confirmado**.

Observação importante: a página https://signpath.org/terms está marcada como "Draft" ("The code of conduct is still in a draft version"). As regras podem mudar sem aviso.

---

## 1. Requisitos de elegibilidade

### 1.1 Condições para a assinatura gratuita do SignPath.io (qualquer projeto OSS)
Fonte: https://signpath.org/terms (seção "Conditions for free OSS SignPath.io subscriptions")

| Requisito | Texto resumido |
|---|---|
| Sem malware | O projeto não pode conter malware nem "potentially unwanted programs" (PUP). |
| Licença OSI | Todos os componentes com licença aprovada pela OSI, sem dual licensing comercial. |
| Sem código proprietário | Nenhum componente proprietário ou não open source (especialmente código publicado por mantenedor ou pessoa/organização afiliada). "System Libraries" (definição da GPL v3, seção 1) são permitidas. |
| Mantido | "The project must be actively maintained." |
| Já lançado | "The project must already be released in the form that should be signed." Ou seja, é preciso já existir release público (não assinado) no formato que se quer assinar. |
| Documentado | A funcionalidade deve estar descrita na página de download (ou na loja de apps). |

### 1.2 Condições extras para usar o certificado emitido pela SignPath Foundation
Fonte: https://signpath.org/terms (seção "Conditions for free SignPath Foundation certificates"). A Foundation é o publisher legal; violações podem pausar/encerrar a assinatura e revogar certificados inclusive retroativamente.

O que pode ser assinado:
- **Só projetos próprios**: o time que assina tem de desenvolver e manter o projeto, incluindo ser dono do repositório.
- **Só binários próprios**: "Your team must be the maintainers of all source code files and build scripts." Bibliotecas upstream devem ser assinadas pelos mantenedores delas; binários upstream não assinados (por exemplo DLLs) podem ser incluídos dentro de pacotes assinados.
- **Forks** (texto literal): "If you need to build your own modified version of upstream software, you may sign it with your project's certificate if the upstream project publishes signed builds", desde que: (a) "your project visibly uses a fork of the upstream project, e.g. using GitHub's fork feature"; (b) "the release branches you use for signing are based on upstream branches that are usually signed"; (c) "you fulfill all other obligations as required for your own project by this policy, e.g. code reviews for all changes of the upstream code base".
- A Foundation se reserva o direito de exigir no futuro que pacotes só contenham arquivos assinados e de exigir SBOM.
- **Sem hacking tools** (texto literal): "Software must not include features designed to identify or exploit security vulnerabilities or circumvent security measures of their execution environment." Ver seção 4.

Interação com o usuário final:
- **Privacidade e segurança**: software que coleta dados do usuário e transfere para sistemas não especificados pelo usuário deve (a) descrever isso numa política de privacidade, (b) exibir a política durante a instalação e (c) oferecer opções de instalação para desativar essas funções.
- **Anunciar mudanças no sistema**: "Software must not modify the user's system configuration without proper warnings."
- **Desinstalação**: se há instalação (instruções ou automatizada), tem de haver desinstalação.

Contribuidores:
- **MFA**: "All team members must use multi-factor authentication for both SignPath and source code repository access (e.g. GitHub)."
- **Papéis**: o time define **Authors** (podem alterar o código sem revisão adicional), **Reviewers** (revisam todas as mudanças de quem não é committer) e **Approvers** (aprovam cada signing request; devem ter a confiança de todo o time).

Site e repositório:
- **Code signing policy** publicada na home do projeto e nas páginas de download/release, usando literalmente o termo "Code signing policy", contendo:
  - a frase de que a assinatura gratuita é fornecida por SignPath.io com certificado da SignPath Foundation;
  - os papéis e seus membros (podem ser links para grupos de membros/owners);
  - uma política de privacidade, ou a declaração de que o programa não transfere informação para sistemas em rede salvo pedido do usuário; políticas de componentes de terceiros que afetem o usuário também devem ser mencionadas.
- Exemplo real de política mínima: https://pandoc.org/code-signing-policy.html (frase de crédito, "Committers and reviewers", "Approvers", frase de privacidade).

Configuração no SignPath:
- **Restrições de metadados** em todos os binários assinados: product name igual ao nome do projeto; product version igual em todos os arquivos de cada build; binários upstream não podem ser assinados pela sua assinatura.

Outras condições:
- **"Don't fight the system"**: binários construídos a partir do código-fonte de forma verificável; toda release precisa de aprovação manual.
- **Investigações**: o time deve colaborar quando houver denúncias.

Reputação (critério de aceitação):
- Fonte: https://signpath.org/terms (texto na parte explicativa): "we cannot sign binaries based on source code that nobody knows. For executable programs that may be downloaded and executed based on our signature, we require a certain verifiable reputation. (Not for developer libraries/components/packages though.)" A Foundation faz "initial verification of project reputation and control" (não repetida periodicamente).
- Não há número mínimo publicado (estrelas, downloads, idade do repositório): **não confirmado** em fonte oficial.
- Relato de terceiro (https://zenn.dev/shm_7ec/articles/signpath-oss-code-signing, publicado em 2026-02-16): a SignPath pediu "third-party external mentions" (reviews, artigos, discussões em fórum, mídia) porque informação legível só a partir do repositório não bastava; o pedido foi recusado por evidência fraca. O autor afirma que muitas estrelas no GitHub não bastam.

### 1.3 Requisitos técnicos impostos pela plataforma (edição "Open Source Code Signing")
- Trusted build system: "Open Source Code Signing (required)". Fonte: https://docs.signpath.io/projects
- Origin verification: "Open Source Code Signing (required)"; verifica URL do repositório (definida no projeto), branch (definida na signing policy), commit e URL do job de CI. Fonte: https://docs.signpath.io/origin-verification
- No GitHub: "All jobs of the GitHub workflow leading up to the signing request were executed on GitHub-hosted agents." Ou seja, nada de self-hosted runner. Fonte: https://docs.signpath.io/trusted-build-systems/github
- Malware scanning: "Not available for Open Source Code Signing." Fonte: https://docs.signpath.io/projects
- Repositório público: os termos exigem licença OSI e build verificável a partir do repositório público; a página https://signpath.org/terms não usa literalmente a frase "public repository" no trecho que li (**não confirmado** como cláusula textual, mas implícito em origin verification + OSS).

---

## 2. Processo passo a passo

1. **Preparar o repositório antes de aplicar** (seção 5): licença OSI, release público já existente, página de download descrevendo a funcionalidade, "Code signing policy" publicada, MFA para todo o time, workflow de build 100% em runners hospedados pelo GitHub.
2. **Formulário de inscrição**: https://signpath.org/apply (título da página: "Apply for a free SignPath.io subscription"). O formulário é um embed HubSpot (portal 145110231, form id bf62807d-bb72-4e45-9bde-1f3a53ba2472, região eu1) que não pude renderizar; **campos exatos não confirmados**. O relato de terceiro (zenn.dev, fev/2026) cita: URL do projeto/repositório, licença, URL de download/release e descrição do projeto. É razoável esperar também dados de contato. Não enviei nada.
3. **Prazo de aprovação**: não publicado oficialmente (**não confirmado**). No relato de terceiro: confirmação de recebimento em cerca de 10 dias, pedido de menções de terceiros cerca de 1 semana depois, decisão cerca de 1 mês depois (aprox. 1,5 mês no total, terminando em recusa).
4. **Depois da aprovação** (pelos docs, sem passo-a-passo oficial do onboarding da Foundation, então a ordem exata é **não confirmada**):
   - Acesso a uma organização no SignPath.io (o `organization-id` usado no CI vem dela). A Foundation aparece na página https://signpath.org/projects/<handle> (a do PenguLoader é https://signpath.org/projects/pengu-loader).
   - **Projeto** no SignPath com nome, slug (usado no CI) e **repository URL** (base da origin verification). Fonte: https://docs.signpath.io/projects
   - **Trusted build system** "GitHub.com" adicionado à organização e vinculado ao projeto; opcionalmente instalar a SignPath GitHub App. Fonte: https://docs.signpath.io/trusted-build-systems/github
   - **Artifact configuration** (XML) descrevendo o artefato e quais arquivos assinar; slug referenciado no CI. Fonte: https://docs.signpath.io/projects
   - **Signing policies**: tipicamente `test-signing` e `release-signing` (o PenguLoader usa exatamente esses slugs). Cada policy define submitters (o usuário de CI, cujo API token vira segredo), certificado, approvers e número de aprovações, "Verify origin" e "Allowed branch names" (por exemplo `main` ou `release/*`). Policies com trusted build system não aceitam usuários interativos como submitters. Fontes: https://docs.signpath.io/projects e https://docs.signpath.io/origin-verification
   - Configurar as restrições de metadados (product name e product version) exigidas pelos termos.
5. **Cada release**: o CI envia o signing request; um approver aprova manualmente no SignPath; o CI baixa o artefato assinado e publica.

---

## 3. Integração de CI

### 3.1 Versão atual da action
Verificado via `gh` em SignPath/github-action-submit-signing-request:
- Tags: `v3.3` (mais recente, commit f6fab66967157cd0cb21458b70a4dcf0d0c273eb, merge em 2026-12-17), `v3.2`, `v3.1`, `v3.0`, `v3`. A tag flutuante `v3` aponta para o mesmo commit da `v3.3`.
- Os docs usam `signpath/github-action-submit-signing-request@v3` e `actions/upload-artifact@v7`.
- `action.yml` (v3): runtime `node24`; inputs obrigatórios `api-token`, `organization-id`, `project-slug`, `signing-policy-slug`, `github-artifact-id`; opcionais `artifact-configuration-slug`, `github-token` (padrão `github.token`), `parameters`, `wait-for-completion` (padrão true), `output-artifact-directory`, `skip-decompress`, timeouts (600/600/300 s), `connector-url` (padrão no action.yml: `https://pipelineconnector.connectors.signpath.io/GitHubActions/GitHubCom`; os docs mostram `.../GitHub/GitHubCom`, só é preciso mexer em instância self-hosted).
- Outputs: `signing-request-id`, `signing-request-web-url`, `signed-artifact-download-url`.

### 3.2 Segredos e permissões
- `SIGNPATH_API_TOKEN`: token de API de um usuário (de CI) com permissão de submitter no projeto/policy. Fonte: https://docs.signpath.io/trusted-build-systems/github
- `organization-id`: não é secreto, mas o PenguLoader guarda como segredo `SIGNPATH_ORG_ID`.
- `GITHUB_TOKEN` padrão precisa de `actions: read` e `contents: read` (explicitar no workflow se o repo for privado sem a GitHub App; recomendável explicitar sempre).
- Limite: a avaliação de policies suporta até 3 re-runs; `disallow_reruns` pode bloquear re-runs.

### 3.3 Como o PenguLoader faz (verificado via `gh`)
- O workflow da branch `main` (`.github/workflows/build.yml`) hoje **não** tem passo de assinatura.
- Branch `release/v1.1.6` (usada para a release v1.1.6, publicada em 2024-12-02 com `pengu-loader-v1.1.6-setup.exe` e `pengu-loader-v1.1.6.zip`): `workflow_dispatch` com inputs `release` e `release-signing`; `runs-on: windows-latest`; build com MSBuild; upload de `bin/*.exe`, `bin/*.dll`, `bin/version`; depois dois signing requests com `signpath/github-action-submit-signing-request@v1`:
  - `project-slug: PenguLoader`, `signing-policy-slug: ${{ inputs.release && 'release' || 'test' }}-signing`, `artifact-configuration-slug: zipped-app`, saída em `bin`;
  - empacota em zip portátil e instalador Inno Setup, faz upload do instalador e assina com `artifact-configuration-slug: zipped-installer`;
  - segredos `SIGNPATH_API_TOKEN` e `SIGNPATH_ORG_ID`.
- Branch `test-signing` (último commit 2024-11-22): mesma action `@v1`, `signing-policy-slug: test-signing`, `artifact-configuration-slug: portable-app`, `parameters: Version: "${{ env.APP_VERSION }}"` (indicando que a artifact configuration deles tem um parâmetro `Version` para a restrição de product-version).
- O XML das artifact configurations do PenguLoader fica dentro do SignPath e não está no repositório: **não confirmado**.
- README do PenguLoader: "Free code signing on Windows provided by SignPath.io, certificate by SignPath Foundation". Não encontrei no repositório nem no site de docs um documento intitulado "Code signing policy" com papéis (busquei "code signing" e "signing policy" na org); existe https://github.com/PenguLoader/docs/blob/main/docs/policy.md ("Usage Policy", com seção de privacidade) e o texto de crédito em `Download.vue`. Ou seja, o precedente não serve de modelo para essa exigência; siga os termos atuais.

### 3.4 Exemplo de workflow para o nosso caso (baseado nos docs v3)

```yaml
name: release
on:
  workflow_dispatch:
  push:
    tags: ['v*']

permissions:
  contents: read
  actions: read

jobs:
  build-sign:
    runs-on: windows-latest   # obrigatório: runner hospedado pelo GitHub
    steps:
      - uses: actions/checkout@v4
      # ... build do core (MSBuild), do daemon e do plugin ...

      - name: upload unsigned
        id: upload-unsigned
        uses: actions/upload-artifact@v7
        with:
          name: draftsage-unsigned
          path: |
            bin/*.exe
            bin/*.dll

      - name: sign
        uses: signpath/github-action-submit-signing-request@v3
        with:
          api-token: '${{ secrets.SIGNPATH_API_TOKEN }}'
          organization-id: '${{ secrets.SIGNPATH_ORG_ID }}'
          project-slug: '<slug do projeto>'
          signing-policy-slug: 'release-signing'
          artifact-configuration-slug: 'zipped-app'
          github-artifact-id: '${{ steps.upload-unsigned.outputs.artifact-id }}'
          wait-for-completion: true
          output-artifact-directory: 'bin-signed'
          parameters: |
            version: "${{ github.ref_name }}"
```

Os slugs entre `< >` só existem depois da aprovação. A versão `actions/checkout@v4` é a que o PenguLoader usa; não verifiquei a mais recente.

### 3.5 Artifact configuration para DLLs/EXEs (PE) dentro do zip
Como `actions/upload-artifact` gera um ZIP por padrão, a raiz da artifact configuration precisa ser `<zip-file>` (fonte: https://docs.signpath.io/trusted-build-systems/github). Montado a partir dos exemplos oficiais de https://docs.signpath.io/artifact-configuration/examples (namespace, `zip-file`, `pe-file-set`, `include`, `for-each`, `authenticode-sign`, `product-name`, `product-version`, parâmetros):

```xml
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <parameters>
    <parameter name="version" required="true" />
  </parameters>
  <zip-file>
    <pe-file-set product-name="draftsage" product-version="${version}">
      <include path="*.exe" min-matches="1" max-matches="unbounded" />
      <include path="*.dll" min-matches="1" max-matches="unbounded" />
      <for-each>
        <authenticode-sign />
      </for-each>
    </pe-file-set>
  </zip-file>
</artifact-configuration>
```

Pontos a validar no SignPath (**não confirmado** que o XML acima passa sem ajustes): uso de `*.dll` sem prefixo (os exemplos oficiais usam padrões como `MyApp.*.resources.dll`); o formato exato de `product-version` frente ao VERSIONINFO real; e que todos os PE incluídos tenham ProductName = nome do projeto (DLLs de terceiros, como `python3xx.dll`, não podem entrar no `pe-file-set`: ficam no zip sem assinatura nossa). Arquivos JS do plugin não são PE e não precisam de Authenticode.

---

## 4. Restrições que afetam o nosso caso (injetor de DLL no client do LoL, fork do core do PenguLoader MIT, daemon Python, plugin JS)

### 4.1 O que a política diz literalmente
- Não há, em https://signpath.org/terms, cláusula que proíba explicitamente "injeção de código em outros processos", "game mods" ou "software que viola ToS de terceiros". Busquei esses temas na página e não encontrei texto sobre ToS de terceiros (**não há cláusula; ausência confirmada só na versão draft lida em 2026-12-22**).
- A cláusula relevante é "No hacking tools": proíbe recursos "designed to identify or exploit security vulnerabilities or circumvent security measures of their execution environment". Um injetor que só carrega JS/CSS na UI do `LeagueClientUx.exe` não é, pela letra, ferramenta para explorar vulnerabilidade. O risco aparece se o projeto contornar proteções (anti-tamper, anti-cheat, Vanguard, verificação de integridade do client) ou se tiver recursos de automação/vantagem que um revisor leia como "circumvent security measures".
- "No malware / PUP": injetores de DLL são frequentemente classificados por antivírus como HackTool/PUP. A SignPath não oferece scan de malware na edição OSS, mas a Foundation pode revogar se houver denúncia (https://signpath.org/terms, seção de consequências). Avaliação de risco minha, não citada pela SignPath.
- "Announce system changes": se o injetor ativar via alteração de registro do Windows (por exemplo chaves de Image File Execution Options) ou outra mudança persistente, é preciso aviso explícito e desinstalação. Não verifiquei qual mecanismo o core do PenguLoader usa hoje (**não confirmado**).
- Privacidade: um daemon "agent" que envie dados (por exemplo para uma API de LLM ou servidor nosso) cai em "collects user data and transfers it to systems not specified by the user": exige política de privacidade exibida na instalação e opção para desativar. Se o endpoint for configurado pelo próprio usuário (chave/URL dele), o texto "not specified by the user" sugere que não se aplica, mas isso é interpretação.

### 4.2 Precedentes (verificados na lista https://signpath.org/projects)
- **Pengu Loader**: https://signpath.org/projects/pengu-loader ("Pengu Loader is a powerful plugin loader tailored for the League of Legends Client ... load JavaScript plugins directly into the Client"), licença MIT, repositório github.com/PenguLoader/PenguLoader. É precedente direto para "carregar código na UI do client do LoL".
- **hh-lol-prophet**: https://signpath.org/projects/hh-lol-prophet, descrito como análise e "automatic acceptance of matches and automatic ban pick, based on the LOL client API". Precedente de ferramenta para o client do LoL com automação, algo que a própria Usage Policy do PenguLoader diz que pode gerar ban pela Riot. Indica que a Foundation não recusa com base em ToS da Riot.
- Outros projetos aceitos que modificam processos de terceiros: Millennium (modding do client da Steam), Spicetify (client do Spotify), asdf-overlay ("hooking rendering backends" em jogos), OptiScaler ("intercepting and redirecting upscaler API calls" em jogos), Genshin FPS Unlocker.
- Limite do precedente: a aceitação é por projeto, com verificação inicial de "reputation and control". O PenguLoader foi aceito com a reputação dele; um fork novo não herda essa aprovação. Nada nos termos diz que precedentes vinculam decisões futuras.

### 4.3 Ser fork do core do PenguLoader
- Se o repositório for um fork visível no GitHub, valem as regras de fork: o upstream precisa publicar builds assinados (o PenguLoader publicou a v1.1.6 assinada; as pre-releases de 2026 não verifiquei se são assinadas, **não confirmado**), as branches de release devem se basear em branches upstream normalmente assinadas, e todas as mudanças do upstream precisam de revisão. Fonte: https://signpath.org/terms
- Se o código do core for incorporado num repositório próprio (sem fork GitHub), vale "Your team must be the maintainers of all source code files and build scripts": a interpretação de que código MIT copiado e mantido por nós conta como nosso é plausível, mas **não confirmada**. A forma mais segura é deixar a origem visível (fork ou atribuição clara) e declarar isso na inscrição.
- Binários do PenguLoader prontos (DLL/EXE baixados do upstream) não podem ser assinados pela nossa assinatura; só o que nosso CI compila do fonte.

### 4.4 Daemon Python e plugin JS
- Daemon empacotado como EXE (por exemplo PyInstaller): o EXE gerado no nosso CI pode ser assinado, mas precisa de VERSIONINFO com ProductName igual ao nome do projeto e versão consistente. DLLs do Python/terceiros entram sem assinatura nossa. Componente proprietário em dependência é vedado (licenças OSI em todos os componentes).
- Plugin JS: não é PE, fica fora do Authenticode; entra no zip como arquivo comum.

### 4.5 Reputação: o maior obstáculo prático
Um projeto novo sem menções externas tem chance alta de recusa ou de pedido de evidências (relato de terceiro, zenn.dev). Recomenda-se ter releases públicos, usuários e menções de terceiros antes de aplicar.

---

## 5. O que o usuário precisa fazer pessoalmente vs. o que dá para preparar no repositório

### Somente o usuário (decisões e ações pessoais)
- Decidir se o projeto será um fork GitHub visível do PenguLoader ou repositório próprio com atribuição, e manter a licença MIT/OSI em todos os componentes.
- Decidir quem são Authors, Reviewers e Approvers (pode ser só ele no início, mas os papéis precisam estar publicados) e ativar MFA no GitHub de todos os membros e, depois, no SignPath.
- Decidir a política de privacidade do daemon (que dados saem da máquina, para onde) e o comportamento de mudanças no sistema.
- Publicar pelo menos um release público (não assinado) no formato que será assinado.
- Juntar evidências de reputação (posts, artigos, discussões em fórum/Reddit/Discord, vídeos) que não sejam do próprio autor.
- Preencher e enviar o formulário em https://signpath.org/apply e responder às perguntas da Foundation por e-mail.
- Após aprovação: entrar na organização SignPath, criar/aceitar o projeto, gerar o API token do usuário de CI e cadastrar os segredos `SIGNPATH_API_TOKEN` e `SIGNPATH_ORG_ID` no GitHub, instalar a SignPath GitHub App se desejar, configurar signing policies, approvers e branches permitidas.
- Aprovar manualmente cada signing request de release.

### Pode ser preparado no repositório
- `LICENSE` (MIT) e verificação de licenças das dependências (sem componentes proprietários).
- Documento "Code signing policy" (README e página de releases) com a frase de crédito, papéis com links e frase/política de privacidade; seguir o modelo de https://pandoc.org/code-signing-policy.html.
- Página de download descrevendo a funcionalidade, avisos sobre mudanças no sistema e instruções/rotina de desinstalação.
- VERSIONINFO com ProductName = nome do projeto e ProductVersion igual em todos os EXE/DLL do build (core em C++, daemon empacotado).
- Workflow GitHub Actions só com runners hospedados, upload com `actions/upload-artifact`, passo de assinatura com `signpath/github-action-submit-signing-request@v3` (inicialmente desativado ou condicionado à existência do segredo), permissões `actions: read` e `contents: read`.
- Rascunho do XML de artifact configuration (seção 3.5) para colar no SignPath depois.
- Proteção de branch/rulesets no GitHub (revisão obrigatória por PR, inclusive para workflows e scripts de build), o que também atende as "github-scm-policies" opcionais.
- Garantir que o core não contorna proteções do client nem do anti-cheat, e documentar isso (como faz https://github.com/PenguLoader/docs/blob/main/docs/policy.md).
