#!/bin/sh
set -eu
cd "$(dirname "$0")"
output=$(mktemp -d "${TMPDIR:-/tmp}/taskflow-diagrams.XXXXXX")
for f in task-command-lifecycle.dot deployment-topology.dot authenticated-sse-replay.dot; do
  dot -Tpng -Gdpi=170 "$f" -o "$output/${f%.dot}.png"
done
printf '%s\n' "$output"
