#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
iii_bin=$(command -v iii) || { echo 'iii must be on PATH' >&2; exit 1; }
engine=ws://127.0.0.1:49134
version=$("$iii_bin" --version)
case "$version" in
    0.26.*) compose_file=worker-compose.yaml ;;
    0.27.*)
        # Keep the Cloud manifest and lock untouched and every other worker pinned.
        compose_file=.taskflow-local.iii-0.27.yaml
        tmp=$(mktemp -d)
        trap 'rm -rf -- "$tmp"' EXIT
        trap 'exit 1' HUP INT TERM
        cp worker-compose.yaml worker-compose.lock "$tmp/"
        if ! patch --batch --forward --fuzz=0 -s -d "$tmp" -p1 < deploy/iii-0.27-local.patch; then
            echo 'Cannot apply the iii 0.27 local overlay; review deploy/iii-0.27-local.patch against the manifest and lock.' >&2
            exit 1
        fi
        install -m 0600 "$tmp/worker-compose.lock" "${compose_file%.yaml}.lock"
        install -m 0600 "$tmp/worker-compose.yaml" "$compose_file"
        rm -rf -- "$tmp"
        trap - EXIT HUP INT TERM
        ;;
    *) echo "Unsupported local iii version: $version (expected 0.26.x or 0.27.x)" >&2; exit 1 ;;
esac

attempt=0
until "$iii_bin" call engine::workers::list --engine "$engine" >/dev/null 2>&1; do
    attempt=$((attempt + 1))
    if [ "$attempt" -ge 30 ]; then
        echo 'iii engine did not become ready within 30 attempts' >&2
        exit 1
    fi
    sleep 1
done
exec "$iii_bin" compose --namespace default --engine "$engine" --up --frozen --file "$compose_file"
