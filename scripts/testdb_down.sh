#!/usr/bin/env bash
# Stops and fully removes the test Postgres container. tmpfs storage means
# its data is already gone the moment it stops — this just cleans up the
# container itself.
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose rm -fsv postgres-test
