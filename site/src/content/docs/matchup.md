---
title: Matchup
description: How the matchup card finds your opponent and where its numbers come from.
---

The matchup card shows up in the panel during champion select.

## Your lane

The lane comes from `assignedPosition` in the LCU. The selector on the card changes it. In a custom room the LCU uses the lobby preference. If neither exists, DraftSage uses the main lane of your champion.

## Opponents

Each enemy that is picked, or hovered when the LCU shows it, gets a probability of going to your lane. It comes from the lane distribution of that champion. Click an opponent to pin them. Click again to release.

## Runes

Rune options come with win rate and games in the matchup. For Lolalytics the win rate is that of the keystone. For OP.GG it is that of the page. "Apply" writes the page `[draftsage]`. If there is no room for a new page and no `[draftsage]` page, it refuses and deletes none of yours.

## Arsenal

Starting items, items in purchase order with win rate per slot, alternatives and situational items. "Apply as item set" creates the set `[draftsage] <Champion> vs <Opponent>` without touching your sets.

## Sources

In this order: Lolalytics, OP.GG MCP, Mobalytics. If none has the matchup, the card shows the general build. The lane distribution comes from OP.GG, then Lolalytics, then Meraki Analytics.

Each source has its own breaker, at most 1 request per second per domain, and a 12 hour cache in `state.db`. You can turn each source off. See [Privacy](../privacy/).

Applying is always your click. Nothing is applied by itself.
