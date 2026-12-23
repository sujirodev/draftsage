-- 001: cache de builds, auditoria de acoes, uso do LLM e aceites de risco (spec 01 T-11).

CREATE TABLE build_cache (
    source          TEXT    NOT NULL,
    patch           TEXT    NOT NULL,
    champion_id     INTEGER NOT NULL,
    position        TEXT    NOT NULL,
    tier            TEXT    NOT NULL,
    vs_champion_id  INTEGER NOT NULL DEFAULT 0,   -- 0 = sem adversario
    payload         TEXT    NOT NULL,             -- BuildModel em JSON
    fetched_at      TEXT    NOT NULL,             -- ISO 8601 UTC
    PRIMARY KEY (source, patch, champion_id, position, tier, vs_champion_id)
) WITHOUT ROWID;

CREATE TABLE audit_log (
    id               INTEGER PRIMARY KEY,
    ts               TEXT    NOT NULL,
    kind             TEXT    NOT NULL,            -- action.executed | action.rejected
    action           TEXT    NOT NULL,            -- hover, runes, spells, item_sets, accept, ban, lock
    origin           TEXT    NOT NULL,            -- user | feature | advisor
    idempotency_key  TEXT,
    reason_code      TEXT,
    details          TEXT    NOT NULL DEFAULT '{}'
);
CREATE INDEX audit_log_ts ON audit_log (ts);
CREATE INDEX audit_log_idem ON audit_log (idempotency_key);

CREATE TABLE llm_usage (
    id                  INTEGER PRIMARY KEY,
    ts                  TEXT    NOT NULL,
    day                 TEXT    NOT NULL,          -- AAAA-MM-DD (teto diario)
    model               TEXT    NOT NULL,
    input_tokens        INTEGER NOT NULL DEFAULT 0,
    output_tokens       INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens   INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens  INTEGER NOT NULL DEFAULT 0,
    cost_usd            REAL    NOT NULL DEFAULT 0,
    latency_ms          INTEGER,
    outcome             TEXT    NOT NULL           -- ok | refusal | timeout | error
);
CREATE INDEX llm_usage_day ON llm_usage (day);

CREATE TABLE risk_acks (
    id                INTEGER PRIMARY KEY,
    feature           TEXT NOT NULL,
    ack_text_version  TEXT NOT NULL,
    app_version       TEXT NOT NULL,
    acked_at          TEXT NOT NULL
);
CREATE INDEX risk_acks_feature ON risk_acks (feature);
