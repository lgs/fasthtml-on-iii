#!/bin/sh
set -eu
iii_bin="$HOME/.local/bin/iii"
attempt=0
until "$iii_bin" call engine::workers::list --engine ws://127.0.0.1:49134 >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
        echo 'iii engine did not become ready within 30 attempts' >&2
        exit 1
    fi
    sleep 1
done
exec "$iii_bin" compose --namespace default --engine ws://127.0.0.1:49134 --up --frozen --file worker-compose.yaml
