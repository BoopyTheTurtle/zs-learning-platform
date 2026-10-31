# Crosswalk: TCCC CLS MVP spec and this spec

Source: Notion page "MVP_Spec_TCCC_CLS_Learning_Module" ([link](https://app.notion.com/p/MVP_Spec_TCCC_CLS_Learning_Module-f6e95b3c9357829ba13801c7ab891a64)), read 2026-10-26. That spec describes a one-week standalone MVP for one course. This spec describes the platform around it. We merged the two on 2026-10-26; this page records how, so either document can change with the other in view.

## How the two relate

The TCCC MVP is the first course, and its rules and safeguards become platform features. This spec stays the master document; the Notion page stays the source for its own content, lesson plan, and risk list.

## Decisions taken in the merge

| Conflict | Decision | Where recorded |
|---|---|---|
| ILIAS: "keep and add a layer" versus "replace" | Pitch scenario 2 now; replacement stays an option. Confirm against Annex 2 (O8) | ADR-0001 update |
| Hosted models versus "all processing on military servers" | Hosted models for development on public content only; the demo runs local with Wi-Fi off | ADR-0004 update, SEC-22 |
| Git files versus in-app approval | Superseded 2026-10-29: courses live in the database and the content owner approves in the app; uploaded sources publish on upload; both write audit events | ADR-0015, ADR-0016 |
| "AI never writes answers" versus free-form RAG answers | Safety-critical courses limit the AI to narration and quoting approved text; other courses keep UC2 and UC3 behind human approval | ADR-0011 |
| Open network in compose | Four networks; only `web` reaches the host; the override files add outbound access for development | ADR-0009 |
| Plain usernames, no groups | Pseudonymous IDs, groups, scoped visibility | ADR-0012 |

## Not adopted

| Item in the Notion spec | Why we differ |
|---|---|
| Long-lived `dev` branch beside `main` | We run trunk-based development with short branches; `main` carries demo tags ([WORKFLOW](../WORKFLOW.md)) |
| GitHub organization for the repo | Personal private repo for now; protection needs a paid plan either way |
| Python 3.12 and Node 22 LTS | Our services need 3.11 or newer and CI uses Node 24; revisit if a dependency requires it |
| Keycloak for the hackathon login | Our identity port starts with a dev JWT issuer; Keycloak or an equivalent drops in behind it (ADR-0006) |
| All seven question types on Friday | Four types first (LRN-12) |

## Components

| Notion component | Home here |
|---|---|
| Frontend (React, Vite, PWA) | `web` |
| Content service, learning engine, progress and analytics | `core` |
| Scenario builder, validator | `core`, using `knowledge` and `ai-gateway` |
| AI gateway | `ai-gateway` |
| Source index (pgvector) | `knowledge` |
| Audit log | `core` |

## Requirement IDs

| Notion ID | Priority there | Ours |
|---|---|---|
| FR-LRN-001 Lessons follow the template | Obligāta | LRN-10 |
| FR-LRN-002 Test after every lesson with feedback and source | Obligāta | LRN-11 |
| FR-ADP-001 Rules R1–R8 work and are labelled | Obligāta | LRN-09, LRN-04 |
| FR-ANL-001 Dashboard within 10 seconds | Augstas prioritātes | NFR-12, ANA-07 |
| FR-AI-001 Scenarios use only approved templates and answers | Obligāta | SCN-01 |
| FR-AI-002 Off-topic and medic-level questions refused | Obligāta | SCN-05, AST-06 |
| NFR-SEC-001 Every AI request logged with model version | Obligāta | SEC-09, SEC-10, SEC-25 |
| NFR-SEC-002 AI cannot change content, scores, or roles | Obligāta | PRN-07, PRN-08, PRN-09 |
| NFR-SEC-003 No personal data or free text to a hosted model; closed mode | Obligāta | SEC-08, SEC-21, SEC-22, SEC-23 |
| NFR-SEC-004 Learners and instructors see only their own data | Obligāta | SEC-03, SEC-19 |
| NFR-ARC-001 Whole app runs with no network | Augstas prioritātes | NFR-11 |
| FR-LNG-001 Latvian interface; lessons in LV and EN | Obligāta | LNG-01, LNG-02 |
| NFR-MOB-001 Learner screens work on a phone | Augstas prioritātes | NFR-05 |
| NFR-INT-001 Launch from ILIAS via LTI 1.3 | Nākamajā posmā | INT-02 |

## Risk list

The Notion spec's Part G lists 30 risks with fixes. Ours carry over as follows: the Critical and High items map to requirements SEC-18 to SEC-28, SCN-03, and CNT-06; the rest stay in that page's risk table until we adopt them into [the threat model](../security/threat-model.md).

## Open items from the Notion spec

Its questions for the National Guard are now O8 to O13 in the [spec](SPEC.md#12-open-questions-for-the-customer).
