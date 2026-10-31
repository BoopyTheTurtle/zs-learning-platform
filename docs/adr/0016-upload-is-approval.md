# ADR-0016: Upload is approval for source documents

Status: accepted, 2026-10-29.

## Context

The lifecycle in SPEC section 5.1 held every upload in `in_review` until a content owner approved it. The owner rejected that gate. Material waiting in review stays in a black box, and the person who uploads a document already vouches for it. Search over all uploaded material is one of the platform's three core functions.

## Decision

A successful upload is a publication. The gate goes; the safeguards stay.

- **Who.** Instructors, content owners, and admins upload. Learners do not.
- **Automatic checks.** The malware scan, the zip-bomb guard, text extraction, and page rendering run first. A failure never publishes.
- **Classification.** The uploader sets it; the default is `internal`. Clearance filtering is unchanged (DOC-04, DOC-06).
- **Audit.** Upload and withdrawal each write an audit event that names the actor.
- **Withdrawal.** Withdrawing a version removes its chunks and embeddings in the same transaction as the status change. The old term is revocation.
- **Versions.** A new upload of the same document supersedes the previous published version when it publishes.
- **Review page.** It becomes an optional check of the extraction and no longer gates anything.
- **Human control.** A named person acts at upload. The AI role holds `SELECT` only and never uploads, withdraws, or reclassifies (Principle 4 holds).

The lifecycle reads `uploaded` → `scanned` → `processed` (text extracted, pages rendered) → `published` → `superseded` or `withdrawn` → `deleted`.

## Consequences

- An uploader's mistake becomes searchable at once. Role limits, classification, and withdrawal contain it.
- "Approved" now applies to courses and questions ([ADR-0015](0015-courses-in-the-database.md)) and no longer to documents. The code's `approved` status becomes `published` in ticket #93; the contract changes first in ticket #92.
- The assistant quotes any published passage the asker may read. ADR-0011 speaks of "approved passages"; for source documents that now means published ones. Open: whether the assistant inside a safety-critical course should answer only from documents the content owner linked to that course.
