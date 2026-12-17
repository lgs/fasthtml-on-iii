#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
# Isolated and disposable; loopback-only random port and synthetic credentials.
container=$(docker run --rm -d -p 127.0.0.1::5432 -e POSTGRES_PASSWORD=isolated-test-only postgres:16-alpine)
trap 'docker rm -f "$container" >/dev/null 2>&1 || true' EXIT
port=$(docker port "$container" 5432/tcp)
for i in {1..40}; do
  if docker exec "$container" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; then break; fi
  sleep 1
done
TASKFLOW_TEST_POSTGRES_URL="postgres://postgres:isolated-test-only@$port/postgres" \
  node --import ./workers/tasks/node_modules/tsx/dist/loader.mjs --test tests/domain/postgres.test.ts
