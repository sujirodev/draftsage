---
title: Features
description: What DraftSage does today, with the default of each feature.
---

This list covers only what exists in the code today.

| Feature | Default | What it does |
|---|---|---|
| Import runes | on | Writes the build to its own `[draftsage]` rune page. It never deletes a page of yours. |
| Import spells | on | Sets the summoner spells. Flash goes on D by default. |
| Import item sets | on | Adds a `[draftsage]` item set without deleting yours. |
| Import build on lock | on | Applies runes, spells and items when you lock the champion. |
| Pick and ban suggestions | on | Up to 3 champions with a reason, from your mastery pool. |
| Hover on click | on | Clicking a suggestion only hovers. It never locks. |
| Matchup | on | Estimates your lane opponent and shows runes and items with the matchup win rate. Applying is a click. See [Matchup](../matchup/). |
| Claude advisor | off | Needs your own Anthropic key. Has a daily spending cap. |
| Community plugins | off | With the injector, runs plugins made for Pengu Loader 1.1.6. Each plugin starts off. |

## Claude advisor

The advisor sends the pick or ban context to the Anthropic API and shows the answer. The key is stored in the Windows Credential Manager. The daily cap is `advisor.daily_cap_usd`. What is sent is listed in [Privacy](../privacy/).

## Community plugins

With the injector, plugins made for Pengu Loader 1.1.6 run without Pengu. Put them in `%LOCALAPPDATA%\draftsage\plugins\` and turn each one on in the panel. DraftSage does not review or distribute plugins. The `Effect` API, `openDevTools`, `openPluginsFolder` and the Pengu 1.2 APIs do nothing.

## Limits

- With a match in progress, every write to the client is refused.
- No dodge, no quit from champ select, no lobby reveal.
- Read-only switch: `POST /v1/readonly {"enabled": true}` or `features.read_only = true` blocks every write to the client.

## Automations

Accept the match, ban and lock automatically exist. They are off by default. They only turn on after you accept a separate risk notice, and they are blocked in the KR region. Read [Risks](../risks/) first.
