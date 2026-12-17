-- Contract-passing records, typed but not transformed (ADR 0008). dbt reads these as sources.
-- Grain: one row per record in one bronze file. Primary key = lineage (file + row number).
CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.firms_detections (
    file_sha256     text             NOT NULL REFERENCES ops.load_log (file_sha256),
    row_number      integer          NOT NULL,
    source_product  text             NOT NULL,
    fetched_at      timestamptz      NOT NULL,
    latitude        double precision NOT NULL,
    longitude       double precision NOT NULL,
    bright_ti4      double precision,          -- VIIRS
    bright_ti5      double precision,          -- VIIRS
    brightness      double precision,          -- MODIS
    bright_t31      double precision,          -- MODIS
    scan            double precision NOT NULL,
    track           double precision NOT NULL,
    acq_date        date             NOT NULL,
    acq_time        text             NOT NULL,  -- original HHMM, often unpadded
    satellite       text             NOT NULL,
    instrument      text             NOT NULL,
    confidence      text             NOT NULL,  -- l/n/h (VIIRS) or 0-100 (MODIS), as sent
    version         text             NOT NULL,
    frp             double precision NOT NULL,
    daynight        text             NOT NULL,
    PRIMARY KEY (file_sha256, row_number)
);
CREATE INDEX IF NOT EXISTS firms_detections_fetched_idx ON raw.firms_detections (fetched_at);

CREATE TABLE IF NOT EXISTS raw.bmkg_forecasts (
    file_sha256      text        NOT NULL REFERENCES ops.load_log (file_sha256),
    row_number       integer     NOT NULL,
    adm4_code        text        NOT NULL,
    fetched_at       timestamptz NOT NULL,
    valid_at         timestamptz NOT NULL,  -- utc_datetime, as UTC
    issued_at        timestamptz NOT NULL,  -- analysis_date, as UTC
    local_datetime   text        NOT NULL,  -- original local time string
    t                double precision NOT NULL,
    hu               double precision NOT NULL,
    ws               double precision NOT NULL,
    wd               text        NOT NULL,
    wd_deg           double precision,
    wd_to            text,
    tcc              double precision NOT NULL,
    weather          integer     NOT NULL,
    weather_desc     text,
    weather_desc_en  text,
    vs               double precision,
    vs_text          text,
    time_index       text,
    PRIMARY KEY (file_sha256, row_number)
);
CREATE INDEX IF NOT EXISTS bmkg_forecasts_fetched_idx ON raw.bmkg_forecasts (fetched_at);
