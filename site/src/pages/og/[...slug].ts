import { getCollection } from 'astro:content';
import { OGImageRoute } from 'astro-og-canvas';

const docs = await getCollection('docs');

const pages: Record<string, { title: string; description: string }> = {
  default: {
    title: 'DraftSage',
    description: 'Local assistant for the League of Legends champion select. Open source, no account, no telemetry.',
  },
  'default-pt-br': {
    title: 'DraftSage',
    description: 'Assistente local para a seleção de campeões do League of Legends. Código aberto, sem conta, sem telemetria.',
  },
};
for (const doc of docs) {
  pages[doc.id] = { title: doc.data.title, description: doc.data.description ?? '' };
}

// Fontes locais (SIL OFL 1.1, ver THIRD_PARTY_NOTICES.md): o build nao baixa nada.
export const { getStaticPaths, GET } = await OGImageRoute({
  pages,
  getSlug: (path) => `${path}.png`,
  getImageOptions: (_path, page) => ({
    title: page.title,
    description: page.description,
    bgGradient: [[11, 13, 16]],
    border: { color: [61, 219, 160], width: 12, side: 'inline-start' },
    padding: 80,
    fonts: ['./src/fonts/og/Geist-SemiBold.ttf', './src/fonts/og/Geist-Regular.ttf'],
    font: {
      title: { color: [237, 239, 242], size: 84, weight: 'SemiBold', families: ['Geist'] },
      description: { color: [154, 164, 175], size: 36, weight: 'Normal', families: ['Geist'] },
    },
  }),
});
