# Avisos de terceiros

O draftsage e distribuido sob a GPL-3.0-only (arquivo `LICENSE`). Ele inclui ou usa
componentes de terceiros, listados abaixo com a licenca de cada um. Todas as licencas
foram conferidas em 2026-12-22 a partir dos metadados instalados (`importlib.metadata`
para Python, `package.json` em `node_modules` para npm) e dos arquivos de licenca
vendorizados.

Resumo da compatibilidade: nenhum componente listado tem licenca incompativel com a
GPL-3.0. MIT, MIT-0, BSD-2-Clause, BSD-3-Clause, ISC, Apache-2.0, PSF-2.0 e MPL-2.0 podem
ser combinados com codigo GPL-3.0. Nenhum componente e proprietario. Pontos de atencao
estao na ultima secao.

## 1. Codigo vendorizado ou derivado (entra nos binarios)

| Componente | Onde | Licenca | Observacao |
|---|---|---|---|
| PenguLoader (core) | `injector/boot`, `injector/core`, `injector/common/scheme_path.*` | MIT, Copyright (c) 2024 Pengu Loader | Fork enxuto do commit 960219f. Os arquivos derivados mantem o aviso original no cabecalho. https://github.com/PenguLoader/PenguLoader |
| PenguLoader (preload de plugins) | `injector/core/preload/preload.js`, `injector/common/plugins.*` | MIT, Copyright (c) 2024 Pengu Loader | Camada de compatibilidade da spec 06 copiada da tag v1.1.6 (commit 4d641f5): `rcp`, `socket`, loader, load-hooks e funcoes de `plugins/src/preload/`, e os modulos sinteticos e regras de resolucao de `core/src/browser/assets.cc`. |
| CEF headers (C API) | `injector/cef/include` | BSD-3-Clause, Copyright (c) Marshall A. Greenblatt | So headers (CEF 108, branch 5359), copiados de https://github.com/PenguLoader/cef-headers (o repositorio nao tem arquivo de licenca proprio; vale a licenca no cabecalho de cada header). Nao ha link com libcef. |
| MinHook 1.3.4 | `injector/vendor/minhook` | BSD-2-Clause, Copyright (C) 2009-2017 Tsuda Kageyu; HDE: Copyright (c) 2008-2009 Vyacheslav Patkov | https://github.com/TsudaKageyu/minhook |
| riotgames.pem | `daemon/src/draftsage/lcu/riotgames.pem` | Copiado de Leastrio/Shaco (MIT, Copyright (c) 2022 Leastrio) | Certificado publico da CA local da LCU, o mesmo publicado pela Riot em https://static.developer.riotgames.com/docs/lol/riotgames.pem. Ver `riotgames.pem.NOTICE`. |

Os textos completos das licencas de PenguLoader e MinHook estao em
`injector/THIRD_PARTY_NOTICES.md` e `injector/vendor/minhook/LICENSE.txt`; o da PenguLoader
tambem em `injector/cef/PENGU-LICENSE.txt`. O texto BSD do CEF esta no topo de cada header.

Licenca MIT do Shaco (origem do `riotgames.pem`):

