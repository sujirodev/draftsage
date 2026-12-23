// Lighthouse CI (limiar 90 nas quatro categorias, mediana de 3 rodadas por URL: uma rodada ruim por variacao nao reprova). Usado pelo job "lighthouse" do pages.yml.
const base = (process.env.SITE_BASE || '/draftsage').replace(/\/$/, '');
const port = 4321;
const url = (p) => `http://localhost:${port}${base}/${p}`;

module.exports = {
  ci: {
    collect: {
      startServerCommand: `npm run preview -- --port ${port}`,
      startServerReadyPattern: 'astro',
      url: [url(''), url('pt-br/'), url('installation/'), url('download/')],
      numberOfRuns: 3,
      settings: { chromeFlags: '--no-sandbox --headless=new' },
    },
    assert: {
      assertions: {
        'categories:performance': ['error', { minScore: 0.9, aggregationMethod: 'median' }],
        'categories:accessibility': ['error', { minScore: 0.9, aggregationMethod: 'median' }],
        'categories:best-practices': ['error', { minScore: 0.9, aggregationMethod: 'median' }],
        'categories:seo': ['error', { minScore: 0.9, aggregationMethod: 'median' }],
      },
    },
  },
};
