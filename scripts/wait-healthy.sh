#!/bin/sh
# Wait until the stack answers through the frontend (which depends on every service).
URL="${1:-http://localhost:8080/api/health}"
for i in $(seq 1 90); do
  if curl -fs "$URL" >/dev/null; then echo "stack is healthy"; exit 0; fi
  sleep 2
done
echo "stack did not become healthy: $URL" >&2
exit 1
