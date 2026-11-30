#!/bin/bash
# Runs once on first database start. Creates schemas and the roles that enforce
# "AI reads, humans write" at the database level (ADR-0003).
#
# Passwords reach psql as client variables and enter the SQL as :'name', which psql quotes as a
# literal, so a quote in a password cannot break a statement. The heredoc is quoted: the shell
# expands nothing inside it.
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
  -v core_owner_password="$CORE_OWNER_DB_PASSWORD" \
  -v core_password="$CORE_DB_PASSWORD" \
  -v knowledge_rw_password="$KNOWLEDGE_RW_DB_PASSWORD" \
  -v knowledge_ai_ro_password="$KNOWLEDGE_AI_RO_DB_PASSWORD" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE ROLE core_owner        LOGIN PASSWORD :'core_owner_password';
CREATE ROLE core_app          LOGIN PASSWORD :'core_password';
CREATE ROLE knowledge_rw      LOGIN PASSWORD :'knowledge_rw_password';
CREATE ROLE knowledge_ai_ro   LOGIN PASSWORD :'knowledge_ai_ro_password';

-- core_owner owns the core schema and runs core's migrations; it serves no request.
-- core_app serves. It owns nothing, so it cannot alter a table or disable the audit log's
-- append-only trigger (SEC-25). It holds no grant on any table here: a migration grants each
-- table's rights, one by one, so a new table stays closed until someone opens it on purpose.
CREATE SCHEMA core      AUTHORIZATION core_owner;
CREATE SCHEMA knowledge AUTHORIZATION knowledge_rw;
GRANT USAGE ON SCHEMA core TO core_app;

-- The retrieval path reads; it never writes. It holds no grant on the base tables: a migration
-- grants SELECT on each view it may read, one by one (ticket 33), so a new table stays closed
-- until someone opens it on purpose.
GRANT USAGE ON SCHEMA knowledge TO knowledge_ai_ro;

-- No service may create objects in the shared public schema or use another service's schema.
-- Knowledge needs USAGE on public only to name the pgvector type and operators installed there.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO knowledge_rw, knowledge_ai_ro;
SQL
