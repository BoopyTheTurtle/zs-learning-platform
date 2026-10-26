# ADR-0001: Build our own LMS core; coexist with ILIAS through standards

Status: accepted, 2026-10-26

## Context

The customer's requirements assume ILIAS and warn against touching its database or core code. The team wants a platform that coexists with ILIAS at first and can fully replace it later.

## Decision

We build our own learning core (courses, lessons, quizzes, enrolment, progress, roles). Coexistence runs through supported standards: xAPI, LTI 1.3, SCORM and cmi5 import, and REST. We never read or write ILIAS's database. The prototype implements the xAPI emitter only.

## Update, 2026-10-26: positioning

A parallel MVP spec reads the tender's Annex 2 as scenario 2: keep ILIAS and add a separate learning and AI layer. We adopt that as the near-term story. The build does not change, because the prototype already ships its own lessons and progress; only the pitch does. Replacing ILIAS stays a supported option, not the opening claim. Open question O8 asks the customer which scenario applies.

## Consequences

- The roadmap carries a migration track: content import and learner-history export from ILIAS.
- The scope of the core grows toward LMS parity over time; each feature enters through the requirements catalog.
- Integration adapters sit behind ports, so a customer system change never reaches the core.
