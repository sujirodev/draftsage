// Le o ultimo release do GitHub no build e grava src/data/release.json para a pagina Download.
// Nunca falha o build: sem release (404), sem rede ou resposta invalida gravam { status: 'none' }.
// Ambiente: GITHUB_TOKEN (opcional, so eleva o limite de requisicoes), REPO_SLUG, RELEASE_API_URL (testes).
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const out = resolve(dirname(fileURLToPath(import.meta.url)), '../src/data/release.json');
const slug = process.env.REPO_SLUG || 'sujirodev/draftsage';
const api = process.env.RELEASE_API_URL || `https://api.github.com/repos/${slug}/releases/latest`;
const token = process.env.GITHUB_TOKEN;
const TIMEOUT_MS = 15000;

async function get(url, accept) {
  const headers = { Accept: accept, 'User-Agent': 'draftsage-site-build' };
  // O token so vai para a API do GitHub, nunca para a URL de download (redireciona para outro host).
  if (token && new URL(url).hostname === 'api.github.com') headers.Authorization = `Bearer ${token}`;
  return fetch(url, { headers, signal: AbortSignal.timeout(TIMEOUT_MS) });
}

// Formato do sha256sum: "<64 hex>  nome" ou "<64 hex> *nome".
export function parseSums(text) {
  const map = {};
  for (const line of text.split(/\r?\n/)) {
    const m = /^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$/.exec(line);
    if (m) map[m[2]] = m[1].toLowerCase();
  }
  return map;
}

export async function load() {
  const res = await get(api, 'application/vnd.github+json');
  if (res.status === 404) return { status: 'none', reason: 'no-release' };
  if (!res.ok) return { status: 'none', reason: `http-${res.status}` };
  const rel = await res.json();
  if (!rel || typeof rel.tag_name !== 'string' || !Array.isArray(rel.assets)) {
    return { status: 'none', reason: 'invalid-response' };
  }
  const sumsAsset = rel.assets.find((a) => a.name === 'SHA256SUMS');
  let sums = {};
  if (sumsAsset?.browser_download_url) {
    try {
      const r = await get(sumsAsset.browser_download_url, 'application/octet-stream');
      if (r.ok) sums = parseSums(await r.text());
    } catch {
      // sem SHA256SUMS legivel: os arquivos aparecem sem hash
    }
  }
  return {
    status: 'ok',
    tag: rel.tag_name,
    name: rel.name || rel.tag_name,
    publishedAt: rel.published_at || null,
    url: rel.html_url || null,
    prerelease: Boolean(rel.prerelease),
    assets: rel.assets
      .filter((a) => a.name !== 'SHA256SUMS')
      .map((a) => ({
        name: a.name,
        size: a.size,
        url: a.browser_download_url,
        sha256: sums[a.name] || null,
      })),
    hasSums: Boolean(sumsAsset) && Object.keys(sums).length > 0,
  };
}

let data;
try {
  data = await load();
} catch (e) {
  data = { status: 'none', reason: `offline: ${e?.name || 'error'}` };
}
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, JSON.stringify(data, null, 2) + '\n');
console.log(`[release-data] ${data.status}${data.status === 'ok' ? ` ${data.tag}` : ` (${data.reason})`}`);
