-- 002: cache de matchup e de priors de rota (spec 05 secao 4.5).

CREATE TABLE matchup_cache (
    source          TEXT    NOT NULL,
    patch           TEXT    NOT NULL,   -- OP.GG: patch atual da LCU (a tool nao recebe patch)
    champion_id     INTEGER NOT NULL,
    vs_champion_id  INTEGER NOT NULL,
    position        TEXT    NOT NULL,   -- valores da LCU
    tier            TEXT    NOT NULL,   -- OP.GG: 'all'
    payload         TEXT    NOT NULL,   -- MatchupData da fonte, JSON
    fetched_at      TEXT    NOT NULL,
    PRIMARY KEY (source, patch, champion_id, vs_champion_id, position, tier)
) WITHOUT ROWID;

CREATE TABLE lane_prior_cache (
    source      TEXT NOT NULL,          -- opgg_mcp | lolalytics | meraki
    patch       TEXT NOT NULL,
    champion_id INTEGER NOT NULL,       -- 0 = lista inteira (OP.GG lane_meta, Meraki)
    payload     TEXT NOT NULL,          -- fracoes 0..1 por rota da LCU
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (source, patch, champion_id)
) WITHOUT ROWID;
