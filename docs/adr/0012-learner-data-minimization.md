# ADR-0012: Pseudonymous learners and group-scoped visibility

Status: accepted, 2026-10-26

## Context

A database of who serves, in which unit, and where each person is weak has intelligence value. The specification also forbids using learning data for discipline.

## Decision

- Learners carry pseudonymous IDs. Names and unit details stay in the customer's own systems and arrive only as opaque group IDs.
- A learner sees only their own data. An instructor sees only their own groups. The server checks this on every request, and tests try ID tampering.
- Dashboards and exports are restricted service information; every export is logged.
- Answer logs have a fixed retention limit, and the audit log is scrubbed of personal data.
- Learning data serves learning only. The AI never grades. A data protection impact assessment precedes any pilot.

## Consequences

- `core` gains `group` and `membership` entities and a pseudonym mapping that lives outside the platform's tables.
- The dev identity provider's usernames (`learner1`) are demo values only.
- Instructors cannot browse cross-group statistics without an explicit management role.
