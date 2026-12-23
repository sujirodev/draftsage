---
title: Privacy
description: What leaves your machine, to whom, and what stays local. There is no telemetry.
---

- There is no telemetry, analytics, automatic error report or server of the project. Nothing is sent to the author.
- The daemon listens only on `127.0.0.1`. The panel talks only to it.
- No source receives your summoner name, Riot ID, PUUID or token.
- Every request shows your IP address and the User-Agent `draftsage/<version> (+uso pessoal)` to the service. Each service has its own privacy policy.

## What leaves your machine

| Destination | When | What it gets |
|---|---|---|
| `ddragon.leagueoflegends.com` | At start and when the patch changes | `GET /api/versions.json`, no parameters. Cannot be turned off. |
| `raw.communitydragon.org` | When the patch changes | `GET` of the static files of the patch (champions, perk styles, summoner spells, items), no parameters. Cannot be turned off. |
| `lolalytics.com` (`a1`, `a3`) | Build of a champion, lane matchup, lane distribution | Patch, champion, lane, elo tier (default `emerald_plus`), queue, and for a matchup the opponent champion and lane. Off with `builds.sources.lolalytics`. |
| `mcp-api.op.gg` | Build, matchup, lane meta | Client name `draftsage` and version, game mode, champion, position, tier, and for a matchup both champions. Off with `builds.sources.opgg_mcp`. |
| `mobalytics.gg` | Build and matchup | A GraphQL request with champion, role, patch, rank and, for a matchup, the opponent. Off with `builds.sources.mobalytics`. |
| `cdn.merakianalytics.com` | Lane distribution, only when the other sources fail | `GET` of one static file, no parameters. It is the fallback. With the other sources off, it is not queried. |
| `api.anthropic.com` | Only with `features.advisor` on (default: off) and your own key | Your API key and a message with the action (pick or ban), your position, champion ids of allies, enemies and bans, and up to 10 candidates with numbers. Free text only if you type a question. |
| `127.0.0.1` | Always | The LCU of the client and the local API of the daemon. It does not leave your machine. |

Build answers stay in cache for 12 hours (`builds.cache_ttl_h`). Each domain gets at most 1 request per second. If you turn off all the build sources, the daemon fetches no builds. Data Dragon and CommunityDragon are still used for the names of champions, runes and items.

## What stays on your machine

In `%LOCALAPPDATA%\draftsage\`:

| Item | Content |
|---|---|
| `config.toml` | Your preferences. |
| `token` | The token of the local API, in plain text. |
| `bridge.json` | Port and token for the panel. |
| `state.db` | Caches, `audit_log`, `llm_usage` and `risk_acks`. |
| `static\` | Static game data. |
| `logs\` | Local logs. PUUID, token and names are redacted. |
| `runtime\` | State of the injector. |

The Anthropic key, if you add one, lives in the Windows Credential Manager, never in a file. Autostart uses `HKCU\...\Run`. The injector uses an IFEO key in `HKLM`.

The daemon reads from the client: the signed-in account, champion select, mastery, rune pages and item sets. This data is used locally and does not leave your machine, except what is listed in the table above.

## How to turn things off

- Claude advisor: off by default. Turn it off in the panel or with `draftsage config set features.advisor false`. Delete the key with `DELETE /v1/secrets/anthropic`.
- Build sources: `builds.sources.lolalytics`, `builds.sources.opgg_mcp`, `builds.sources.mobalytics`, and the matching ones under `matchup.sources` in `config.toml`.
- In the setup, clear "Fetch builds and statistics from third-party services".
- To stop everything: close the daemon (`POST /v1/shutdown`) and uninstall.

The complete text is in `PRIVACY.md` in the repository.
