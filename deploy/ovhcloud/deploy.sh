#!/usr/bin/env bash
# SSH target may be an alias from ~/.ssh/config. Host key must already be verified.
set -euo pipefail
if [ "$#" -ne 2 ]; then echo "Usage: $0 user@vps .env.ovhcloud" >&2; exit 2; fi
host=$1
env_file=$(realpath "$2")
[[ "$host" =~ ^[a-zA-Z0-9_@.:-]+$ && "$host" != -* ]] || { echo 'Invalid SSH target' >&2; exit 2; }
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
python3 - "$env_file" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, 'deploy/ovhcloud')
from init_env import read_env
p = Path(sys.argv[1])
if p.stat().st_mode & 0o077:
    raise SystemExit('Credentials must have mode 600')
read_env(p)
PY
ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=15)
remote=$(ssh "${ssh_opts[@]}" "$host" 'umask 077; mktemp -d /tmp/taskflow-upload.XXXXXXXX')
[[ "$remote" =~ ^/tmp/taskflow-upload\.[A-Za-z0-9]+$ ]] || exit 1
local_tmp=$(mktemp -d)
trap 'rm -rf "$local_tmp"; ssh "${ssh_opts[@]}" "$host" "rm -rf -- $remote" >/dev/null 2>&1 || true' EXIT
# Use repository files, including uncommitted implementation, but never local data/secrets.
git ls-files --cached --others --exclude-standard -z | python3 deploy/ovhcloud/source_files.py | tar --null -T - -czf "$local_tmp/source.tar.gz"
scp "${ssh_opts[@]}" "$local_tmp/source.tar.gz" "$host:$remote/source.tar.gz" >/dev/null
scp "${ssh_opts[@]}" "$env_file" "$host:$remote/runtime.env" >/dev/null
ssh "${ssh_opts[@]}" "$host" "sudo -n bash -s -- $remote" < deploy/ovhcloud/remote.sh
# TLS is verified from the operator's machine as well as the VPS.
domain=$(python3 -c 'import sys; sys.path.insert(0,"deploy/ovhcloud"); from init_env import read_env; print(read_env(sys.argv[1])["TASKFLOW_DOMAIN"])' "$env_file")
python3 deploy/ovhcloud/smoke.py "https://$domain"
