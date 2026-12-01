# ILIAS as the backbone: action plan

Status: plan, 2026-12-01. Spec: issue #216. Tickets: #256 to #263.

## The question

Today the platform is its own web app: its own sign-in, course list, and results. The National Guard already runs ILIAS. This plan shows how to make ILIAS the backbone, so that a guardsman uses one system, and what that costs.

## Recommendation

Keep our services and plug them into ILIAS as tools, through LTI 1.3. Do not rebuild our features as ILIAS plugins.

ILIAS then owns what it is good at: sign-in, users, course membership, the course catalogue, and the gradebook. Our platform supplies what ILIAS lacks: cited answers over doctrine, AI-graded written answers with human review, adaptive practice with hints, and AI-assisted authoring. The standalone app keeps working, so the choice between "inside ILIAS" and "native" becomes configuration and can change per deployment.

## Three ways to do it

| Option | What it means | For | Against |
|---|---|---|---|
| A. LTI 1.3 tool | ILIAS launches our pages; results return through LTI services | Standard and vendor-neutral (P1); no ILIAS code; survives ILIAS upgrades; the same work serves Moodle or any LTI platform; our services stay as they are | Our pages show in a frame or a new tab; the look differs from ILIAS; depends on which LTI Advantage services the customer's ILIAS version offers |
| B. ILIAS plugin | A repository-object plugin in PHP renders our features inside ILIAS pages and calls our API | Native look and navigation; appears in ILIAS search and permissions | PHP code tied to ILIAS versions; a second codebase to maintain; breaks P1 unless kept thin; each ILIAS upgrade is a risk |
| C. Rebuild inside ILIAS | Reimplement courses, tests, and AI calls as ILIAS modules | One system in every sense | Throws away the platform; binds every feature to ILIAS internals; the AI, search, and audit design would have to be forced into ILIAS's data model |

Option A is the plan. Option B stays open as a thin shell over the same API if the customer asks for a native look after the pilot. Option C is not recommended.

## Who owns what

| Concern | Owner | How the other side sees it |
|---|---|---|
| Sign-in and identity | ILIAS | Our platform accepts a signed launch and issues its own short session |
| Users and names | ILIAS | We store the launch's subject id only; no name, no e-mail (ADR-0012) |
| Course membership | ILIAS | Synced to our groups through the roster service |
| Course catalogue and navigation | ILIAS | Our items appear as links inside ILIAS courses |
| Gradebook | ILIAS | We post each test result, and each corrected result |
| Existing ILIAS content | ILIAS | Untouched; our modules sit beside it |
| Documents, search, cited answers | Platform (`knowledge`) | A launchable tool |
| Tests with written answers, AI grading, review queue | Platform (`core`) | Launchable tools; scores returned |
| Practice, hints, tutor | Platform | Launchable tools; nothing returned |
| Authoring and approval | Platform | Launchable for instructors and content owners |
| Clearance and document audiences | Platform | Never taken from ILIAS roles; our administrator sets clearance |
| Audit log | Platform | Each launch and each returned score is an audit event |
| Models | Platform (`ai-gateway`) | Invisible to ILIAS |

## How it fits the architecture

The design is already modular enough; three adapters are missing.

1. **A launch adapter in `core`, behind the identity port (ADR-0006).** It answers the OIDC login initiation, verifies the launch token against the platform's keys, maps issuer and subject to one of our users, maps the LTI role through a configured table, and issues our session token. Platform registrations are configuration, and several can exist side by side. No ILIAS name appears in code.
2. **Outbound LTI services in `core`.** Grade return posts a score when an attempt is submitted and again when a human overrides it. Roster sync reads the members of the ILIAS course into our group. Both retry from an outbox.
3. **A launched mode in `web`.** One build serves both modes. Launched, the app shows the target page without its own sign-in or navigation, in the language of the launch.

`knowledge` and `ai-gateway` do not change. The rule "never touch ILIAS's database" holds: every exchange uses LTI or xAPI.

## What the learner sees

1. The learner signs in to ILIAS and opens a course.
2. An item named, say, "TCCC 3. modulis" is a link to our module. One click opens the slides, already signed in.
3. The module's test is another item. The learner takes it; written answers are graded with reasons and quotes.
4. The score appears in the ILIAS gradebook. If an instructor overrides a grade, the gradebook follows.
5. An item "Jautā doktrīnai" opens the assistant and search.

The instructor adds these items by picking from a list of our content inside ILIAS (deep linking), and opens the review queue and dashboard the same way.

## Phases

| Phase | Result | Tickets | Needs ILIAS to test |
|---|---|---|---|
| 1 | A signed launch lands a pseudonymous user in a session with the right role; forged launches are refused and audited | #256, #257 | No: an emulator signs launches in tests |
| 2 | Launched mode opens each target page inside a frame or a new tab | #258 | No |
| 3 | An instructor picks our content from inside the platform | #259 | No, then yes |
| 4 | Test results reach the gradebook, and corrections follow | #260 | No, then yes |
| 5 | ILIAS course members are our group | #261 | No, then yes |
| 6 | An ILIAS instance beside the platform, a setup script, and a recorded manual pass | #262 | Yes |
| 7 | Learning events as xAPI statements (see `xapi-setup.md`) | #263 | No |

Phases 1 and 2 give a working "open from ILIAS" demo. Phases 3 to 5 make it usable in daily work. Phase 6 proves it on a real ILIAS.

## Risks and open points

- **Which LTI services the customer's ILIAS offers as a platform.** Launch works across recent versions. Deep linking, grade services, and roster services differ by version. Check the customer's version before phase 3; where a service is missing, an instructor pastes a link (in place of deep linking) and exports results as a file (in place of grade return).
- **Frames and cookies.** Browsers restrict cookies inside a frame from another site. The launched mode supports a partitioned cookie and a new-tab mode; the operator chooses.
- **Clearance.** An ILIAS course role says nothing about a person's clearance. Clearance stays in our platform, default `public`, and the document audiences of spec #215 map to the synced groups.
- **Two places for a course's structure.** ILIAS holds the course and its items; our platform holds modules, questions, and tests. The link between them is the launch target. Renaming or reordering happens in ILIAS; content changes happen in our authoring pages.
- **Pseudonymity.** We keep the ILIAS subject id. Instructors see names in ILIAS and codes in our dashboard unless the launch shares names, which stays off by default (ADR-0012).
- **Closed mode.** ILIAS, its database, and the platform sit on the same internal networks. The overlay adds no route out.
- **Licence.** ILIAS is GPL software. We run it unmodified and talk to it through open standards; we ship none of its code.

## What this plan does not do

It does not replace ILIAS, migrate ILIAS content or history, or put our content into SCORM packages. Those remain roadmap items of section 8 of the spec.

## Demo

The demo of phases 1 and 2 needs no ILIAS: the emulator in the test suite plays the platform, and a small page in the dev overlay shows a "course" with launch links. The demo of phase 6 starts ILIAS from an overlay and runs a setup script; it needs the owner's go-ahead for the ILIAS image, as for any new third-party artefact.