```
MIT License

Copyright (c) 2022 Leastrio

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 2. Daemon (Python), dependencias de execucao

Versoes travadas em `daemon/uv.lock`. Estas entram no pacote do daemon (wheel hoje,
binario PyInstaller quando existir). Os textos de licenca vem dentro de cada pacote
(`*.dist-info/licenses`).

| Pacote | Versao | Licenca |
|---|---|---|
| aiolimiter | 1.3.0 | MIT |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anthropic | 2.24.0 | Apache-2.0 |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| cffi | 2.1.1 | MIT-0 |
| click | 8.5.1 | BSD-3-Clause |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| docstring-parser | 0.18.0 | MIT |
| fastapi | 0.168.4 | MIT |
| h11 | 0.16.0 | MIT |
| httpcore2 | 2.18.1 | BSD-3-Clause |
| httpx2 | 2.18.1 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| jaraco.classes | 3.4.0 | MIT |
| jaraco.context | 6.1.2 | MIT |
| jaraco.functools | 4.6.0 | MIT |
| jiter | 0.21.0 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| keyring | 25.7.0 | MIT |
| mcp | 2.4.0 | MIT |
| mcp-types | 2.4.0 | MIT |
| more-itertools | 11.2.1 | MIT |
| opentelemetry-api | 1.46.2 | Apache-2.0 |
| platformdirs | 4.16.0 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pydantic-settings | 2.16.4 | MIT |
| PyJWT | 2.15.1 | MIT |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| python-multipart | 0.0.37 | Apache-2.0 |
| pywin32 | 312 | PSF-2.0 (metadado "PSF") |
| pywin32-ctypes | 0.2.3 | BSD-3-Clause |
| referencing | 0.37.0 | MIT |
| rpds-py | 2026.9.1 | MIT |
| sniffio | 1.3.1 | MIT OR Apache-2.0 |
| sse-starlette | 4.0.1 | BSD-3-Clause |
| starlette | 1.11.2 | BSD-3-Clause |
| structlog | 26.1.0 | MIT OR Apache-2.0 |
| tenacity | 9.2.1 | Apache-2.0 |
| tomli-w | 1.2.0 | MIT |
| truststore | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| uvicorn | 0.58.0 | BSD-3-Clause |
| websockets | 17.4 | BSD-3-Clause |
| wsproto | 1.3.2 | MIT |

O interpretador Python 3.13 (PSF-2.0) e o OpenSSL que ele traz (Apache-2.0) entram no
binario do daemon quando ele for empacotado.

Ferramentas de desenvolvimento (nao distribuidas): mypy, ruff, pytest, pytest-asyncio,
pytest-cov, pytest-timeout, respx2, asgi-lifespan (MIT, Apache-2.0 ou BSD-3-Clause),
coverage (Apache-2.0), pathspec (MPL-2.0), pyinstaller (GPL-2.0-or-later com excecao para o
bootloader; a excecao permite distribuir o binario gerado sob qualquer licenca) e
pyinstaller-hooks-contrib (GPL-2.0-or-later e Apache-2.0).

## 3. Painel (npm)

Dependencias de execucao, embutidas em `painel/dist/index.js` pelo Vite:

| Pacote | Versao | Licenca |
|---|---|---|
| preact | 11.3.0 | MIT |
| @preact/signals | 2.12.0 | MIT |
| @preact/signals-core | 1.15.0 | MIT |
| valibot | 1.6.0 | MIT |

Ferramentas de desenvolvimento (nao distribuidas, versoes em `painel/package-lock.json`):
108 pacotes no lockfile, sendo 68 MIT, 25 Apache-2.0 (TypeScript e binarios por plataforma), 12 MPL-2.0
(lightningcss, usado pelo Vite), 1 BSD-2-Clause (entities), 1 BSD-3-Clause (source-map-js)
e 1 ISC (picocolors).

## 4. Servicos e marcas

- League of Legends, Riot Games e as marcas associadas pertencem a Riot Games, Inc. O
  draftsage nao e endossado pela Riot Games (ver o aviso no `README.md`).
- Dados de build e estatisticas vem, em tempo de execucao, de Lolalytics, OP.GG,
  Mobalytics, Meraki Analytics, Data Dragon e CommunityDragon. Nenhum dado desses servicos
  e distribuido junto com o draftsage; o cache fica so na maquina do usuario. O que cada
  requisicao envia esta em `PRIVACY.md`.

## 5. Pontos de atencao (nao sao incompatibilidades)

- `riotgames.pem` e um certificado publico da Riot. A licenca MIT do Shaco cobre a copia
  feita por aquele projeto; o certificado em si e um dado publicado pela propria Riot para
  desenvolvedores. Nao ha restricao conhecida, mas o arquivo nao e de autoria do draftsage.
- Apache-2.0 e compativel com GPL-3.0, mas nao com GPL-2.0. Por isso o projeto nao deve
  ser relicenciado para "GPL-2.0-only".
- PyInstaller, quando for usado para gerar o `draftsage.exe`, distribui o bootloader dele
  dentro do binario. A excecao da licenca do PyInstaller permite isso; o aviso dele deve
  ir junto no pacote.
- A SignPath Foundation exige licenca OSI em todos os componentes. Todas as licencas acima
  sao aprovadas pela OSI (PSF-2.0 inclusive).
