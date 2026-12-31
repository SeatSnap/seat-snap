# ADR-001: Service Boundaries

* **Status:** Accepted
* **Date:** 2026-12-30
* **Co-authors:** @TeoDoraA11 (PM), @mihneabrb (BE1), @ssebi02 (BE2)

## Context

SeatSnap sells concert tickets and must handle a high-contention flash sale where many users attempt to buy the exact same seats at once. At the same time, it needs to support fast concert browsing/search, mock payment processing, and unique ticket issuance within a 4-week university team project. Two people can never buy the same seat, and each team member needs clear code ownership.

## Options Considered

1. **Modular monolith:** A single FastAPI application and a single shared database schema.
   * Simpler to deploy and run locally initially.
   * Harder to enforce strict data isolation and independent scaling between read-heavy search and write-heavy flash-sale seat holds.
2. **Six microservices by bounded context:** Separate FastAPI services (`gateway`, `events`, `inventory`, `booking`, `payments`, `tickets`), each owning its own database/schema.
   * Mirrors the real-world scaling and reliability boundaries of a ticketing system.
   * Aligns cleanly with the team's `CODEOWNERS` split.

## Decision

We will build SeatSnap as **six small microservices** (`gateway`, `events`, `inventory`, `booking`, `payments`, `tickets`), plus a React `frontend`. Each service owns its own bounded context and data store, and no service queries another service's database directly.

## Consequences

* **Positive (+):**
  * Clear team ownership and reduced merge conflicts across `services/`.
  * Read-heavy browsing/search (`events`) is decoupled from transactional seat holds (`inventory`).
  * Services can be built, tested, and scaled independently.
* **Negative (−):**
  * Multi-step checkout cannot use a single ACID database transaction and requires a saga with compensations.
  * More moving parts for local development, CI/CD, and observability.