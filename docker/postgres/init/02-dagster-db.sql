-- Separate database for Dagster's own storage (runs, schedules, event logs).
-- Idempotent: also run by `make up` for volumes created before this file existed.
SELECT 'CREATE DATABASE dagster'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'dagster')\gexec
