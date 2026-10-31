# ADR-0010: Course content lives in git as files; merge is the approval

Status: superseded by [ADR-0015](0015-courses-in-the-database.md), 2026-10-29. Accepted 2026-10-26.

## Context

Course content (lessons, questions, scenario templates, glossary) needs review, diffs, and traceable approval. The platform also needs an in-app lifecycle for uploaded source documents. Two sources of truth for "approved" would drift apart.

## Decision

Authored course content lives as text files under `content/`, validated by an automatic check. CODEOWNERS requires the content owner's approval for every change there. On merge, `core` loads the files, `knowledge` rebuilds its source index, and the audit log records the merge as the approval event (actor: the approving content owner). Uploaded source documents keep the in-app lifecycle (`uploaded` to `approved`). Both paths reach the same `approved` state and write the same audit event.

## Consequences

- Content writers need git and PR skills, or a helper who has them; an in-app editor is later work.
- Content changes bypass the app UI, so the loader must be idempotent and version every item.
- Old answers keep the content version they answered (CNT-05).
- `/content/` joins CODEOWNERS with the content owner as required reviewer.
