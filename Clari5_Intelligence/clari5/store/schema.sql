-- Clari5 Store (architecture spec §7 Storage, §9 Records). SQLite, WAL mode.
-- Only the run controller and the evidence tool server write here.

CREATE TABLE IF NOT EXISTS runs (
    run_key        TEXT PRIMARY KEY,         -- date of the Sunday start, e.g. 2026-12-20
    window_start   TEXT NOT NULL,            -- frozen at first start
    window_end     TEXT NOT NULL,
    state          TEXT NOT NULL,            -- research | writing | waiting_for_writer | draft_ready | stopped
    started_by     TEXT NOT NULL DEFAULT '',
    lock_holder    TEXT NOT NULL DEFAULT '',
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    usage          TEXT NOT NULL DEFAULT '{}',   -- kimi_tokens, search_calls, fetches, claude_steps, elapsed_seconds
    notes          TEXT NOT NULL DEFAULT '{}',   -- lead_failed, search_unavailable, writer_waits, cutoff_hit ...
    prerun         TEXT NOT NULL DEFAULT '[]',
    versions       TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS batches (
    id         TEXT PRIMARY KEY,               -- run_key:group:seq
    run_key    TEXT NOT NULL,
    pass       TEXT NOT NULL,
    grp        TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    names      TEXT NOT NULL,                  -- JSON list of register ids
    record     TEXT NOT NULL DEFAULT '{}',     -- the batch record: aliases, domains, window, queries, feeds, limits
    state      TEXT NOT NULL DEFAULT 'Waiting',-- Waiting | Running | Done | Stopped
    reason     TEXT NOT NULL DEFAULT '',
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_batches_run ON batches(run_key, state);

CREATE TABLE IF NOT EXISTS leads (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key    TEXT NOT NULL,
    url        TEXT NOT NULL,
    topic      TEXT NOT NULL,
    confidence TEXT NOT NULL,
    state      TEXT NOT NULL DEFAULT 'new',     -- new | fetched | failed
    created_at TEXT NOT NULL,
    UNIQUE(run_key, url)
);

CREATE TABLE IF NOT EXISTS snapshots (
    hash          TEXT PRIMARY KEY,           -- SHA-256 of the raw bytes
    url           TEXT NOT NULL,
    final_url     TEXT NOT NULL,
    content_type  TEXT NOT NULL DEFAULT '',
    kind          TEXT NOT NULL,              -- html | pdf | feed | json
    fetched_at    TEXT NOT NULL,
    path          TEXT NOT NULL,              -- relative to data/snapshots
    text_path     TEXT,                       -- document text with positions (JSON)
    title         TEXT NOT NULL DEFAULT '',
    host          TEXT NOT NULL DEFAULT '',
    removed       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_snapshots_host ON snapshots(host);

CREATE TABLE IF NOT EXISTS url_state (
    url           TEXT PRIMARY KEY,
    last_hash     TEXT,
    etag          TEXT,
    last_modified TEXT,
    last_fetched  TEXT,
    seen_items    TEXT NOT NULL DEFAULT '[]', -- listing pages / feeds: item links already seen
    processed_run TEXT,                       -- run that last extracted this URL (differential research)
    text_hash     TEXT,                       -- hash of the parsed text: same text, no new extraction
    refused_code  TEXT,                       -- sign_in | captcha | paywall_teaser: not tried again for a while
    refused_at    TEXT
);

CREATE TABLE IF NOT EXISTS pages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key       TEXT NOT NULL,
    name_id       TEXT NOT NULL,
    url           TEXT NOT NULL,
    result_code   TEXT NOT NULL,
    snapshot_hash TEXT,
    detail        TEXT NOT NULL DEFAULT '',
    at            TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pages_run_name ON pages(run_key, name_id);

CREATE TABLE IF NOT EXISTS findings (
    seq              INTEGER PRIMARY KEY AUTOINCREMENT,
    id               TEXT UNIQUE,             -- F<seq>
    run_key          TEXT NOT NULL,
    batch_id         TEXT NOT NULL DEFAULT '',
    name_id          TEXT NOT NULL,
    name             TEXT NOT NULL,
    category         TEXT NOT NULL,
    regions          TEXT NOT NULL DEFAULT '[]',
    vertical         TEXT NOT NULL DEFAULT 'Banking',
    title            TEXT NOT NULL DEFAULT '',
    claim            TEXT NOT NULL,
    quotes           TEXT NOT NULL,           -- JSON [{text, snapshot, start, end, page}]
    url              TEXT NOT NULL,
    snapshot_hash    TEXT,
    event_date_text  TEXT,
    published_text   TEXT,
    event_date       TEXT,
    published_date   TEXT,
    date_uncertain   INTEGER NOT NULL DEFAULT 0,
    window_class     TEXT NOT NULL DEFAULT 'in_window',
    deadline         TEXT,
    number_texts     TEXT NOT NULL DEFAULT '[]',
    numbers          TEXT NOT NULL DEFAULT '[]',  -- [{text, value, unit, currency}]
    status           TEXT NOT NULL DEFAULT 'none',
    source_rank      INTEGER NOT NULL DEFAULT 3,
    vendor_claim     INTEGER NOT NULL DEFAULT 0,
    analyst_view     INTEGER NOT NULL DEFAULT 0,
    paid             INTEGER NOT NULL DEFAULT 0,
    preview_only     INTEGER NOT NULL DEFAULT 0,
    relevance        INTEGER NOT NULL DEFAULT 0,
    relevance_reason TEXT NOT NULL DEFAULT '',
    instruction_flag INTEGER NOT NULL DEFAULT 0,
    result_code      TEXT NOT NULL DEFAULT 'found',
    extracted_by     TEXT NOT NULL DEFAULT '',
    prompt_version   TEXT NOT NULL DEFAULT '',
    state            TEXT NOT NULL,           -- to_writer | store_only | on_card | duplicate
    reason           TEXT NOT NULL DEFAULT '',
    duplicate_of     TEXT,
    sources          TEXT NOT NULL DEFAULT '[]',  -- other outlets joined as duplicates
    correction_of    TEXT,
    source_removed   INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_findings_run ON findings(run_key, state);
CREATE INDEX IF NOT EXISTS ix_findings_name ON findings(name_id, created_at);
CREATE INDEX IF NOT EXISTS ix_findings_snapshot ON findings(snapshot_hash);

CREATE VIRTUAL TABLE IF NOT EXISTS findings_fts USING fts5(
    id UNINDEXED, name, title, claim, quotes, tokenize = 'unicode61'
);

CREATE TABLE IF NOT EXISTS dup_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key   TEXT NOT NULL,
    finding   TEXT NOT NULL,
    other     TEXT NOT NULL,
    kind      TEXT NOT NULL,               -- near_miss | related | duplicate
    score     REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS editions (
    run_key       TEXT PRIMARY KEY,
    state         TEXT NOT NULL,            -- Draft | InReview | Approved | Published | Archived
    version       INTEGER NOT NULL DEFAULT 1,
    incomplete    INTEGER NOT NULL DEFAULT 0,
    banner        TEXT NOT NULL DEFAULT '[]',
    approved_by   TEXT,
    approved_at   TEXT,
    published_at  TEXT,
    archived      INTEGER NOT NULL DEFAULT 0,
    archived_at   TEXT,
    reissue_note  TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cards (
    id             TEXT PRIMARY KEY,          -- C<run_key>-<n>
    run_key        TEXT NOT NULL,
    position       INTEGER NOT NULL,
    category       TEXT NOT NULL,
    title          TEXT NOT NULL,
    sentences      TEXT NOT NULL,             -- JSON: [{text, kind}] kind = what|why|regulatory|fit
    filled         TEXT NOT NULL DEFAULT '[]',-- sentences with values filled and citations removed
    finding_ids    TEXT NOT NULL,
    labels         TEXT NOT NULL DEFAULT '[]',
    status_label   TEXT NOT NULL DEFAULT '',
    regions        TEXT NOT NULL DEFAULT '[]',
    accounts       TEXT NOT NULL DEFAULT '[]',
    vertical       TEXT NOT NULL DEFAULT '',
    tag            TEXT NOT NULL DEFAULT '',
    confidence     TEXT NOT NULL DEFAULT 'Medium',
    tile_type      TEXT NOT NULL DEFAULT '',
    competitor_fit TEXT NOT NULL DEFAULT '',
    module         TEXT NOT NULL DEFAULT '',
    compliance     TEXT NOT NULL DEFAULT '{}',-- {change, by_when, status, module}
    changed_since_last INTEGER NOT NULL DEFAULT 1,
    state          TEXT NOT NULL DEFAULT 'draft', -- draft | checked | removed
    removed_reason TEXT NOT NULL DEFAULT '',
    created_by     TEXT NOT NULL DEFAULT 'writer', -- writer | promoted | reviewer
    gate_report    TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS ix_cards_run ON cards(run_key, state, position);

CREATE TABLE IF NOT EXISTS actions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key   TEXT NOT NULL,
    card_id   TEXT NOT NULL,
    text      TEXT NOT NULL,
    team      TEXT NOT NULL DEFAULT '',
    owner     TEXT NOT NULL DEFAULT '',
    due       TEXT NOT NULL DEFAULT '',
    priority  INTEGER NOT NULL DEFAULT 3,
    status    TEXT NOT NULL DEFAULT 'proposed'  -- proposed | accepted | not useful
);

CREATE TABLE IF NOT EXISTS removed_sentences (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key  TEXT NOT NULL,
    card_id  TEXT NOT NULL,
    sentence TEXT NOT NULL,
    reason   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checks (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key   TEXT NOT NULL,
    card_id   TEXT NOT NULL,
    sentence  INTEGER NOT NULL,
    round     INTEGER NOT NULL,
    verdict   TEXT NOT NULL,   -- supported | not supported | unclear
    note      TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS coverage (
    run_key     TEXT NOT NULL,
    name_id     TEXT NOT NULL,
    result_code TEXT NOT NULL,
    coverage    TEXT NOT NULL,
    pages_tried INTEGER NOT NULL DEFAULT 0,
    pages_read  INTEGER NOT NULL DEFAULT 0,
    queries     TEXT NOT NULL DEFAULT '[]',
    detail      TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (run_key, name_id)
);

CREATE TABLE IF NOT EXISTS feedback (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key     TEXT NOT NULL,
    card_id     TEXT NOT NULL DEFAULT '',
    change_type TEXT NOT NULL,
    reason      TEXT NOT NULL DEFAULT '',
    reviewer    TEXT NOT NULL DEFAULT '',
    detail      TEXT NOT NULL DEFAULT '{}',
    at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key  TEXT NOT NULL DEFAULT '',
    kind     TEXT NOT NULL,
    message  TEXT NOT NULL,
    channel  TEXT NOT NULL,
    ok       INTEGER NOT NULL,
    at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_log (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key        TEXT NOT NULL,
    kind           TEXT NOT NULL,   -- kimi | search | fetch | claude
    tokens_in      INTEGER NOT NULL DEFAULT 0,
    tokens_out     INTEGER NOT NULL DEFAULT 0,
    model          TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    detail         TEXT NOT NULL DEFAULT '',
    at             TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    run_key  TEXT NOT NULL DEFAULT '',
    level    TEXT NOT NULL DEFAULT 'info',
    message  TEXT NOT NULL,
    at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS takedowns (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    domain   TEXT NOT NULL,
    files    INTEGER NOT NULL,
    by       TEXT NOT NULL DEFAULT '',
    at       TEXT NOT NULL
);

-- Headlines: one line per Finding in an edition, for the Report's Headlines view.
-- Rebuilt for a run whenever its edition is written (clari5.headlines.refresh).
DROP TABLE IF EXISTS review_list;
CREATE TABLE IF NOT EXISTS headlines (
    run_key    TEXT NOT NULL,
    n          INTEGER NOT NULL,        -- 1, 2, 3 ... in the edition
    category   TEXT NOT NULL,           -- category id, as in config/rules.yaml
    topic      TEXT NOT NULL,           -- the watched name (regulator, bank, competitor, lead topic)
    headline   TEXT NOT NULL,           -- one line
    link       TEXT NOT NULL DEFAULT '',
    finding_id TEXT NOT NULL,
    PRIMARY KEY (run_key, n)
);

-- What the user wrote in the Obsidian vault, read back by each vault export (clari5.vault.sync).
-- kind = finding (key = Finding id) | name (key = name) | edition (key = run key).
CREATE TABLE IF NOT EXISTS vault_notes (
    kind       TEXT NOT NULL,
    key        TEXT NOT NULL,
    relevant   TEXT NOT NULL DEFAULT '',     -- '' | yes | no (Findings only)
    my_tags    TEXT NOT NULL DEFAULT '[]',   -- JSON list (Findings only)
    follow_up  TEXT NOT NULL DEFAULT '',     -- ISO date or '' (Findings only)
    notes      TEXT NOT NULL DEFAULT '',     -- the "My notes" section
    updated_at TEXT NOT NULL,
    PRIMARY KEY (kind, key)
);

-- lookup keys on tables that grow every week (created after their tables)
CREATE INDEX IF NOT EXISTS ix_usage_run_model ON usage_log(run_key, model);
CREATE INDEX IF NOT EXISTS ix_dup_log_finding ON dup_log(finding);
