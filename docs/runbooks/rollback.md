# Runbook: roll back production

**When:** the prod smoke test fails, or errors stay above 5% for 5 minutes after a release. Roll back first, investigate after.
**Target:** done within 10 minutes. **Who:** DevOps, with the PM informed.

Prod runs the moving image tag `:prod`. Rolling back means pointing `:prod` at an older version and redeploying. A `git revert`
in the deploy repo does **not** change the running version.

You need: [crane](https://github.com/google/go-containerregistry/tree/main/cmd/crane), a GitHub token with `write:packages`,
access to Portainer, and SSH to the server.

## 1. Choose the version

Pick the last good version from the [releases](https://github.com/SeatSnap/seat-snap/releases), then check that every image has it:

```bash
GOOD=v0.0.3    # the version to go back to
IMAGES="gateway events inventory booking payments tickets frontend"

for i in $IMAGES; do
  crane digest ghcr.io/seatsnap/seatsnap-$i:$GOOD || echo "MISSING: $i"
done
```

Stop if anything is missing, and choose another version.

## 2. Did the bad release change a database?

Compare the two versions in a clone of the app repo:

```bash
git fetch --tags
git diff --stat v<good> v<bad> -- 'services/*/migrations/versions'
```

- **No output:** go to step 3.
- **New migration files, and the good version already had migrations for that service:** the old image does not know the new
  migration. Its `migrate-<service>` container fails and the service does not start. Downgrade the database first, while the
  bad version is still deployed.

> **Downgrading deletes data** in the tables and columns the migration added. Back up first. If that data matters, fix
> forward with a new release instead.

```bash
# On the server
/opt/seatsnap-deploy/scripts/backup-postgres.sh prod

SERVICE=inventory
REVISION=0001    # the last migration of that service in the good version
C=$(docker ps -q --filter label=com.docker.compose.project=seatsnap-prod \
                 --filter label=com.docker.compose.service=$SERVICE)
docker exec "$C" alembic -c migrations/alembic.ini downgrade "$REVISION"
```

If the good version had no migrations at all for that service, skip the downgrade: the old image runs no migrations and starts normally.

## 3. Point `:prod` at the good version

```bash
echo "$GITHUB_PACKAGES_TOKEN" | crane auth login ghcr.io -u <github-user> --password-stdin

for i in $IMAGES; do
  crane tag ghcr.io/seatsnap/seatsnap-$i:$GOOD prod
done
```

## 4. Redeploy

In Portainer, open the stack `seatsnap-prod` and choose **Pull and redeploy** with **Re-pull image** on.

## 5. Check

```bash
curl -fsS https://seatsnap.kraytclaw.com/api/health

for i in $IMAGES; do    # both digests must be equal
  echo "$i $(crane digest ghcr.io/seatsnap/seatsnap-$i:prod) $(crane digest ghcr.io/seatsnap/seatsnap-$i:$GOOD)"
done
```

Tell the team which version prod runs and why. The GitHub release and git tag of the bad version stay, so note the rollback in
its release text.

## 6. Fix forward

Fix the problem through the normal path: `fix/*` → `dev` → `staging` → `master`, with a **new** `VERSION`. That release moves
`:prod` forward again.

## Staging

Do not re-tag `:staging` by hand. A release promotes whatever `:staging` points at, so prod would get images that don't match the
released commit. Revert the change in `dev` with a PR and promote again.
