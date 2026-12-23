# Cenarios reais

Partidas reais gravadas com `spikes/record_session.py` e anonimizadas por
`tests/fake_lcu/anonymize.py`. A gravacao bruta (com nomes, puuids e ids reais) fica so em
`%LOCALAPPDATA%\draftsage\recordings\` e NUNCA entra no repo.

Cada pasta `<nn>-<slug>/` tem:

- `lcu.jsonl`: eventos WAMP que o daemon ou o painel usam (gameflow, lobby e preferencias de
  rota, matchmaking, ready-check, champ select com timer, troca de posicao, pickable/bannable,
  runas, item sets, fim de jogo resumido), com `t` em ms desde o inicio do cenario. Chat,
  amigos, hovercard, patcher, loja e telemetria ficam de fora.
- `snapshot.json`: estado REST no inicio (`rest`: uri -> corpo), para o FakeLcu partir dele.
  Regiao e versao do jogo sao sinteticas (BR, 16.24).
- `live.jsonl.gz`: Live Client Data a cada 30 s durante a partida (para testes futuros; vazio
  no 06, que nao tem partida).
- `expected.json`: o que o daemon publicou ao vivo (fases, champ select, sugestoes, builds,
  matchup, acoes executadas), notas sobre auto-accept e `modo` (`rift`, `arena`, `aram` ou
  `lobby`; sem o campo vale `rift`). E referencia, nao gabarito: o que
  esta errado ali vira item em `docs/backlog/`.
- `README.md`: sequencia do cenario e ajustes que ele cobre.

Anonimizacao deterministica: o mesmo valor real vira o mesmo falso dentro do cenario
(`Jogador1`/`TAG1` e o jogador local, puuids `00000000-0000-4000-a000-...`, summonerId
`91000xx`, gameId `99000000xx`, ip `10.0.0.x`); cellIds, championIds e posicoes ficam.
`tests/unit/test_anonymize.py` varre todos os cenarios contra os valores reais lidos de cada
gravacao em tempo de execucao (pula a gravacao que nao existir).

Cenarios por gravacao (`RECORDINGS` em `anonymize.py`):

- `20261222-121700`: `01` solo com troca de rota (Thresh top), `02` flex em grupo (Caitlyn),
  `03` flex (Ezreal).
- `20261222-160318`: `04` Arena (1750, CHERRY) com ready-checks aceitos pelo daemon, pick -3 e
  augments no fim de jogo; `05` ARAM: Desordem (2400, KIWI, mapa 12) com troca para Morgana;
  `06` convite de amigo recebido e aceito (`received-invitations`).

Regerar (dev; com o gravador ainda escrevendo, copiar a pasta antes):

```powershell
cd daemon
uv run python -m tests.fake_lcu.anonymize gerar "$env:LOCALAPPDATA\draftsage\recordings\20261222-121700"
uv run python -m tests.fake_lcu.anonymize gerar "$env:LOCALAPPDATA\draftsage\recordings\20261222-160318"
```

Tocar contra um daemon de desenvolvimento (FakeLcu com lockfile em `--league-dir`):

```powershell
uv run python -m tests.fake_lcu.replay tocar tests/scenarios/real/01-solo-troca-rota-thresh --velocidade 20 --league-dir $env:TEMP\fake-league
```

Replay visual no client real (AJ-05): `draftsage run --replay <pasta> --velocidade 2 --pausa-max-ms 2500`
liga o daemon ao FakeLcu tocando o cenario (atalho: `scripts/replay-visual.ps1 -Cenario 01`; volta:
`scripts/replay-voltar.ps1`).

Testes: `tests/integration/test_replay_cenarios.py` (basico que ja funciona e `xfail` com o id
do ajuste pendente).
