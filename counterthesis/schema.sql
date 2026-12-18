-- Counterthesis SQLite schema. Applied idempotently at startup (db.py).
-- All timestamps are UTC ISO-8601 strings with a Z suffix (contracts.iso_now).
-- Bump SCHEMA_VERSION in db.py and add a migration when changing a table.

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);  -- schema_version, install_id, first_launch_at

CREATE TABLE IF NOT EXISTS settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,          -- JSON
    updated_at TEXT NOT NULL
);

-- Encrypted at rest with the key in <data_dir>/secret.key (security.py).
CREATE TABLE IF NOT EXISTS secrets (
    name       TEXT PRIMARY KEY,       -- e.g. provider:openai, smtp:password, webhook:<id>
    ciphertext BLOB NOT NULL,
    hint       TEXT NOT NULL,          -- last 4 characters, for display only
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id            TEXT PRIMARY KEY,    -- run_<hex>
    ticker        TEXT NOT NULL,
    trade_date    TEXT NOT NULL,       -- YYYY-MM-DD
    status        TEXT NOT NULL,       -- queued|running|completed|failed|cancelled
    source        TEXT NOT NULL DEFAULT 'manual',  -- manual|schedule|api|batch|demo
    is_demo       INTEGER NOT NULL DEFAULT 0,
    -- 1 when trade_date is more than 1 calendar day before created_at (UTC).
    -- Backdated runs are excluded from the live track record by default
    -- because the model may already know what happened next.
    backdated     INTEGER NOT NULL DEFAULT 0,
    params_json   TEXT NOT NULL,       -- RunRequest.to_params()
    rating        TEXT,                -- BUY|OVERWEIGHT|HOLD|UNDERWEIGHT|SELL
    error_code    TEXT,
    error         TEXT,
    llm_calls     INTEGER NOT NULL DEFAULT 0,
    tool_calls    INTEGER NOT NULL DEFAULT 0,
    tokens_in     INTEGER NOT NULL DEFAULT 0,
    tokens_out    INTEGER NOT NULL DEFAULT 0,
    est_cost_usd  REAL,
    note          TEXT NOT NULL DEFAULT '',
    pinned        INTEGER NOT NULL DEFAULT 0,
    batch_id      TEXT,
    schedule_id   TEXT,
    created_at    TEXT NOT NULL,
    started_at    TEXT,
    finished_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_created ON runs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_ticker  ON runs (ticker, trade_date);
CREATE INDEX IF NOT EXISTS idx_runs_status  ON runs (status);
CREATE INDEX IF NOT EXISTS idx_runs_batch   ON runs (batch_id);

CREATE TABLE IF NOT EXISTS run_sections (
    run_id     TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    key        TEXT NOT NULL,          -- contracts.SECTIONS key
    content    TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, key)
);

CREATE TABLE IF NOT EXISTS run_agents (
    run_id     TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    agent      TEXT NOT NULL,          -- contracts.AGENTS
    status     TEXT NOT NULL,          -- pending|in_progress|completed
    updated_at TEXT NOT NULL,
    PRIMARY KEY (run_id, agent)
);

CREATE TABLE IF NOT EXISTS run_events (
    run_id TEXT NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    seq    INTEGER NOT NULL,           -- 1-based, gapless per run
    ts     TEXT NOT NULL,
    type   TEXT NOT NULL,              -- contracts.EVENT_TYPES
    data   TEXT NOT NULL,              -- JSON payload
    PRIMARY KEY (run_id, seq)
);

-- Daily closes used by charts and the scorecard. Demo tickers are stored here
-- too (synthetic series), flagged by their .DEMO suffix.
CREATE TABLE IF NOT EXISTS price_cache (
    ticker    TEXT NOT NULL,
    date      TEXT NOT NULL,           -- YYYY-MM-DD
    close     REAL NOT NULL,           -- split/dividend adjusted close
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS price_cache_meta (
    ticker     TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    first_date TEXT,
    last_date  TEXT
);

-- ---------------------------------------------------------------------------
-- Commercial features (counterthesis/ee). Tables are created for everyone so
-- upgrading or downgrading never needs a migration; access is gated in code.
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS license (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    key        TEXT NOT NULL,
    source     TEXT NOT NULL,          -- signed|lemonsqueezy|polar|gumroad
    status     TEXT NOT NULL,          -- active|expired|invalid|unverified
    plan       TEXT NOT NULL,          -- pro|team
    holder     TEXT NOT NULL DEFAULT '',
    expires_at TEXT,                   -- NULL = perpetual
    checked_at TEXT NOT NULL,
    raw_json   TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS watchlists (
    id           TEXT PRIMARY KEY,     -- wl_<hex>
    name         TEXT NOT NULL,
    tickers_json TEXT NOT NULL,        -- ["AAPL","MSFT"]
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schedules (
    id            TEXT PRIMARY KEY,    -- sch_<hex>
    watchlist_id  TEXT NOT NULL REFERENCES watchlists (id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    enabled       INTEGER NOT NULL DEFAULT 1,
    days_json     TEXT NOT NULL,       -- weekdays, Monday=0 ... Sunday=6
    time_local    TEXT NOT NULL,       -- HH:MM in `timezone`
    timezone      TEXT NOT NULL,       -- IANA name, e.g. America/New_York
    params_json   TEXT NOT NULL,       -- run params without ticker/trade_date
    notify_json   TEXT NOT NULL DEFAULT '{}',  -- {"webhook_ids": [...], "email": bool}
    last_fired_at TEXT,
    next_fire_at  TEXT,                -- UTC
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batches (
    id           TEXT PRIMARY KEY,     -- bat_<hex>
    source       TEXT NOT NULL,        -- schedule|manual|api
    schedule_id  TEXT,
    watchlist_id TEXT,
    label        TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL,        -- running|completed
    created_at   TEXT NOT NULL,
    finished_at  TEXT,
    notified_at  TEXT
);

CREATE TABLE IF NOT EXISTS api_tokens (
    id           TEXT PRIMARY KEY,     -- tok_<hex>
    name         TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE, -- sha256 hex of the full token
    prefix       TEXT NOT NULL,        -- first 10 characters, for display
    created_at   TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at   TEXT
);

CREATE TABLE IF NOT EXISTS webhooks (
    id            TEXT PRIMARY KEY,    -- wh_<hex>
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL,       -- slack|discord|generic
    url           TEXT NOT NULL,
    events_json   TEXT NOT NULL,       -- ["run.completed","run.failed","batch.completed"]
    enabled       INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    last_fired_at TEXT,
    last_status   TEXT                 -- e.g. "200" or "error: timeout"
);
