import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

// A conta do GitHub ainda nao foi decidida: site e base vem do ambiente.
const site = process.env.SITE_URL || 'https://sujirodev.github.io';
const base = process.env.SITE_BASE || '/draftsage';

// Nao adicionar @astrojs/sitemap: o Starlight ja o inclui quando `site` esta definido.
export default defineConfig({
  site,
  base,
  trailingSlash: 'always',
  integrations: [
    starlight({
      title: 'DraftSage',
      description:
        'Local assistant for the League of Legends champion select. Open source, no account, no telemetry.',
      favicon: '/favicon.svg',
      defaultLocale: 'root',
      locales: {
        root: { label: 'English', lang: 'en' },
        // Minusculo de proposito: "pt-BR" gera rotas duplicadas e quebradas.
        'pt-br': { label: 'Portugues (Brasil)', lang: 'pt-BR' },
      },
      sidebar: [
        {
          label: 'Start',
          translations: { 'pt-BR': 'Começar' },
          items: ['download', 'installation'],
        },
        {
          label: 'Use',
          translations: { 'pt-BR': 'Usar' },
          items: ['features', 'matchup', 'risks'],
        },
        {
          label: 'Project',
          translations: { 'pt-BR': 'Projeto' },
          items: ['how-it-works', 'privacy', 'code-signing-policy', 'licenses', 'changelog', 'contributing'],
        },
      ],
      customCss: [
        '@fontsource-variable/geist/wght.css',
        '@fontsource-variable/jetbrains-mono/wght.css',
        './src/styles/theme.css',
      ],
      components: {
        Footer: './src/components/Footer.astro',
        ThemeProvider: './src/components/ThemeProvider.astro',
        PageTitle: './src/components/PageTitle.astro',
      },
      routeMiddleware: './src/routeData.ts',
    }),
  ],
});
