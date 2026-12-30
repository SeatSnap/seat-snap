# ADR-005: One Postgres Server, One DB + User per Service

* **Status:** Accepted
* **Date:** 2026-12-30
* **Co-authors:** @TeoDoraA11 (PM), @mihneabrb (BE1), @ssebi02 (BE2), @ClauPan (DevOps)

## Context

In a microservices architecture, each stateful service (`events`, `inventory`, `booking`, `payments`, `tickets`) must own its own data without cross-service joins or shared tables. However, running five separate Postgres containers on our local machines and self-hosted server adds noticeable RAM and operational overhead.

## Options Considered

1. **Separate Postgres container per service:** Five independent Postgres instances.
   * Complete physical isolation, but multiplies idle memory usage and backup/monitoring configuration by 5×.
2. **Single Postgres 16 server, one database and user per service:** An init script (`00-init.sql`) creates five databases and five dedicated users, granting each user `CONNECT` only on its own database (`REVOKE CONNECT ... FROM PUBLIC`).

## Decision

We will run **one Postgres 16 server** with **one isolated database and dedicated user per service** (`events`, `inventory`, `booking`, `payments`, `tickets`).

## Consequences

* **Positive (+):**
  * Strictly enforces logical data ownership—no service can connect to or query another service's database.
  * Significantly lower RAM footprint locally and on the self-hosted server.
  * Simpler nightly backups (`backup-postgres.sh`).
* **Negative (−):**
  * Shared CPU, memory, and disk I/O across all five databases.
  * Postgres itself is a single failure domain (if the container stops, all stateful services are affected simultaneously).