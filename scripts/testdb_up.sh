#!/usr/bin/env bash
# Starts the disposable test Postgres (docker-compose.yml: postgres-test) and
# waits for it to be healthy. Runs on port 5433 with an in-memory (tmpfs)
# data dir — separate instance, port, and DB name from the real dev DB, and
# nothing here survives a container restart.
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose up -d postgres-test

cid=$(docker compose ps -q postgres-test)
echo -n "waiting for postgres-test to be healthy"
until [ "$(docker inspect -f '{{.State.Health.Status}}' "$cid")" = "healthy" ]; do
    echo -n "."
    sleep 1
done
echo " ready"
echo "DATABASE_URL=postgresql+asyncpg://orchestrator:orchestrator@localhost:5433/orchestrator_test"
