-- Lede schema. Idempotent: applied on every API/worker start.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Sources and their live health (one row per feed / X account).
CREATE TABLE IF NOT EXISTS sources (
    id                   TEXT PRIMARY KEY,
    kind                 TEXT NOT NULL,
    name                 TEXT NOT NULL,
    handle               TEXT,
    url                  TEXT NOT NULL,
    domain               TEXT NOT NULL,
    section              TEXT NOT NULL,
    weight               REAL NOT NULL DEFAULT 1.0,
    seeds_stories        BOOLEAN NOT NULL DEFAULT TRUE,
    etag                 TEXT,
    last_modified        TEXT,
    last_fetch_at        TIMESTAMPTZ,
    last_ok_at           TIMESTAMPTZ,
    last_error           TEXT,
    consecutive_failures INT NOT NULL DEFAULT 0,
    last_items           INT,
    last_new             INT,
    last_latency_ms      INT,
    last_strategy        TEXT
);

-- A story is a cluster of items (articles and X posts) about one event.
CREATE TABLE IF NOT EXISTS stories (
    id                   BIGSERIAL PRIMARY KEY,
    headline             TEXT NOT NULL,
    summary              TEXT,
    key_points           JSONB NOT NULL DEFAULT '[]',
    why_it_matters       TEXT,
    divergence           TEXT,
    section              TEXT NOT NULL DEFAULT 'world',
    entities             TEXT[] NOT NULL DEFAULT '{}',      -- internal key terms for matching
    tags                 TEXT[] NOT NULL DEFAULT '{}',      -- display entities from the summariser
    centroid             vector(384) NOT NULL,
    image_url            TEXT,
    n_items              INT NOT NULL DEFAULT 0,
    n_articles           INT NOT NULL DEFAULT 0,
    n_sources            INT NOT NULL DEFAULT 0,
    n_x                  INT NOT NULL DEFAULT 0,
    x_engagement         BIGINT NOT NULL DEFAULT 0,
    source_weight        REAL NOT NULL DEFAULT 0,
    first_seen_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    first_published_at   TIMESTAMPTZ,
    last_item_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    summary_status       TEXT NOT NULL DEFAULT 'pending',   -- pending | llm | extractive
    summary_model        TEXT,
    summarized_at        TIMESTAMPTZ,
    summarized_n_sources INT NOT NULL DEFAULT 0,
    summary_version      INT NOT NULL DEFAULT 0,
    score                REAL NOT NULL DEFAULT 0,
    status               TEXT NOT NULL DEFAULT 'active',    -- active | merged
    merged_into          BIGINT REFERENCES stories(id),
    seeded               BOOLEAN NOT NULL DEFAULT TRUE,     -- false: only newsmaker posts so far
    tsv                  tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(headline, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(summary, '')), 'B')) STORED
);
CREATE INDEX IF NOT EXISTS stories_rank_idx ON stories (status, score DESC);
CREATE INDEX IF NOT EXISTS stories_recent_idx ON stories (status, last_item_at DESC);
CREATE INDEX IF NOT EXISTS stories_tsv_idx ON stories USING GIN (tsv);
CREATE INDEX IF NOT EXISTS stories_headline_trgm ON stories USING GIN (headline gin_trgm_ops);

