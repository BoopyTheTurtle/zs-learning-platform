#!/usr/bin/env bash
# Proves the database roles. Run against a running, migrated stack:
#   bash infra/postgres/verify-roles.sh
# For another compose project, name it:
#   COMPOSE_PROJECT_NAME=<project> bash infra/postgres/verify-roles.sh
#
# - knowledge_ai_ro reads and cannot write (PRN-07).
# - core_owner owns the core schema and every object in it. core_app reads and appends the
#   audit log; it cannot change an entry, disable the append-only trigger, or create a table
#   (SEC-25, NFR-09).
# Each core check runs in a transaction that rolls back. The audit log gains no entry.
set -euo pipefail

psql_as() { docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -At -U "$1" -d "${POSTGRES_DB:-zs}" -c "$2"; }
run() { psql_as "$1" "$2" >/dev/null; }

# refused <role> <statement>: the database must refuse the statement for lack of rights.
refused() {
  local out
  if out=$(psql_as "$1" "BEGIN; $2; ROLLBACK" 2>&1); then
    echo "FAIL: $1 could run: $2"; exit 1
  fi
  case "$out" in
    *"permission denied"*|*"must be owner"*) ;;
    *) echo "FAIL: $1 met another error on: $2"; echo "$out"; exit 1 ;;
  esac
}

run knowledge_rw "CREATE TABLE IF NOT EXISTS knowledge._probe (id int)"
# No default privilege opens a new table to the AI role, so the probe grants its own SELECT.
run knowledge_rw "GRANT SELECT ON knowledge._probe TO knowledge_ai_ro"
run knowledge_ai_ro "SELECT count(*) FROM knowledge._probe"
if run knowledge_ai_ro "INSERT INTO knowledge._probe VALUES (1)" 2>/dev/null; then
  echo "FAIL: knowledge_ai_ro could write"; exit 1
fi
run knowledge_rw "DROP TABLE knowledge._probe"
echo "OK: knowledge_ai_ro is read-only"

owner=$(psql_as postgres "SELECT nspowner::regrole FROM pg_namespace WHERE nspname = 'core'")
if [ "$owner" != "core_owner" ]; then
  echo "FAIL: the core schema belongs to '$owner', not core_owner"; exit 1
fi
strays=$(psql_as postgres "
  SELECT count(*) FROM (
    SELECT c.relowner AS owner FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'core'
    UNION ALL
    SELECT p.proowner FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'core'
  ) o WHERE o.owner <> 'core_owner'::regrole")
if [ "$strays" != "0" ]; then
  echo "FAIL: $strays object(s) in the core schema belong to a role other than core_owner"; exit 1
fi
echo "OK: core_owner owns the core schema and its objects"

run core_app "SELECT count(*) FROM core.audit_log"
# Zero rows: each statement needs the right and writes nothing.
run core_app "BEGIN; INSERT INTO core.audit_log SELECT * FROM core.audit_log WHERE false; ROLLBACK"
run core_app "BEGIN; UPDATE core.users SET id = id WHERE false; ROLLBACK"
refused core_app "UPDATE core.audit_log SET actor = actor WHERE false"
refused core_app "DELETE FROM core.audit_log WHERE false"
refused core_app "TRUNCATE core.audit_log"
refused core_app "ALTER TABLE core.audit_log DISABLE TRIGGER audit_log_append_only"
refused core_app "ALTER TABLE core.audit_log DISABLE TRIGGER audit_log_no_truncate"
refused core_app "CREATE TABLE core._probe (id int)"
# No default privilege: a table the owner creates stays closed to core_app.
refused postgres "SET ROLE core_owner; CREATE TABLE core._probe (id int); SET ROLE core_app; SELECT * FROM core._probe"
echo "OK: core_app reads and appends the audit log and cannot change it"
