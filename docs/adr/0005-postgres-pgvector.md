# ADR-0005: Postgres with pgvector for relational data and vector search

Status: accepted, 2026-10-26

## Context

The knowledge base needs vector and keyword search with metadata filters (version, status, classification). A separate vector database adds a component to run, secure, and back up.

## Decision

Use PostgreSQL with the pgvector extension. Dense search uses pgvector; keyword search uses Postgres full-text and trigram indexes; the service merges both with reciprocal rank fusion. Filters apply in SQL, so access rules and retrieval live in one transaction. One embeddings table exists per embedding configuration; swapping a model builds a new table and switches an alias.

## Consequences

- One datastore to secure and back up.
- Retrieval code goes behind a `Retriever` interface, so a dedicated vector store can replace pgvector without touching callers.
- pgvector index choices (HNSW, IVFFlat) need tuning if the corpus grows large.
