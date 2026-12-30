# ADR-004: Self-host on our own server instead of free-tier cloud

- **Status:** proposed, waiting for the teacher's approval
- **Date:** 2026-12-30
- **Authors:** DevOps, PM

## Context

The assignment suggests free cloud tiers. Each SeatSnap environment needs PostgreSQL, Redpanda, Valkey, OpenSearch, six services and
NGINX. We estimate 3.5–4 GB of memory per environment, and we want two environments plus observability. A team member has a home
server that is always on.

## Options considered

1. **Free-tier cloud services** (Cloudflare Pages, Render, Aiven, Grafana Cloud). No hardware to look after, but the stack is spread
   over four providers with different limits, and staging and prod would compete for the same free quota.
2. **Paid cloud virtual machine.** Closest to a real company setup, but it costs money every month for a student project.
3. **Our own server,** with Docker Compose stacks managed by Portainer, and Caddy for HTTPS.

## Decision

Option 3. Staging and prod are two separate Portainer stacks on the same server, each with its own networks, volumes and passwords.
Observability is a third stack that both use. Only NGINX and Grafana publish a port, on localhost, and Caddy exposes them on
subdomains.

This differs from the assignment in these ways:
- "Free-tier usage vs limits" becomes "server resource usage vs capacity".
- The staging environment replaces a preview per pull request.
- The cost model still estimates what a public cloud would cost.

## Consequences

**Good**
- Staging and prod run the same images and nearly the same configuration as a laptop.
- No sleeping services and no quota that can run out during a demo.
- We control the broker and database, so we can stop or slow them for the chaos experiments.

**Bad**
- One server, one power line and one internet connection: if any of them fails, everything is down, including monitoring.
- Staging and prod share CPU, memory and disk. A load test on staging can slow prod.
- We do the patching and backups ourselves. The nightly database dumps are on the same machine, so they do not protect against losing
  the disk.
- No automatic scaling. We show scaling on a local Kubernetes cluster instead.