CREATE TABLE IF NOT EXISTS items (
    id              BIGSERIAL PRIMARY KEY,
    source_id       TEXT NOT NULL REFERENCES sources(id),
    kind            TEXT NOT NULL,                  -- article | x
    url             TEXT NOT NULL UNIQUE,           -- canonical URL
    external_id     TEXT,                           -- tweet id for X posts
    title           TEXT NOT NULL,
    body            TEXT NOT NULL DEFAULT '',
    fulltext        TEXT,                           -- fetched lazily for summarisation
    author          TEXT,
    image_url       TEXT,
    linked_url      TEXT,                           -- the article an X post links to
    published_at    TIMESTAMPTZ NOT NULL,
    fetched_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    title_hash      TEXT NOT NULL,
    embedding       vector(384),
    story_id        BIGINT REFERENCES stories(id),
    cluster_sim     REAL,
    cluster_method  TEXT,                           -- seed | embed | llm | link | title
    engagement      JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS items_story_idx ON items (story_id);
CREATE INDEX IF NOT EXISTS items_pending_idx ON items (id) WHERE story_id IS NULL;
CREATE INDEX IF NOT EXISTS items_title_hash_idx ON items (title_hash);
CREATE INDEX IF NOT EXISTS items_published_idx ON items (published_at DESC);
CREATE INDEX IF NOT EXISTS items_linked_idx ON items (linked_url);

-- Story timeline: created, source added, summary rewritten, merged.
CREATE TABLE IF NOT EXISTS story_events (
    id        BIGSERIAL PRIMARY KEY,
    story_id  BIGINT NOT NULL REFERENCES stories(id),
    ts        TIMESTAMPTZ NOT NULL DEFAULT now(),
    kind      TEXT NOT NULL,
    detail    JSONB NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS story_events_story_idx ON story_events (story_id, ts);

-- Pipeline observability.
CREATE TABLE IF NOT EXISTS ingest_runs (
    id           BIGSERIAL PRIMARY KEY,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at  TIMESTAMPTZ,
    trigger      TEXT NOT NULL DEFAULT 'schedule',
    status       TEXT NOT NULL DEFAULT 'running',  -- running | ok | partial | failed
    stats        JSONB NOT NULL DEFAULT '{}',
    error        TEXT
);
CREATE INDEX IF NOT EXISTS ingest_runs_started_idx ON ingest_runs (started_at DESC);

CREATE TABLE IF NOT EXISTS source_fetches (
    id          BIGSERIAL PRIMARY KEY,
    run_id      BIGINT REFERENCES ingest_runs(id),
    source_id   TEXT NOT NULL,
    ts          TIMESTAMPTZ NOT NULL DEFAULT now(),
    ok          BOOLEAN NOT NULL,
    http_status INT,
    items       INT NOT NULL DEFAULT 0,
    new_items   INT NOT NULL DEFAULT 0,
    latency_ms  INT,
    strategy    TEXT,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS source_fetches_ts_idx ON source_fetches (ts DESC);

CREATE TABLE IF NOT EXISTS llm_calls (
    id          BIGSERIAL PRIMARY KEY,
    ts          TIMESTAMPTZ NOT NULL DEFAULT now(),
    purpose     TEXT NOT NULL,          -- summarize | adjudicate | merge
    provider    TEXT NOT NULL,
    model       TEXT NOT NULL,
    ok          BOOLEAN NOT NULL,
    latency_ms  INT,
    in_tokens   INT,
    out_tokens  INT,
    error       TEXT
);
CREATE INDEX IF NOT EXISTS llm_calls_ts_idx ON llm_calls (ts DESC);

-- First-party analytics. No IPs, no cookies: a random visitor id kept in
-- localStorage and a session id that rolls over after 30 idle minutes.
CREATE TABLE IF NOT EXISTS events (
    id              BIGSERIAL PRIMARY KEY,
    ts              TIMESTAMPTZ NOT NULL DEFAULT now(),
    visitor_id      TEXT NOT NULL,
    session_id      TEXT NOT NULL,
    type            TEXT NOT NULL,
    path            TEXT,
    story_id        BIGINT,
    target          TEXT,
    target_domain   TEXT,
    value           REAL,
    props           JSONB NOT NULL DEFAULT '{}',
    referrer_domain TEXT,
    utm_source      TEXT,
    utm_medium      TEXT,
    utm_campaign    TEXT,
    device          TEXT,
    browser         TEXT,
    os              TEXT,
    country         TEXT,
    is_new_visitor  BOOLEAN
);
CREATE INDEX IF NOT EXISTS events_ts_idx ON events (ts DESC);
CREATE INDEX IF NOT EXISTS events_type_ts_idx ON events (type, ts DESC);
CREATE INDEX IF NOT EXISTS events_session_idx ON events (session_id, ts);
CREATE INDEX IF NOT EXISTS events_story_idx ON events (story_id) WHERE story_id IS NOT NULL;

-- One-row control table: the admin "refresh now" button sets requested_at.
CREATE TABLE IF NOT EXISTS control (
    id            INT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    requested_at  TIMESTAMPTZ
);
INSERT INTO control (id) VALUES (1) ON CONFLICT DO NOTHING;
