#!/usr/bin/env bash
# Moves a database built before the owner-role split (#189) to the split: core_owner owns the
# core schema, core_app serves and owns nothing (SEC-25, NFR-09). Run it once per existing
# stack, by hand, before the first start on the new images. Nothing runs it for you.
#
#   export CORE_OWNER_DB_PASSWORD=<the value in the stack's .env>
#   bash infra/postgres/move-to-owner-role.sh <compose project>           dry run: rolls back
#   bash infra/postgres/move-to-owner-role.sh <compose project> --apply   commits
#
# The stack's postgres must run and its core must be stopped. The script names its target and
# refuses to guess: no default project, no object that a role other than core_app owns.
#
# It changes roles, ownership, and grants only, in one transaction:
# - creates the role core_owner when it is missing and gives it the password, on every run;
# - moves everything core_app owns to core_owner: the schema, tables, sequences, functions;
# - grants core_app USAGE on the schema and, on each table it moved, the rights the migration
#   core_app_grants gives: SELECT and INSERT on audit_log, row rights on the others.
# It removes no row, table, or volume. On a database already moved, or a new one, it moves
# nothing. Prove the result with infra/postgres/verify-roles.sh once the stack runs again.
#
# The password reaches psql as a client variable and enters the SQL as :'name', which psql
# quotes as a literal. The heredoc is quoted: the shell expands nothing inside it.
set -euo pipefail

usage() {
  echo "usage: CORE_OWNER_DB_PASSWORD=<password> bash infra/postgres/move-to-owner-role.sh <compose project> [--apply]" >&2
  exit 2
}

project=""
finish=ROLLBACK
for arg in "$@"; do
  case "$arg" in
    --apply) finish=COMMIT ;;
    -*) usage ;;
    *) [ -z "$project" ] || usage; project="$arg" ;;
  esac
done
[ -n "$project" ] || usage
if [ -z "${CORE_OWNER_DB_PASSWORD:-}" ]; then
  echo "Set CORE_OWNER_DB_PASSWORD to the value in the stack's .env." >&2
  exit 2
fi
export CORE_OWNER_DB_PASSWORD

running() {
  docker ps -q --filter "label=com.docker.compose.project=$project" \
    --filter "label=com.docker.compose.service=$1"
}

postgres=$(running postgres)
if [ "$(wc -w <<<"$postgres")" -ne 1 ]; then
  echo "Compose project '$project' needs exactly one running postgres container; found $(wc -w <<<"$postgres")." >&2
  exit 1
fi
if [ -n "$(running core)" ]; then
  echo "Core runs in compose project '$project'. Stop it first; the move locks its tables." >&2
  exit 1
fi

echo "Target: compose project '$project', postgres container $postgres."
echo "Plan: give core_owner the password, move what core_app owns in the core schema to"
echo "      core_owner, grant core_app its rights. No row, table, or volume is removed."
if [ "$finish" = COMMIT ]; then echo "Mode: apply."; else echo "Mode: dry run; the transaction rolls back."; fi

# The database and its superuser come from the container's own environment.
if ! docker exec -i -e CORE_OWNER_DB_PASSWORD "$postgres" sh -c \
  'exec psql -q -v ON_ERROR_STOP=1 -v core_owner_password="$CORE_OWNER_DB_PASSWORD" -v finish="$0" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"' \
  "$finish" <<'SQL'
BEGIN;

-- Refuse a wrong target before anything changes.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_namespace WHERE nspname = 'core') THEN
    RAISE EXCEPTION 'no core schema in database "%": wrong target', current_database();
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'core_app') THEN
    RAISE EXCEPTION 'no role core_app on this server: wrong target';
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'core_owner') THEN
    RAISE NOTICE 'role core_owner exists; it takes the password given';
  ELSE
    CREATE ROLE core_owner LOGIN;
    RAISE NOTICE 'role core_owner: new, with the password given';
  END IF;
END
$$;

ALTER ROLE core_owner LOGIN PASSWORD :'core_owner_password';

DO $$
DECLARE
  -- The tables of the migration core_app_grants. A table that a later migration adds gets its
  -- rights from that migration.
  row_rights CONSTANT text[] := ARRAY[
    'app_settings', 'courses', 'glossary_terms', 'groups', 'learning_answers',
    'learning_attempt_questions', 'learning_course_groups', 'learning_courses',
    'learning_final_tests', 'learning_grades', 'learning_module_progress', 'learning_modules',
    'learning_questions', 'learning_slide_views', 'learning_test_attempts', 'lesson_progress',
    'lessons', 'memberships', 'modules', 'problem_reports', 'proposals', 'questions',
    'quiz_answers', 'quiz_attempts', 'topics', 'users'];
  moved_tables text[];
  owned int;
  tbl text;
  stray record;
BEGIN
  SELECT coalesce(array_agg(c.relname::text ORDER BY c.relname), '{}') INTO moved_tables
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
   WHERE n.nspname = 'core' AND c.relkind IN ('r', 'p') AND c.relowner = 'core_app'::regrole;
  SELECT count(*) INTO owned FROM (
    SELECT nspowner AS owner FROM pg_namespace WHERE nspname = 'core'
    UNION ALL
    SELECT c.relowner FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'core'
    UNION ALL
    SELECT p.proowner FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
     WHERE n.nspname = 'core'
  ) o WHERE o.owner = 'core_app'::regrole;

  IF owned = 0 THEN
    RAISE NOTICE 'core_app owns nothing in the core schema: nothing to move';
  ELSE
    -- Ownership only: no row moves. This covers the schema, tables, indexes, sequences,
    -- functions, and types.
    REASSIGN OWNED BY core_app TO core_owner;
    RAISE NOTICE 'the core schema and its objects (%, of them % tables) pass from core_app to core_owner',
      owned, cardinality(moved_tables);
  END IF;

  GRANT USAGE ON SCHEMA core TO core_app;
  FOREACH tbl IN ARRAY moved_tables LOOP
    IF tbl = 'audit_log' THEN
      EXECUTE format('GRANT SELECT, INSERT ON core.%I TO core_app', tbl);
    ELSIF tbl = ANY (row_rights) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON core.%I TO core_app', tbl);
    ELSIF tbl <> 'alembic_version' THEN
      RAISE NOTICE 'core.% is unknown to this script: moved, and closed to core_app', tbl;
    END IF;
  END LOOP;

  -- Whatever another role owns stays as it is, and the whole move with it.
  FOR stray IN
    SELECT o.name, o.owner::regrole::text AS owner FROM (
      SELECT 'the core schema' AS name, nspowner AS owner FROM pg_namespace WHERE nspname = 'core'
      UNION ALL
      SELECT 'core.' || c.relname, c.relowner FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'core'
      UNION ALL
      SELECT p.oid::regprocedure::text, p.proowner FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'core'
    ) o WHERE o.owner <> 'core_owner'::regrole ORDER BY o.name LIMIT 1
  LOOP
    RAISE EXCEPTION '% belongs to %; this script moves only what core_app owns. Nothing changed.',
      stray.name, stray.owner;
  END LOOP;
  RAISE NOTICE 'core_owner owns the core schema and every object in it';
END
$$;

:finish;
SQL
then
  echo "Stopped: the transaction rolled back and nothing changed." >&2
  exit 1
fi

if [ "$finish" = COMMIT ]; then
  echo "Committed. Start the stack; core migrates as core_owner. Then run infra/postgres/verify-roles.sh."
else
  echo "Dry run done: nothing changed. Run again with --apply to commit."
fi
