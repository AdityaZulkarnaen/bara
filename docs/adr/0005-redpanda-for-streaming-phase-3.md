# ADR 0005 — Redpanda for the live detection stream (Phase 3)

- Status: proposed
- Date: 2026-12-17

## Context
Phase 3 targets detections on the map within ~20 minutes of publication, multiple consumers
(Iceberg writer, serving DB, alerts) and the ability to replay.

## Decision
A poller publishes new detections to a Redpanda topic keyed by `detection_key`. Consumers are
idempotent; replaying from offset 0 must leave gold unchanged.

## Alternatives considered
- **More frequent cron (every 10 min) writing straight to Postgres:** simpler and may be
  enough. Must be tried and measured first; Redpanda is justified only by replay + fan-out.
- **Apache Kafka:** same API; Redpanda is a single binary with lower memory use on a small VPS.
- **Postgres LISTEN/NOTIFY:** no durable replay.

## Consequences
- Always-on VPS needed.
- Interview story: why a log, how exactly-once-in-effect is achieved with idempotent consumers.
