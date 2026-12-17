#!/usr/bin/env bash
# Isolated real Compose/TLS gate. Never touches production volume names.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
image=${1:-taskflow-railway:pilot}
tmp=$(mktemp -d)
project=taskflow-ovh-test-$$
export TASKFLOW_IMAGE="$image" TASKFLOW_ENV_FILE="$tmp/runtime.env" TASKFLOW_DOMAIN=localhost ACME_EMAIL=test@example.test
export HTTP_BIND=127.0.0.1 HTTP_PORT=0 HTTPS_PORT=0 CADDYFILE="$tmp/Caddyfile"
python3 deploy/ovhcloud/init_env.py --domain local.example.test --email test@example.test --output "$TASKFLOW_ENV_FILE"
cat > "$CADDYFILE" <<'CADDY'
{
 admin off
}
https://localhost {
 tls internal
 reverse_proxy app:3111 {
  flush_interval -1
 }
}
CADDY
python3 - "$tmp/compose.yaml" <<'PY'
import sys
from pathlib import Path
s=Path('deploy/ovhcloud/compose.yaml').read_text()
# Remove production project/volume names and resolve the bind path via env.
s='\n'.join(line for line in s.splitlines() if not line.startswith('name:') and not line.startswith('    name:'))+'\n'
Path(sys.argv[1]).write_text(s)
PY
dc=(docker compose -p "$project" -f "$tmp/compose.yaml")
cleanup() { "${dc[@]}" down -v >/dev/null 2>&1 || true; rm -rf "$tmp"; }
trap cleanup EXIT
"${dc[@]}" config --quiet
"${dc[@]}" up -d --wait --wait-timeout 360
port=$("${dc[@]}" port caddy 443 | sed 's/.*://')
"${dc[@]}" cp caddy:/data/caddy/pki/authorities/local/root.crt "$tmp/root.crt" >/dev/null
SSL_CERT_FILE="$tmp/root.crt" python3 deploy/ovhcloud/smoke.py "https://localhost:$port"
id=$("${dc[@]}" ps -q app)
python3 - "$id" <<'PY'
import json, subprocess, sys
app=json.loads(subprocess.check_output(['docker','inspect',sys.argv[1]]))[0]
assert not app['HostConfig']['PortBindings'], app['HostConfig']['PortBindings']
print('PASS: app has no public host ports')
PY
"${dc[@]}" exec -T app python -c 'from pathlib import Path
listeners={int(x.split()[1].split(":")[1],16):x.split()[1].split(":")[0] for x in Path("/proc/net/tcp").read_text().splitlines()[1:] if x.split()[3]=="0A"}
assert listeners[49134]=="0100007F" and 3112 not in listeners, listeners
print("PASS: loopback management and absent legacy stream listener")'
# Verify persisted account/database and successful boot after container recreation.
"${dc[@]}" exec -T app python /app/db/backup.py create --store /var/lib/taskflow --output-dir /var/lib/taskflow/backups
"${dc[@]}" stop app
"${dc[@]}" up -d --force-recreate --wait --wait-timeout 360 app
SSL_CERT_FILE="$tmp/root.crt" python3 deploy/ovhcloud/smoke.py "https://localhost:$port"
printf 'PASS: isolated OVHcloud Compose HTTPS, private ports, backup and persisted restart gate\n'
