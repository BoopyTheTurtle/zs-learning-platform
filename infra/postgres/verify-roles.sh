#!/usr/bin/env bash
# Proves the read-only AI role cannot write (PRN-07). Run against a running stack:
#   bash infra/postgres/verify-roles.sh
set -euo pipefail

run() { docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U "$1" -d "${POSTGRES_DB:-zs}" -c "$2"; }

run knowledge_rw "CREATE TABLE IF NOT EXISTS knowledge._probe (id int)"
run knowledge_ai_ro "SELECT count(*) FROM knowledge._probe" >/dev/null
if run knowledge_ai_ro "INSERT INTO knowledge._probe VALUES (1)" 2>/dev/null; then
  echo "FAIL: knowledge_ai_ro could write"; exit 1
fi
run knowledge_rw "DROP TABLE knowledge._probe"
echo "OK: knowledge_ai_ro is read-only"
