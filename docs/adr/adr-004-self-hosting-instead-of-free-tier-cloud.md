# ADR-004: Self-Hosting Instead of Free-Tier Cloud

* **Status:** Proposed (pending teacher confirmation)
* **Date:** 2026-12-30
* **Co-authors:** @TeoDoraA11 (PM), @ClauPan (DevOps)

## Context

Running SeatSnap's full stack—six FastAPI services, React/NGINX frontend, Postgres, Redpanda, Valkey, OpenSearch, Keycloak (Week 4), and the Grafana observability stack (Prometheus, Loki, Tempo, Alertmanager, Alloy)—requires significant memory and persistent uptime. Most free-tier cloud plans impose strict RAM caps, container sleep timers, or short trial limits.

## Options Considered

1. **Free-tier cloud hosting:** Deploy services across free-tier PaaS or cloud VMs.
   * No home hardware required, but high risk of out-of-memory crashes (especially OpenSearch/Redpanda), cold starts during demos, and unexpected billing.
2. **Self-hosted server:** Run Docker Compose via Portainer and Caddy (auto HTTPS) on a team-managed server, adding k3d in Week 3.
   * Aligns closely with step 3 of the assignment's fallback ladder.

## Decision

We will **self-host** staging (`staging.seatsnap.kraytclaw.com`), production (`seatsnap.kraytclaw.com`), and observability (`grafana.seatsnap.kraytclaw.com`) on our own server, subject to teacher approval.

## Consequences

* **Positive (+):**
  * Predictable zero-cost hosting with enough RAM/CPU to run staging, production, and full observability simultaneously.
  * No cold starts or free-tier sleep delays during live demos.
* **Negative (−):**
  * The home server is a single point of failure (power outages, home internet, hardware).
  * Requires nightly Postgres backups, clear restart runbooks (`scripts/restart-env.sh`), and explicit approval from the teacher.