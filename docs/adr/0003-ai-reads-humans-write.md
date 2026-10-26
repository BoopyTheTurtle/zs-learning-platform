# ADR-0003: AI reads; humans write

Status: accepted, 2026-10-26

## Context

Principle 4 forbids AI from publishing or changing approved content, finalizing assessments, changing access rights, or imposing adverse measures.

## Decision

AI components get read access only. Four mechanisms enforce it:

1. The retrieval path in `knowledge` connects with the Postgres role `knowledge_ai_ro` (`SELECT` only).
2. AI output lands in `core.proposals` with status `draft`. A human with the right role approves or rejects it; publication records the approver.
3. Services call each other as `service:ai`, whose permissions are `proposal:create` and `knowledge:read`.
4. Approvals, publications, revocations, and role changes write audit events.

No endpoint exists that lets any caller assign access rights, or create adverse measures, on an AI principal's authority.

## Consequences

- Features that "just do it" for the user become two steps: propose, then approve.
- Tests assert the denial paths (AI principal gets 403; read-only role cannot write).
- Automatic learning-sequence changes stay off by default and need an explicit instructor policy.
