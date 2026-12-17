#!/usr/bin/env bash
# Run from repo root with a built image and the locked UI dev environment.
set -euo pipefail
image=${1:-taskflow-railway:pilot}
root=$(pwd)
prefix=taskflow-gate-$$
artifacts=$(mktemp -d /tmp/taskflow-gate.XXXXXX)
chmod 700 "$artifacts"
cleanup() {
  docker stop --time 30 "$prefix-tls" "$prefix" "$prefix-restored" >/dev/null 2>&1 || true
  docker rm "$prefix-tls" "$prefix" "$prefix-restored" >/dev/null 2>&1 || true
  docker volume rm "$prefix-data" "$prefix-restore" >/dev/null 2>&1 || true
}
trap cleanup EXIT
python3 - "$artifacts" <<'PY'
import os,secrets,sys
from pathlib import Path
path = Path(sys.argv[1])/'runtime.env'
fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:
 for k,v in {'PORT':'3111','TASKFLOW_SESSION_SECRET':secrets.token_urlsafe(48),
             'TASKFLOW_INVITE_SECRET':secrets.token_urlsafe(48),
             'TASKFLOW_ADMIN_EMAIL':'stage-owner@example.test',
             'TASKFLOW_ADMIN_PASSWORD':secrets.token_urlsafe(24)}.items():f.write(k+'='+v+'\n')
PY
cat > "$artifacts/Caddyfile" <<'EOF'
{
 admin off
 auto_https disable_redirects
}
https://localhost:8443 {
 tls internal
 reverse_proxy 127.0.0.1:3111
}
EOF
docker run -d --name "$prefix" --memory 1g --memory-swap 1g --env-file "$artifacts/runtime.env" \
  --mount source="$prefix-data",target=/var/lib/taskflow \
  --mount type=bind,source="$root/tests",target=/app/tests,readonly \
  -p 127.0.0.1::3111 -p 127.0.0.1::8443 "$image" >/dev/null
docker run -d --name "$prefix-tls" --network container:"$prefix" \
  --mount type=bind,source="$artifacts/Caddyfile",target=/etc/caddy/Caddyfile,readonly caddy:2.8.1-alpine >/dev/null
port=$(docker port "$prefix" 8443/tcp | cut -d: -f2)
base=https://localhost:$port
for attempt in $(seq 1 60); do
  if curl -kfSs "$base/readyz" > "$artifacts/ready.json"; then break; fi
  if [ "$attempt" -eq 60 ]; then docker logs --tail 60 "$prefix"; exit 1; fi
  sleep 3
done
# Check that management is private and the legacy stream listener is absent.
docker exec "$prefix" python -c 'from pathlib import Path
listeners={int(x.split()[1].split(":")[1],16):x.split()[1].split(":")[0] for x in Path("/proc/net/tcp").read_text().splitlines()[1:] if x.split()[3]=="0A"}
assert listeners[49134]=="0100007F" and 3112 not in listeners, listeners
assert listeners[3111]=="00000000", listeners
print("PASS: private management, absent legacy stream listener and public HTTP listener")'
# Public ingress must have no generic invocation or private state endpoints.
for path in /ws /invoke /engine/functions/invoke /database/query /auth/state/get /tasks/dispatch /audit/record; do
  status=$(curl -ksS -o /dev/null -w '%{http_code}' "$base$path")
  [ "$status" = 404 ] || { echo "Unexpected public control-plane route: $path ($status)"; exit 1; }
  status=$(curl -ksS -X POST -H 'Content-Type: application/json' -d '{}' -o /dev/null -w '%{http_code}' "$base$path")
  [ "$status" = 404 ] || { echo "Unexpected public POST control-plane route: $path ($status)"; exit 1; }
done
(
 cd workers/ui
 uv run --locked --group dev python ../../tools/pilot_browser.py --base-url "$base" \
   --env-file "$artifacts/runtime.env" --allow-local-tls --retain-tasks --accounts-output "$artifacts/accounts.json"
)
# Live integration and DLQ tests run inside the private container network.
docker exec "$prefix" sh -c 'apt-get update -qq && apt-get install -y --no-install-recommends curl >/dev/null'
docker exec --workdir /app/workers/ui --env PYTHONPATH=src --env III_URL=ws://127.0.0.1:49134 \
  --env TASKFLOW_BASE_URL=http://127.0.0.1:3111 "$prefix" \
  uv run --locked --group dev python -m pytest -c /app/tests/pytest.ini \
  /app/tests/test_engine_integration.py /app/tests/test_queue_dlq.py -q -m engine -p no:cacheprovider
archive=$(docker exec "$prefix" python /app/db/backup.py create --store /var/lib/taskflow --output-dir /var/lib/taskflow/backups | tail -1)
docker cp "$prefix:$archive" "$artifacts/restore.tar.gz"
docker run --rm --entrypoint python \
  --mount type=bind,source="$artifacts/restore.tar.gz",target=/backup.tar.gz,readonly \
  --mount type=volume,source="$prefix-restore",target=/var/lib/taskflow,volume-nocopy "$image" \
  /app/db/backup.py restore --archive /backup.tar.gz --destination /var/lib/taskflow
# Recreate rather than reuse the old container: sessions/queue caches start fresh.
docker stop --time 30 "$prefix-tls" "$prefix" >/dev/null
docker run -d --name "$prefix-restored" --memory 1g --memory-swap 1g --env-file "$artifacts/runtime.env" \
  --mount source="$prefix-restore",target=/var/lib/taskflow \
  -p 127.0.0.1::3111 -p 127.0.0.1::8443 "$image" >/dev/null
docker rm "$prefix-tls" >/dev/null
docker run -d --name "$prefix-tls" --network container:"$prefix-restored" \
  --mount type=bind,source="$artifacts/Caddyfile",target=/etc/caddy/Caddyfile,readonly caddy:2.8.1-alpine >/dev/null
port=$(docker port "$prefix-restored" 8443/tcp | cut -d: -f2)
base=https://localhost:$port
for attempt in $(seq 1 60); do
  if curl -kfSs "$base/readyz" >/dev/null; then break; fi
  if [ "$attempt" -eq 60 ]; then docker logs --tail 60 "$prefix-restored"; exit 1; fi
  sleep 3
done
(
 cd workers/ui
 uv run --locked --group dev python ../../tools/pilot_restore_browser.py --base-url "$base" \
   --accounts "$artifacts/accounts.json" --allow-local-tls
)
printf 'PASS: pilot release gate; private restore evidence in %s\n' "$artifacts"
