-- Reference boundaries (geoBoundaries gbOpen, ADR 0006). Replaced as a whole per version.
CREATE SCHEMA IF NOT EXISTS ref;

CREATE TABLE IF NOT EXISTS ref.boundary_version (
    level           text        NOT NULL CHECK (level IN ('ADM1', 'ADM2')),
    source_version  text        NOT NULL,          -- geoBoundaries boundaryID
    file_sha256     text        NOT NULL,
    licence         text        NOT NULL,
    unit_count      integer     NOT NULL,
    loaded_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (level, source_version)
);

CREATE TABLE IF NOT EXISTS ref.province (
    shape_id        text PRIMARY KEY,
    name            text        NOT NULL,
    iso_code        text,
    source_version  text        NOT NULL,
    geom            geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS province_geom_idx ON ref.province USING gist (geom);

CREATE TABLE IF NOT EXISTS ref.regency (
    shape_id            text PRIMARY KEY,
    name                text        NOT NULL,
    province_shape_id   text        NOT NULL REFERENCES ref.province (shape_id),
    source_version      text        NOT NULL,
    geom                geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS regency_geom_idx ON ref.regency USING gist (geom);
CREATE INDEX IF NOT EXISTS regency_province_idx ON ref.regency (province_shape_id);
