#!/usr/bin/env bash
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo 'Run through root or passwordless sudo' >&2; exit 1; }
upload=$1
command -v docker >/dev/null || { echo 'Install Docker Engine and the Compose plugin first; see docs/deployment/DEPLOYMENT.md' >&2; exit 1; }
docker compose version >/dev/null
command -v python3 >/dev/null
command -v flock >/dev/null
mkdir -p /opt/taskflow/releases /etc/taskflow
chmod 700 /etc/taskflow
exec 9>/opt/taskflow/deploy.lock
flock -n 9 || { echo 'Another deployment is in progress' >&2; exit 1; }
release=$(date -u +%Y%m%dT%H%M%SZ)-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')
path=/opt/taskflow/releases/$release
mkdir -m 700 "$path"
tar -xzf "$upload/source.tar.gz" -C "$path"
cd "$path"
python3 - "$upload/runtime.env" <<'PY'
import sys
sys.path.insert(0, 'deploy/ovhcloud')
from init_env import read_env
read_env(sys.argv[1])
PY
if [ -f /etc/taskflow/runtime.env ]; then
    cmp -s "$upload/runtime.env" /etc/taskflow/runtime.env || { echo 'Env differs from saved credentials. Update /etc/taskflow/runtime.env explicitly and securely before deployment; never regenerate secrets on redeploy.' >&2; exit 1; }
else
    install -m 600 "$upload/runtime.env" /etc/taskflow/runtime.env
fi
export TASKFLOW_IMAGE=taskflow-ovhcloud:$release
# Environment contains only validated safe tokens; do not source arbitrary shell code.
set -a
while IFS='=' read -r key value; do
    [[ -z "$key" || "$key" == \#* ]] && continue
    export "$key=$value"
done < /etc/taskflow/runtime.env
set +a
printf 'TASKFLOW_IMAGE=%s\n' "$TASKFLOW_IMAGE" > deploy/ovhcloud/.release.env
chmod 600 deploy/ovhcloud/.release.env
compose=(docker compose --project-name taskflow-ovhcloud --env-file deploy/ovhcloud/.release.env -f deploy/ovhcloud/compose.yaml)
"${compose[@]}" config --quiet
# Build and pull before stopping the sole SQLite writer. No parallel replicas.
docker build -f Dockerfile.railway -t "$TASKFLOW_IMAGE" .
"${compose[@]}" pull caddy
"${compose[@]}" stop app
if ! "${compose[@]}" up -d --wait --wait-timeout 360; then
    "${compose[@]}" logs --tail 100 >&2
    echo 'Release failed. Do not blindly roll back across migrations; see docs/deployment/DEPLOYMENT.md.' >&2
    exit 1
fi
python3 deploy/ovhcloud/smoke.py "https://$TASKFLOW_DOMAIN"
if [ -L /opt/taskflow/current ]; then
    ln -sfn "$(readlink /opt/taskflow/current)" /opt/taskflow/previous
fi
ln -sfn "$path" /opt/taskflow/current
printf 'PASS: deployed %s at https://%s\n' "$release" "$TASKFLOW_DOMAIN"
