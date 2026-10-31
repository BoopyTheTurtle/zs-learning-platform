#!/usr/bin/env bash
# Seed the TCCC course from the 16 published decks (idempotent). Run it after
# `python -m app.tools.bulk_ingest ingest "docs/TCCC Modules LV" --as owner1 --language lv`.
# It runs inside the core container, so it works in closed mode where no port is published.
# Usage: bash scripts/seed-tccc.sh [instructor login, default instructor1]
set -euo pipefail
cd "$(dirname "$0")/.."

user="${1:-instructor1}"
compose=(docker compose)
[ -z "${ZS_COMPOSE_FILES:-}" ] || compose=(docker compose ${ZS_COMPOSE_FILES})

"${compose[@]}" exec -T -e ZS_PASSWORD="${ZS_PASSWORD:-}" core sh -c \
  '[ -n "$ZS_PASSWORD" ] || export ZS_PASSWORD="$DEV_USER_PASSWORD"
   uv run --no-dev python -m app.seed_tccc --as "$0" --core-url http://localhost:8001 --knowledge-url http://knowledge:8002' \
  "$user"
