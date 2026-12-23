export type Copy = {
  title: string;
  description: string;
  tagline: string;
  download: string;
  github: string;
  trust: string[];
  featuresTitle: string;
  features: { title: string; body: string }[];
  mockTag: string;
  mockTitle: string;
  mockRows: { name: string; wr: string; pct: number }[];
  status: string;
  docs: string;
  docsHref: string;
};

export const copy: Record<'en' | 'pt-BR', Copy> = {
  en: {
    title: 'DraftSage',
    description: 'Local assistant for the League of Legends champion select. Open source, no account, no telemetry.',
    tagline: 'A local assistant for your champion select: matchup, runes and items, one click to apply.',
    download: 'Download',
    github: 'GitHub',
    trust: ['GPL-3.0', 'Open source', 'No account', 'No telemetry'],
    featuresTitle: 'What it does',
    features: [
      {
        title: 'Matchup',
        body: 'In champion select it estimates the opponent in your lane and shows runes and items with the win rate of that matchup. Applying is always your click.',
      },
      {
        title: 'Runes',
        body: 'Writes the build to its own [draftsage] rune page. It never deletes a page of yours.',
      },
      {
        title: 'Arsenal',
        body: 'Starting items, purchase order, alternatives and situational items, applied as an item set without touching yours.',
      },
      {
        title: 'Risks, in plain words',
        body: 'The LCU is not an official API. Automation (accept, ban, lock) is off by default and asks for explicit consent. Nothing runs inside a match.',
      },
      {
        title: 'Privacy',
        body: 'The daemon listens only on 127.0.0.1 and sends nothing to the author. Only public game data goes out, never your name or Riot ID.',
      },
      {
        title: 'Open source',
        body: 'GPL-3.0-only. Read the code, build it yourself, or open an issue.',
      },
    ],
    mockTag: 'Illustration, not a real screenshot',
    mockTitle: 'Matchup card',
    mockRows: [
      { name: 'Rune option A', wr: '53.1%', pct: 72 },
      { name: 'Rune option B', wr: '51.4%', pct: 58 },
      { name: 'Rune option C', wr: '49.8%', pct: 44 },
    ],
    status: 'No public release yet. Binaries are not signed.',
    docs: 'Read the docs',
    docsHref: 'installation/',
  },
  'pt-BR': {
    title: 'DraftSage',
    description: 'Assistente local para a seleção de campeões do League of Legends. Código aberto, sem conta, sem telemetria.',
    tagline: 'Um assistente local para a sua seleção de campeões: matchup, runas e itens, aplicados com um clique.',
    download: 'Baixar',
    github: 'GitHub',
    trust: ['GPL-3.0', 'Código aberto', 'Sem conta', 'Sem telemetria'],
    featuresTitle: 'O que ele faz',
    features: [
      {
        title: 'Matchup',
        body: 'Na seleção de campeões ele estima o oponente da sua rota e mostra runas e itens com a taxa de vitória do confronto. Aplicar é sempre um clique seu.',
      },
      {
        title: 'Runas',
        body: 'Grava a build numa página de runas própria, [draftsage]. Nunca apaga uma página sua.',
      },
      {
        title: 'Arsenal',
        body: 'Itens iniciais, ordem de compra, alternativas e situacionais, aplicados como um item set sem mexer nos seus.',
      },
      {
        title: 'Riscos, sem rodeio',
        body: 'A LCU não é uma API oficial. As automações (aceitar, banir, travar) vêm desligadas e pedem aceite explícito. Nada roda dentro da partida.',
      },
      {
        title: 'Privacidade',
        body: 'O daemon escuta só em 127.0.0.1 e não envia nada ao autor. Saem apenas dados públicos do jogo, nunca seu nome nem seu Riot ID.',
      },
      {
        title: 'Código aberto',
        body: 'GPL-3.0-only. Leia o código, compile você mesmo ou abra uma issue.',
      },
    ],
    mockTag: 'Ilustração, não é uma captura real',
    mockTitle: 'Card de matchup',
    mockRows: [
      { name: 'Opção de runa A', wr: '53,1%', pct: 72 },
      { name: 'Opção de runa B', wr: '51,4%', pct: 58 },
      { name: 'Opção de runa C', wr: '49,8%', pct: 44 },
    ],
    status: 'Ainda não há release público. Os binários não são assinados.',
    docs: 'Ler a documentação',
    docsHref: 'installation/',
  },
};
