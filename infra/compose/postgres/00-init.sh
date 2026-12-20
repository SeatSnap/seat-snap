#!/bin/sh
# Runs once on first start of the postgres volume.
# One database + one user per service. Each user can connect to its own DB only.
set -e
for svc in events inventory booking payments tickets; do
  upper=$(echo "$svc" | tr 'a-z' 'A-Z')
  eval "pw=\${${upper}_DB_PASSWORD}"
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres <<SQL
CREATE ROLE $svc LOGIN PASSWORD '$pw';
CREATE DATABASE $svc OWNER $svc;
REVOKE CONNECT ON DATABASE $svc FROM PUBLIC;
GRANT CONNECT ON DATABASE $svc TO $svc;
SQL
done
