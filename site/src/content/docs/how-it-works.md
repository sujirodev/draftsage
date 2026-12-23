---
title: How it works
description: The parts of DraftSage and how they talk to each other, at a high level.
---

DraftSage has four parts. The first runs on its own. The others are optional ways to show the panel inside the client.

| Part | What it is |
|---|---|
| Daemon | A Python process. It talks to the League client, reads builds and statistics, applies runes and item sets, and serves a local API. |
| Panel | A JavaScript plugin that draws the matchup card and the settings inside the client. |
| Injector | Two DLLs, a boot and a core. They load the panel into the client UI without Pengu Loader. |
| Installer | An Inno Setup installer, plus the tray, the autostart and the command line inside the daemon executable. |

## The daemon

The daemon finds the client by reading its lockfile and process list. It then talks to the client through the LCU: REST for requests and a WAMP WebSocket for events. It watches the champion select and the game phase.

It serves a local API at `http://127.0.0.1:48410/v1`. If the port is taken, it tries the next ones up to 48419. It listens only on `127.0.0.1`. Every route except `GET /v1/health` needs a Bearer token. Events go to the panel through a WebSocket at `/v1/events`.

For builds it queries the sources in [Matchup](../matchup/), keeps a cache in SQLite and spaces out requests per domain. The Claude advisor is optional and uses your own Anthropic key.

Before any write to the client, a policy guard checks it against an allowlist. It refuses writes during a match and when the read-only switch is on.

## Where the panel runs

The setting `system.mode` picks how the panel reaches the client UI.

- `none`: only the daemon runs. This is the default.
- `pengu`: the panel is a plugin for Pengu Loader 1.1.6. The daemon copies `bridge.json` to the plugin folder.
- `injector`: DraftSage's own boot and core load the panel.

`pengu` and `injector` exclude each other, because Windows allows one `Debugger` value for `LeagueClientUx.exe`.

## The injector

The injector uses the Image File Execution Options key. When the client starts `LeagueClientUx.exe`, Windows runs `rundll32` with `draftsage-boot.dll` first. The boot reads a small state file and checks the core. It then starts the client UI and injects `draftsage-core.dll` into the UI process and its renderers.

The core checks the CEF version. Only CEF 108 is supported. On any other version it refuses the hooks and the client opens normally.

Inside the renderer, the core serves the panel at `https://draftsage/panel/`. The panel imports as an ES module and receives the API address and the token through a request that carries a session nonce.

Safety measures:

- A kill switch file turns injection off.
- A circuit breaker turns it off after 3 starts in a row without a health report from the core.
- The activation script rolls back by itself if the panel does not connect within 90 s.

The injector never touches `League of Legends.exe`, Vanguard or the Riot Client.

## Files on your machine

Each user has `%LOCALAPPDATA%\draftsage\`. The list is in [Privacy](../privacy/). The program is installed in `C:\Program Files\draftsage\` and the boot DLL in `C:\ProgramData\draftsage\`, which only administrators can write to.

## Community plugins

With the injector, plugins written for Pengu Loader 1.1.6 can load after the panel from `https://plugins/`. Each starts off and only turns on by your choice. See [Features](../features/) and the token limits in [Risks](../risks/).
