---
title: Risks
description: What can go wrong with the injector and the automations, said plainly.
---

## Riot policy and the injector

> Riot's policy effective October 6, 2026 blocks, by default, game memory access by unknown third-party apps. draftsage does not read or write the memory of the match process (League of Legends.exe), Vanguard or the Riot Client. Its optional injector loads a DLL into the League client UI processes (LeagueClientUx.exe and its renderers). Riot's announcement does not say whether this is covered, and Riot's terms may treat client modification as unauthorized. We cannot promise it will keep working or that your account will be safe. Use the injector at your own risk; without it, the app uses only the LCU API.

## The LCU is not an official API

Endpoints can change with any patch. The daemon only writes to what is on the `PolicyGuard` allowlist. With a match in progress, every write is refused.

## Automations can get you punished

Accept, ban and lock automatically are off by default and need a separate acceptance. Pengu Loader's own policy says automation of any kind leads to a ban, and Riot has a position on actions taken on your behalf. A punishment is possible. They are blocked in the KR region.

DraftSage only suggests. Your click decides. Even the matchup apply and the hover on click wait for you.

## The token is readable

The local API token is stored in your Windows profile, in `%LOCALAPPDATA%\draftsage\token`, as plain text. Other Pengu plugins can read it.

With the injector, community plugins do not get the token through `window` or through `_bridge/config`, which uses a session nonce. But they run in the same context as the panel. That is defense in depth, not isolation.

## System changes

The injector writes a registry value under Image File Execution Options for `LeagueClientUx.exe`. That is a machine-wide change, made with administrator rights. See [Installation](../installation/) for how to undo it.

## Sources can fail

Build sources are external. The daemon falls back to the next one and keeps a cache.

## Not endorsed by Riot

DraftSage is not endorsed by Riot Games. See the notice in the footer of every page.
