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

-- The retrieval path reads; it never writes.
GRANT USAGE ON SCHEMA knowledge TO knowledge_ai_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA knowledge TO knowledge_ai_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE knowledge_rw IN SCHEMA knowledge
  GRANT SELECT ON TABLES TO knowledge_ai_ro;

-- No service may use the shared public schema or another service's schema.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SQL
