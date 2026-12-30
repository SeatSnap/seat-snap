# ADR-003: Monorepo with Independent Deploys

* **Status:** Accepted
* **Date:** 2026-12-30
* **Co-authors:** @TeoDoraA11 (PM), @ClauPan (DevOps)

## Context

A 5-person student team is maintaining six Python services, a React frontend, a shared library (`libs/seatsnap-common`), OpenAPI contracts (`contracts/`), documentation (`docs/`), and server deployment configurations. We need a repository layout that keeps day-to-day collaboration simple without turning the system into a tightly coupled build monolith.

## Options Considered

1. **Polyrepo (one repository per service):** Seven or more separate Git repositories.
   * Strong isolation per repo, but cross-service PRs, shared library updates, and OpenAPI contract verification become slow and error-prone for a small team.
2. **Single monorepo for everything (app code + server configs):** All code and production deployment files live in one repo.
   * Easy to browse, but every server/observability tweak risks triggering application CI pipelines.
3. **App monorepo (`seat-snap`) + separate `deploy` repo:** All application code, contracts, libs, tests, and docs live in `seat-snap` with path-filtered CI/CD, while server configs and observability live in `deploy`.

## Decision

We will use a **monorepo (`seat-snap`) for all application code** with path-filtered CI (`dorny/paths-filter`) so only changed services are built and tested, paired with a **separate `deploy` repository** for environment Compose files, server settings, and observability stacks.

## Consequences

* **Positive (+):**
  * Atomic cross-service pull requests and straightforward contract testing (`make contracts`).
  * Shared tooling (`Makefile`, `libs/seatsnap-common`, `CODEOWNERS`) lives in one place.
  * Server configuration changes in `deploy` do not re-run application tests.
* **Negative (−):**
  * Requires properly maintained path filters in GitHub Actions so CI stays fast.
  * Deployment promotion relies on a cross-repo token/commit reference (`# source-commit:`).