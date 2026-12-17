-- ops.load_log: one row per distinct bronze file content (sha256). See docs/DATA_MODEL.md.
CREATE TABLE IF NOT EXISTS ops.load_log (
    file_sha256     text PRIMARY KEY,
    source          text        NOT NULL,
    source_product  text        NOT NULL,
    run_id          text        NOT NULL,
    window_start    timestamptz,
    window_end      timestamptz,
    path            text        NOT NULL,
    request_url     text        NOT NULL,
    fetched_at      timestamptz NOT NULL,
    http_status     integer     NOT NULL,
    row_count       integer CHECK (row_count >= 0),
    bytes           bigint      NOT NULL CHECK (bytes >= 0),
    loaded_at       timestamptz,
    status          text        NOT NULL DEFAULT 'fetched'
        CHECK (status IN ('fetched', 'loaded', 'quarantined', 'failed')),
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS load_log_source_fetched_idx
    ON ops.load_log (source, source_product, fetched_at DESC);

-- ops.quarantine: one row per rejected record (Phase 1.2 contracts write here).
CREATE TABLE IF NOT EXISTS ops.quarantine (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_sha256  text        NOT NULL REFERENCES ops.load_log (file_sha256),
    row_number   integer,
    raw_record   jsonb,
    contract     text        NOT NULL,
    reason       text        NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS quarantine_file_idx ON ops.quarantine (file_sha256);
