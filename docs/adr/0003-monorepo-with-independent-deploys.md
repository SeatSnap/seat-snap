# ADR-003: One repository for the application, with independent deploys

- **Status:** proposed
- **Date:** 2026-12-30
- **Authors:** DevOps, PM

## Context

SeatSnap has six Python services, a frontend and a shared library, built by five people in four weeks. The services must stay
independent: changing one must not force us to rebuild and deploy the others. A change to an API usually touches the service, its
contract in `contracts/` and a consumer.

## Options considered

1. **One repository per service.** The strongest separation, but eight repositories to protect, wire to CI and review. A contract
   change needs several pull requests merged in the right order, and the shared library must be published and versioned.
2. **One repository, everything built and deployed together.** The simplest pipeline, but a frontend fix would rebuild and
   redeploy every service: a distributed monolith.
3. **One repository, one image per service, only changed services rebuilt.**

## Decision

Option 3. All application code lives in `seat-snap`. Each service has its own `pyproject.toml`, lock file, Dockerfile, migrations,
database and image. CI builds only the images whose files changed. `deploy-staging.yml` compares each image with the commit it was
built from, and rebuilds it only when its files differ.

Deployment configuration lives in a second repository, `deploy`, because it changes at a different speed and fewer people need to
edit it.

## Consequences

**Good**
- A service, its contract and its consumer change in one pull request.
- One set of branch rules, one CI pipeline, one board.
- A change to one service builds one image. The others keep the image they had.

**Bad**
- A change in `libs/seatsnap-common` rebuilds all six services, so the library must stay small.
- All services share one version number and are released together, even if only one image changed.
- Nothing in Git stops one service from importing another's code. Each Docker image contains only its own service and the shared
  library, so such an import fails in the `smoke` job.
- The list of files that belong to each image (`scripts/images-to-build.sh`) is part of the deploy logic: a mistake there can leave an
  old image running.
