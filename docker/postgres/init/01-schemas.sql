-- Runs once, when the Postgres volume is first created.
-- Layers: ops (load_log, quarantine), ref (boundaries), silver, gold. See docs/ARCHITECTURE.md.
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE SCHEMA IF NOT EXISTS ops;
CREATE SCHEMA IF NOT EXISTS ref;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
