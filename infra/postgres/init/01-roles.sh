#!/bin/bash
# Runs once on first database start. Creates schemas and the roles that enforce
# "AI reads, humans write" at the database level (ADR-0003).
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE ROLE core_app          LOGIN PASSWORD '${CORE_DB_PASSWORD}';
CREATE ROLE knowledge_rw      LOGIN PASSWORD '${KNOWLEDGE_RW_DB_PASSWORD}';
CREATE ROLE knowledge_ai_ro   LOGIN PASSWORD '${KNOWLEDGE_AI_RO_DB_PASSWORD}';

CREATE SCHEMA core      AUTHORIZATION core_app;
CREATE SCHEMA knowledge AUTHORIZATION knowledge_rw;

-- The retrieval path reads; it never writes. It holds no grant on the base tables: a migration
-- grants SELECT on each view it may read, one by one (ticket 33), so a new table stays closed
-- until someone opens it on purpose.
GRANT USAGE ON SCHEMA knowledge TO knowledge_ai_ro;

-- No service may create objects in the shared public schema or use another service's schema.
-- Knowledge needs USAGE on public only to name the pgvector type and operators installed there.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO knowledge_rw, knowledge_ai_ro;
SQL
