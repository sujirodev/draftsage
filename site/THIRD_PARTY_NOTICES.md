# Avisos de terceiros do site

O site (`site/`) e licenciado como o resto do projeto (GPL-3.0-only). As fontes abaixo sao de terceiros e vem com a licenca propria (SIL Open Font License 1.1). Os textos completos estao em `site/licenses/`.

## Fontes (hospedadas no proprio site, sem CDN)

| Fonte | Uso | Origem | Licenca | Texto |
|---|---|---|---|---|
| Geist | texto e titulos | `@fontsource-variable/geist` 5.3.1 (woff2 variavel, subsets) a partir de <https://github.com/vercel/geist-font> | SIL OFL 1.1, Copyright The Geist Project Authors | `licenses/OFL-Geist.txt` |
| JetBrains Mono | numeros, IDs e codigo | `@fontsource-variable/jetbrains-mono` 5.3.1 (woff2 variavel, subsets) a partir de <https://github.com/JetBrains/JetBrainsMono> | SIL OFL 1.1, Copyright The JetBrains Mono Project Authors | `licenses/OFL-JetBrainsMono.txt` |

Os arquivos `src/fonts/og/Geist-Regular.ttf` e `src/fonts/og/Geist-SemiBold.ttf` sao copias sem modificacao dos TTF oficiais de <https://github.com/vercel/geist-font> (pasta `fonts/Geist/ttf`). Eles servem so para desenhar as imagens Open Graph em tempo de build (o `astro-og-canvas` precisa de TTF/OTF e carrega por arquivo local; por padrao ele baixaria as fontes de uma API na rede, o que o build nao faz).

As fontes sao distribuidas sem modificacao e nao sao vendidas isoladamente, conforme a OFL 1.1. O nome reservado de cada fonte nao e usado para nenhuma versao modificada.

## Dependencias de build

Astro, Starlight, `astro-og-canvas` e `@lhci/cli` (MIT/Apache-2.0, conforme cada pacote) so rodam no build e na CI; nao ha script de terceiros no site publicado alem do que o Starlight inclui (busca Pagefind, alternancia de tema).

## Marcas

DraftSage nao e endossado pela Riot Games. O site nao usa logos, splash arts, fontes ou icones da Riot. O favicon e um monograma proprio.
