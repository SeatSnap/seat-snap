# Definition of Done

A task, feature, or document is **Done** only when all of the following are true:

- **Branch & PR workflow:** Changes were made on a dedicated branch created from the latest `dev`, committed with your own name/email using Conventional Commits (`type(area): description`), and opened as a small PR into `dev` with `Closes #<issue>` linked.
- **Automated checks pass:** All CI checks (`lint`, `test`, `contract`, `build`, `smoke`) are green on the pull request.
- **Peer reviewed:** At least one teammate (including the code owner, when applicable) has approved the PR with substantive review comments (no bare "LGTM").
- **Tests & contracts updated:** Unit/integration tests cover the change, and if an API changed, `make contracts` was run and the updated `contracts/*.json` files were committed.
- **Merged & verified on staging:** The PR is squash-merged into `dev`, promoted to `staging` (via merge commit), and verified working at `https://staging.seatsnap.kraytclaw.com`.
- **No secrets leaked:** No passwords, tokens, or `.env` files are committed to Git.
- **Documentation in sync:** Any change affecting architecture, endpoints, or data ownership is reflected in `docs/design/design-document.md`, diagrams, or ADRs.
- **Acceptance checks & evidence:** All acceptance checks for the assignment pass, and the evidence (screenshots, CI run links, or command outputs) is recorded in `docs/reports/aN.md`.
- **Board updated:** The corresponding GitHub Projects card has been moved to **Done**.