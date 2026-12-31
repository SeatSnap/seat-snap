# Changelog

All notable changes are listed here, built from Conventional Commits.

## [Unreleased]

## [0.1.0] - 2026-12-31

First release with real booking logic: seats can be listed, held, confirmed, released and booked through the service APIs.

**Not yet usable from the website.** The gateway does not forward to booking or inventory, the UI is still a placeholder and the seed script adds no data. Payment, cancellation and tickets are not built.

### Added

- Inventory: list an event's seats with their status and price, and an internal endpoint to set the sale start and add seats.
- Inventory: hold seats for 5 minutes (all or none), then confirm or release them. Two requests cannot get the same seat, and expired holds are released automatically.
- Booking: create a booking, which holds its seats in inventory, and read your own booking. Retrying with the same `Idempotency-Key` does not create a second booking. Until login exists, the user is taken from the `X-User-Id` header without any check.
- Booking: publishes a `booking.created` message to Kafka. If Kafka is down the message is lost (only logged).
- Database migrations for inventory and booking.
- Shared library: one error format and a correlation id (used by inventory and booking), and a client for calls between services with a 2-second timeout.
- Integration tests for the running stack (`make test-integration`, CI job `integration`). They currently check only the health and event list endpoints.
- Scheduled online check of staging and production every 30 minutes, with a team chat alert on failure. It starts once it is on `master`. Keep its synthetic booking switched off: it needs pay and cancel endpoints that do not exist yet.
- Documentation: README, design document, service and message contracts, failure analysis, ADR-001 to ADR-005, definition of done and a production rollback runbook. The design documents describe the target system, not only what is built.

### Changed

- CI and `make` use Python 3.12, the same version as the Docker images.
- CI also runs the shared library tests, and the contract tests run against real databases.
- The published API contracts for inventory and booking describe the new endpoints.

### Fixed

- Staging deploys now rebuild every image that differs from the commit being promoted, not only the ones touched by the latest push.
- `make up-obs` creates a separate observability network for staging and for production.
- Health checks in the local stack and CI use service names instead of `localhost`, which can resolve to an IPv6 address where the frontend does not listen.

## [0.0.3] - 2026-12-21

No functional changes compared with 0.0.2.

### Changed

- `VERSION` set to 0.0.3. This was the first successful production release after 0.0.0, so it is the release that shipped the 0.0.1 changes.

## [0.0.2] - 2026-12-21

No changes: the tag points to the same commit as 0.0.1. There is no GitHub release for it.

## [0.0.1] - 2026-12-21

Tagged only: there is no GitHub release, `VERSION` still read 0.0.0, and the production release run for this commit failed.

### Added

- The frontend forwards browser telemetry sent to `/collect` to Grafana Alloy.

### Changed

- Local Valkey evicts only keys that have an expiry time (`volatile-lru`), matching the server.
- Local events service takes the same OpenSearch settings as on the server.
- Code owners updated to the team's GitHub accounts.

## [0.0.0] - 2026-12-20

Project base and delivery pipeline. The services contain no business logic yet.

### Added

- Monorepo with six FastAPI services (gateway, events, inventory, booking, payments, tickets), each with health endpoints, and a shared library.
- Placeholder frontend served by NGINX, which forwards `/api` to the gateway.
- Stub `GET /events` on the gateway that returns an empty list.
- Local stack with Docker Compose: PostgreSQL (one database per service), Redpanda, Valkey, OpenSearch and Keycloak. The seed script is a placeholder.
- `make` commands to start, stop, test and seed the stack.
- OpenAPI contracts for all services.
- CI: lint, tests, contract tests, image builds and a smoke test.
- Delivery: `dev` to `staging` builds the images and deploys staging; `staging` to `master` re-tags the same images and deploys production.
- Branch rules, code owners, and issue and pull request templates.

[Unreleased]: https://github.com/SeatSnap/seat-snap/compare/v0.1.0...dev
[0.1.0]: https://github.com/SeatSnap/seat-snap/compare/v0.0.3...v0.1.0
[0.0.3]: https://github.com/SeatSnap/seat-snap/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/SeatSnap/seat-snap/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/SeatSnap/seat-snap/compare/v0.0.0...v0.0.1
[0.0.0]: https://github.com/SeatSnap/seat-snap/releases/tag/v0.0.0
