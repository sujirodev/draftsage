import { defineRouteMiddleware } from '@astrojs/starlight/route-data';
import geistLatin from '@fontsource-variable/geist/files/geist-latin-wght-normal.woff2?url';
import { withBase } from './site.config';

// Injeta og:image e twitter:image. Paginas de docs usam /og/<id>.png; landings, /og/default.png.
export const onRequest = defineRouteMiddleware((context) => {
  const { starlightRoute } = context.locals;
  const { entry, head, lang } = starlightRoute;

  const isLanding = entry.data.template === 'splash' || entry.id === '404' || entry.id.endsWith('/404');
  const slug = isLanding ? (lang === 'pt-BR' ? 'default-pt-br' : 'default') : entry.id;
  const url = new URL(withBase(`og/${slug}.png`), context.site);

  // Open Graph pede o formato ll_CC (o Starlight emite o codigo BCP-47 cru).
  const pt = lang === 'pt-BR';
  for (const item of head) {
    if (item.tag !== 'meta') continue;
    if (item.attrs?.property === 'og:locale') item.attrs.content = pt ? 'pt_BR' : 'en_US';
    if (item.attrs?.property === 'og:type' && isLanding) item.attrs.content = 'website';
  }

  // A 404 nao tem equivalente traduzido servido: sem alternates (hreflang) apontando para URL inexistente.
  if (entry.id === '404' || entry.id.endsWith('/404')) {
    for (let i = head.length - 1; i >= 0; i--) {
      if (head[i].tag === 'link' && head[i].attrs?.rel === 'alternate') head.splice(i, 1);
    }
  }

  head.push(
    // Preload da fonte do texto (subset latin) para evitar salto de layout na troca de fonte.
    {
      tag: 'link',
      attrs: { rel: 'preload', as: 'font', type: 'font/woff2', href: geistLatin, crossorigin: '' },
    },
    { tag: 'meta', attrs: { property: 'og:locale:alternate', content: pt ? 'en_US' : 'pt_BR' } },
    { tag: 'meta', attrs: { property: 'og:image', content: url.href } },
    { tag: 'meta', attrs: { property: 'og:image:width', content: '1200' } },
    { tag: 'meta', attrs: { property: 'og:image:height', content: '630' } },
    { tag: 'meta', attrs: { name: 'twitter:image', content: url.href } },
  );
});
