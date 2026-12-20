## Release
**Version:** `vX.Y.Z`  <!-- must match the `VERSION` file; the tag must not already exist -->

**From:** `staging`  →  **To:** `master`

## Changelog
<!-- User-facing summary. GitHub will also generate notes with `gh release create --generate-notes`. -->
### Added
-
### Changed
-
### Fixed
-

## Release checklist
- [ ] `VERSION` file bumped to the version above
- [ ] Tag `vX.Y.Z` does not exist yet
- [ ] Staging is running the commit being released (`# source-commit:` in `envs/staging/docker-compose.yml` matches)
- [ ] All required checks green (`ci / *`, `branch-policy`)
- [ ] Staging smoke test passed
- [ ] DB migrations reviewed (backwards compatible / rollback plan noted)
- [ ] Rollback plan understood: `git revert` the deploy commit in `seatsnap-deploy` (`docs/runbooks/rollback.md`)
- [ ] Approved by PM and DevOps (2 approvals)

## After merge
- [ ] `release.yml` re-tagged images as `vX.Y.Z` and created the GitHub Release
- [ ] Prod smoke test `https://seatsnap.<DOMAIN>/api/health` OK
- [ ] UI footer shows the new version
