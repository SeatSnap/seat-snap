## Promotion
<!-- dev → staging  OR  staging → master. Source branch must be the previous branch (enforced by `branch-policy`). -->
**From:** `dev` / `staging`  →  **To:** `staging` / `master`

> Merge with **"Create a merge commit"** (not squash) once CI is green.

## Included PRs
<!-- One line per PR merged since the last promotion. `gh pr list --state merged --base dev` helps. -->
- [ ] #
- [ ] #
- [ ] #

## Staging check
<!-- For dev → staging: confirm CI is green on dev. For staging → master: confirm staging was verified. -->
- [ ] CI is green on the source branch
- [ ] `https://staging.seatsnap.<DOMAIN>/api/health` returns OK
- [ ] Included features manually checked on staging
- [ ] No pending migrations that need manual steps (or noted below)

## Notes / risks
<!-- Migrations, config/env var changes, known issues. Write "none" if none. -->
