export const siteConfig = {
  name: 'DraftSage',
  // Usuario do GitHub ainda nao decidido: configure REPO_URL no build.
  repoUrl: (process.env.REPO_URL || 'https://github.com/sujirodev/draftsage').replace(/\/$/, ''),
  signpath: {
    // So vira true DEPOIS da aprovacao da SignPath Foundation.
    approved: false,
  },
};

export const riotNotice = {
  en: 'DraftSage is not endorsed by Riot Games and does not reflect the views or opinions of Riot Games or anyone officially involved in producing or managing Riot Games properties. Riot Games and all associated properties are trademarks or registered trademarks of Riot Games, Inc.',
  'pt-BR':
    'O DraftSage não é endossado pela Riot Games e não reflete as opiniões ou os pontos de vista da Riot Games nem de qualquer pessoa oficialmente envolvida na produção ou no gerenciamento das propriedades da Riot Games. Riot Games e todas as propriedades associadas são marcas comerciais ou marcas registradas da Riot Games, Inc.',
} as const;

// Caminho absoluto no site respeitando o base.
export function withBase(path: string): string {
  const base = (import.meta.env.BASE_URL || '/').replace(/\/$/, '');
  return `${base}/${path.replace(/^\//, '')}`;
}
