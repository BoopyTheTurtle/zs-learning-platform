# ZS Learning Platform: specification (prototype v0)

Status: draft v0, 2026-10-26. Prototype due Friday 2026-10-30.
Source: [customer requirements](../requirements/ZS-initial-requirements.lv.md) (Latvian).
Companions: [requirements catalog](requirements.csv), [crosswalk to the TCCC MVP spec](CROSSWALK.md), [glossary](../../GLOSSARY.md), [ADRs](../adr/), [workflow](../WORKFLOW.md).

## 1. Purpose

The platform teaches National Guard personnel. It manages courses, assessments, and progress, and it uses AI to answer questions over approved material, to help instructors author content, and to recommend what each learner should study next.

We build our own platform. Near term it follows the tender's scenario 2 (to confirm against Annex 2, question O8): ILIAS stays, and our platform adds a separate learning and AI layer that connects through standards-based adapters. The platform can supersede ILIAS later if the customer chooses ([ADR-0001](../adr/0001-own-lms-core.md)). The prototype is a thin, working slice of the full product. Every choice must let the full product grow on top of it.

The first course is TCCC Combat Lifesaver (CLS) theory, module "First actions on a casualty": six lessons and about 65 questions in Latvian and English. It comes from a parallel MVP spec ([crosswalk](CROSSWALK.md)) and gives the prototype real, public content in place of invented text.

## 2. Binding principles

The customer's five "platformas pamatprincipi" bind every design decision. Each principle becomes a rule we can test.

| # | Principle | Rule in this project | Enforced by |
|---|---|---|---|
| P1 | Technology neutrality | No vendor SDK, model name, or cloud service appears outside an adapter. Docs name products only as "X or equivalent". | CI import check; review |
| P2 | Modular architecture | Learning, AI, knowledge, analytics, and integration functions sit behind documented OpenAPI contracts. We never write to ILIAS's database or patch its code. | `contracts/`; contract tests |
| P3 | Provider and model switch | Model, provider, embedding model, and vector store change by configuration. Config, metadata, requirements, document indexes, and eval sets export in open formats. | Swap demo; `make export` |
| P4 | Human control | AI never publishes or edits approved content, never issues a final assessment of a person, never changes access rights, never triggers an adverse measure. A named authorized person approves each such action. | DB roles; permission tests; audit |
| P5 | Security by design | Classification, privacy, audit, and continuity shape the architecture from day one. | Threat model; logging; tests |

## 3. Prototype scope

The seven customer use cases (UC) split into three groups for Friday.

| Group | Use cases |
|---|---|
| Real | UC2 grounded assistant with citations; UC4 document ingestion, publication on upload, versioning, withdrawal; search over all published material; the TCCC course with module tests and AI-graded free text, with live instructor dashboard; closed-mode deployment; UC3 content-creator assistant behind an approval gate |
| Thin but working | UC1 remaining rules R3–R8, recommendations, and the AI scenario builder with validator; UC5 Latvian UI and multilingual retrieval; UC6 basic progress view |
| Stubbed behind an interface | UC7 integration (xAPI emitter only); UC6 export beyond CSV |

The [requirements catalog](requirements.csv) tags every requirement with its prototype scope (Real, Thin, Stub, or Later).

### Demo script

The script follows the plan in issue #90: content arrives as uploaded decks, and the learner takes a module test. The QA pass of 2026-10-31 ran every step; its results are in [docs/qa/2026-10-31-demo-path-pass.md](../qa/2026-10-31-demo-path-pass.md). Must-have steps are marked **M**.

1. **M** An instructor uploads a deck. It publishes on upload (ADR-0016), and search finds it with the slide number and a link to the slide image.
2. **M** A learner searches the TCCC decks in Latvian and gets ranked passages: deck, slide, snippet, link to the slide.
3. **M** The learner asks for a cited answer. The answer quotes the deck and names the document, version, and page; the page labels a hosted model as hosted, public content only. A medic-level or off-topic question is refused.
4. **M** The learner opens the TCCC course, reads the slides of a module, and sees progress.
5. **M** The learner takes the module test. Each answer gets immediate feedback with the approved explanation and the source slide. A free-text answer is AI-evaluated with a reason, a quote from the slide, and the label. The module completes at 80%.
6. **M** The learner asks an instructor to review an AI grade. The request reaches the queue of the learner's instructor only; the instructor overrides it, the earlier grade stays in the history, and the learner's score follows.
7. **M** The learner reports a problem on a question. The content owner sees the report, not the reporter, and closes it with a note.
8. The content owner approves AI-drafted questions in the queue; a draft stays `draft` until a human approves it.
9. **M** The content owner withdraws a source. The same question now gets a refusal.
10. **M** An admin switches the AI off. The assistant and search refuse on the server; the course and its tests keep working.
11. **M** The audit log shows the upload, the withdrawal, each answer with the model name and version, each grade, and each review request. The hash chain verifies.
12. **M** Closed mode: the network is internal, and a blocked outbound request shows from a service container. The local model answers and grades. Two limits apply today: search runs on keywords only until the decks are embedded again with the local model, and the local model answers in over a minute on a CPU and can fail to ground a Latvian answer or to verify a grading quote.
13. An operator swaps the model by configuration alone, with no code change; the gateway serves the local model instead of the hosted one.

**Not built**, so the demo page says so when asked:

- the AI scenario builder and its validator;
- rules R3 to R8, and the xAPI emitter;
- the final test builder (#109) and the admin form for a course and a test (#108);
- session renewal in the web app, so a session ends after 15 minutes (#77);
- a command that embeds the published decks again after a model swap.

## 4. Architecture

Four services, one database, one object store. Each service owns its data and exposes an OpenAPI contract.

```mermaid
flowchart LR
  user([Browser]) --> web[web]
  web --> core
  web --> knowledge
  core --> knowledge
  core --> gw[ai-gateway]
  knowledge --> gw
  core --> db[(Postgres + pgvector)]
  knowledge --> db
  knowledge --> obj[(Object store)]
  gw --> models[[Local / private cloud / public models]]
```

| Service | Responsibility | Owner |
|---|---|---|
| `web` | Learner, instructor, content-owner, and admin UI; Latvian first, English second | S |
| `core` | Identity, courses, lessons, quizzes, enrolment, progress, recommendations, proposals, audit, xAPI emitter, reports | A, Em |
| `knowledge` | Ingestion, scanning, extraction, versioning, indexing, access-aware search, grounded answers | A, Ed |
| `ai-gateway` | The only path to any model: routing, policy, egress control, logging, token limits | Ed |

Contracts live in [`contracts/`](../../contracts). A contract change lands in its own PR before any code that uses it.

### 4.1 Human-control rule

AI components read; humans write. Four mechanisms enforce it.

1. **Database roles.** The retrieval path in `knowledge` connects as `knowledge_ai_ro`, which holds `SELECT` only. Ingestion, publication, and withdrawal use `knowledge_rw`.
2. **Proposals.** AI output (quiz drafts, source suggestions, translations) enters `core.proposals` with status `draft`. Only a human with the right role moves it to `approved` or `rejected`. Publishing copies the approved proposal into course content and records who approved it.
3. **Service principal.** Services call each other as `service:ai`, a principal whose permission set contains `proposal:create` and `knowledge:read`, and nothing else.
4. **Audit.** Every approval, publication, revocation, and role change writes an audit event with actor, action, target, and time.

### 4.2 Identity and access

Users carry roles (`learner`, `instructor`, `content_owner`, `admin`) and a `clearance` attribute. Documents carry a `classification`. Retrieval returns a chunk only if the document version is `published` and current, and `classification <= clearance`. The prototype issues HS256 JWTs from `core`; each service verifies them through its own `identity` module, so an OIDC/SSO provider replaces the verifier without touching callers ([ADR-0006](../adr/0006-identity-port.md)).

### 4.3 Classification

| Level | Meaning | Prototype handling |
|---|---|---|
| `public` | Open material | Any provider allowed |
| `internal` | Service information (dienesta informācija) | Local or approved private provider only |
| `restricted` | Limited-access information | Local only |
| classified | State secrets | Never enters the platform; ingestion rejects documents marked as such |

The gateway enforces the provider rule per request. The customer's security specialists confirm the real categories (open question O1).

### 4.4 Layers

Layer 1 teaches without AI: the course store, learning engine, progress, and analytics, all in `core`. Layer 2 uses AI: the assistant, scenario builder, and validator. Layer 2 reads from Layer 1 and approved sources and writes only drafts. Switching Layer 2 off leaves lessons and tests working (SCN-06). Swapping the model changes nothing else.

| Component in the TCCC MVP spec | Home here |
|---|---|
| Content service, learning engine, progress and analytics | `core` |
| Scenario builder, validator | `core`, calling `knowledge` and `ai-gateway` |
| AI gateway | `ai-gateway` |
| Source index | `knowledge` |
| Audit log | `core` (append-only table fed by gateway log events) |
| Frontend | `web` |

### 4.5 Closed mode

Closed mode means no component can reach the internet, and the network enforces it ([ADR-0009](../adr/0009-closed-mode-zones.md)). Compose defines four networks: `edge` (only `web` attaches), `app`, `ai`, and `data` (all internal). The model runtime attaches to `ai` and answers the gateway alone. Databases attach to `data`. A separate override file adds outbound access to the gateway for development against hosted models on public content; closed mode never loads it.

### 4.6 Learner data

A roster of guardsmen with units and weak spots is an intelligence target ([ADR-0012](../adr/0012-learner-data-minimization.md)). Learners carry pseudonymous IDs; names stay in the customer's own systems. Groups scope visibility: a learner sees only their own data and an instructor sees only their own groups, enforced on the server for every request and tested against ID tampering. Dashboards and exports count as restricted service information, and every export is logged.

## 5. Knowledge and RAG

### 5.1 Document lifecycle

`uploaded` → `scanned` → `processed` (text extracted, pages rendered) → `published` (indexed) → `superseded` or `withdrawn` → `deleted`. Upload is approval ([ADR-0016](../adr/0016-upload-is-approval.md)).

- Instructors, content owners, and admins upload. A failed scan, extraction, or rendering never publishes.
- A new upload of the same document creates a new version. The previous version becomes `superseded` when the new one publishes.
- Only `published` versions reach the index.
- Withdrawing or deleting a version removes its chunks and embeddings in the same transaction as the status change. Search never serves a withdrawn version.
- The uploader sets the classification; the default is `internal`. Changing it updates the metadata on every chunk before the next query.
- Upload and withdrawal each write an audit event.

### 5.2 Pipeline

| Stage | Decision |
|---|---|
| Intake | Size and type limits; malware scan behind a `Scanner` interface (ClamAV or equivalent) |
| Extraction | PDF, DOCX, HTML, TXT, and PPTX in the prototype behind an `Extractor` adapter; XLSX and OCR for scanned images follow. A shared normalizer produces Markdown with stable section IDs and a JSON sidecar (requirement DOC-10). A scanned PDF raises a visible "needs OCR" status instead of empty text; OCR engines must pass the provenance policy |
| Chunking | Structure-aware: split on headings, then paragraphs, at roughly 400–800 tokens with 10% overlap; keep the heading path |
| Metadata | document id, version, page, heading path, language, classification, topic, audience, embedding model id |
| Retrieval | Hybrid: dense vectors (pgvector) plus Postgres full-text and trigram, merged by reciprocal rank fusion; reranker optional |
| Embeddings | One table per embedding configuration. Swapping a model builds a new table, re-embeds, then switches an alias |
| Answering | The model sees numbered passages and must cite them. The service rejects an answer that cites nothing or cites a passage it did not receive |
| Refusal | With no sufficient passage, the assistant says no approved source supports an answer |

### 5.3 Prompt-injection defence

Retrieved text is data. The prompt template marks it as untrusted and forbids following instructions inside it. The service strips known injection patterns at ingestion, validates the answer's citations, and caps output length. A poisoned test document in the eval set checks that the defence holds.

### 5.4 Quality evaluation

An eval set of at least 50 Latvian questions over the synthetic corpus measures hit@k, citation accuracy, refusal accuracy on unanswerable questions, and a human rating of Latvian fluency. The harness lives in `eval/` and runs against any configured model. It also scores revocation: after a revoke, the question must fail.

## 6. AI model strategy

The gateway exposes an OpenAI-compatible API (`/v1/chat/completions`, `/v1/embeddings`). Providers plug in as adapters configured by environment: `mock` (tests), `openai_compatible` (Ollama, llama.cpp server, vLLM, or a hosted API). The default is local.

Provenance comes first ([ADR-0013](../adr/0013-model-provenance.md)). No model, weight set, or derivative from China, Russia, or any other state not friendly to NATO may enter the repo, the gateway configuration, an evaluation, or a demo, and every candidate appears in [the model register](../models/register.md) before anyone pulls its weights. We evaluate Mistral first, then Tilde (TildeOpen), then Gemma.

Selection is then evidence-led ([ADR-0007](../adr/0007-eval-driven-model-selection.md)). No published benchmark covers current small models on Latvian, so we measure. The shortlist, built from the register and tested before the model decision (ticket 12):

- small multilingual LLMs of allowed origin that fit 6 GB VRAM when quantized, plus larger ones for a pilot GPU server;
- a hosted model of allowed origin as a quality ceiling and a labeled showcase (Mistral Large 4 through the provider's EU endpoint), on public content only, gated and labeled by the gateway ([ADR-0014](../adr/0014-hosted-showcase-exception.md)); the closed-mode proof still runs on the local model;
- one or two multilingual embedding models of allowed origin;
- an optional reranker of allowed origin.

The gateway logs every request: request id, caller, provider, model id, config version, token counts, latency, and a hash of the prompt (public payloads only, because a hash of a short learner answer can be guessed back). It stores prompt and response text only when the audit level asks for it.

## 7. Adaptive learning

A rule-based engine drives UC1, and no AI takes part. It applies rules R1–R8 and keeps a mastery score per topic from quiz attempts (a moving average that favors recent attempts). A topic joins the learner's weak list under R7. Prerequisite links between topics order the suggestions.

| Rule | When | What happens | Decided by |
|---|---|---|---|
| R1 Pass | 80% or more and every critical question right | Next lesson opens | Automatic |
| R2 Repeat | Below 80% or a critical question wrong | Show the missed part again, then 3 new questions | Automatic |
| R3 Stuck | Failed the repeat twice | Flag on the instructor dashboard | Instructor |
| R4 Skip ahead | All right on an optional pre-test | Offer to skip to the lesson test | Learner |
| R5 Review | Correct answer | Returns after 1, 3, 7, and 14 days; a miss restarts the series | Automatic |
| R6 Sure but wrong | Marked "very sure" and wrong | Repeat now; flag as a misunderstanding | Instructor |
| R7 Weak topic | Same topic missed twice or more | Add to the weak list that Layer 2 reads | Learner |
| R8 Ready | All lessons passed | The module test opens; the instructor confirms completion | Automatic, then instructor |

R1 and R2 were rules of the lesson model, which left with ADR-0015; no code applies them. A module test passes at its pass mark, a result reports the critical flag without letting it decide, and a retry draws the same approved questions.

Pass marks, the 80% threshold, and the review intervals are configuration. Three outputs stay separate:

| Output | Audience | Effect |
|---|---|---|
| Learner recommendation | Learner | Suggestion only |
| Instructor recommendation | Instructor | Flag for review; the instructor decides |
| Automatic sequence change | System | Off by default; requires an explicit instructor policy; none ships Friday |

An AI-driven personalization layer and its comparison against the rule-based engine come later (requirement LRN-08).

### 7.1 Course content model

Courses live in `core`'s database and are created in the app ([ADR-0015](../adr/0015-courses-in-the-database.md)). A course holds modules. A module links to a source document in `knowledge` by id, and the slides or pages of that document are the lesson. Each module ends with a test, and a course may end with a final test.

A question carries `id` (never changes), `module`, `type` (`single`, `multi`, or `free_text`), `critical`, `tier` (`CLS` or `medic`), `status` (`draft` or `approved`), `version`, `source` (document, page, version), `topics`, and Latvian and English text with an explanation. A free-text question also carries expected points and names its grader, `ai` or `human`. Only `approved` questions reach learners, and editing an approved question returns it to `draft`.

From source to screen:

1. An instructor uploads a document. It publishes on upload (section 5.1) and renders to page images.
2. An instructor links it to a module in the app.
3. The AI drafts the module test as a proposal (section 4.1). The content owner edits, approves, or discards each question; approval writes an audit event.
4. The learner pages through the slides, takes the test, and sees the source page with each answer at once. Choice questions score by rule. The module completes at 80% with unlimited retries; the final test opens when every module is complete.
5. An AI grade on a free-text answer states a reason, quotes the source page, and carries the label AI-evaluated. The learner can request human review, and an instructor can override any grade.
6. Learners and instructors can report a problem on a question or slide. The report reaches the course owner's queue.
7. Old answers keep the question version they answered (CNT-05).

Content writers need no git. A later export to open formats covers PRN-05.

### 7.2 AI scenarios and the validator

The AI narrates; approved content decides ([ADR-0011](../adr/0011-ai-narrates-approved-content-decides.md)).

1. Read the learner's weak topics (R7).
2. Pick an approved scenario template that trains them.
3. The AI writes the story in Latvian (place, time, weather, wound location) and nothing else.
4. The three to five decisions and their answers come from the approved question bank.
5. The validator checks that every decision is approved, the tier is CLS, no blocked term appears (drug doses, medic procedures, real places or units), and length limits hold. On failure it serves a pre-written scenario.
6. The learner plays; the debrief shows what they missed, with the source. Scenario play is practice and never graded (SCN-04).

In safety-critical courses the AI never authors questions, answers, or medical steps. It explains a wrong answer by quoting the approved explanation. AI-drafted questions, where allowed at all, need approval from the content owner and a medical reviewer.

## 8. Integration and ILIAS coexistence

The standards are not interchangeable. Each has its own job.

| Standard | Use here | Friday |
|---|---|---|
| xAPI + LRS | Emit learning events; feed analytics and other systems | Emitter |
| LTI 1.3 / Advantage | Launch our tools inside ILIAS, or launch ILIAS content inside ours | Later |
| SCORM / cmi5 | Import existing packages; cmi5 for new launchable content | Later |
| REST (OpenAPI) | Our own contracts; user and org sync | Real |
| Events / files | Bulk exchange with HR and analytics systems | Later |

Migration off ILIAS (content import, user and history export) is a roadmap track. We read ILIAS only through its supported interfaces.

## 9. Security and privacy baseline

- **Data.** The prototype uses synthetic and public material only; real documents wait for an approved environment ([ADR-0008](../adr/0008-synthetic-data-only.md)). The TCCC sources are public; check each source's reuse rights first (CNT-06).
- **Secrets.** Secrets live in `.env`, never in git. `.env.example` lists the names.
- **Egress.** Closed mode (section 4.5) has no route out. In development, only the gateway may reach external hosts, only through the hosted override, and only for public content. The demo runs on the local model with Wi-Fi off (SEC-21, SEC-22).
- **Free text.** Real learners' free text goes only to the local model and stays out of gateway logs; answer logs have a retention limit. Demo accounts may use the labeled showcase (SEC-23, SEC-28, ADR-0014).
- **Secrets.** `.env` stays git-ignored, a pre-commit hook runs a secret scanner, and GitHub push protection stays on (SEC-24).
- **Audit.** The audit log is append-only, chained by hash, and scrubbed of personal data (SEC-25).
- **Training.** Configuration forbids sending customer data to any provider for training; adapters set the corresponding provider flags where they exist.
- **Logging.** Services emit structured JSON logs to stdout, ready for a central collector.
- **Threat model.** [docs/security/threat-model.md](../security/threat-model.md) holds the first data-flow diagram and threat list. It grows each day.

## 10. Prototype quality targets

| Area | Target |
|---|---|
| Search latency | p95 under 1.5 s on the demo corpus |
| Answer latency | under 20 s with the local model on the reference laptop |
| Accessibility | WCAG 2.2 AA on core flows |
| Mobile | Responsive web; PWA, native apps, and offline later |
| Tests | Each service passes its own suite in CI; contract tests guard the OpenAPI files |

## 11. Plan

| Day | Goal |
|---|---|
| Mon 26 | Spec, ADRs, repo rules, scaffold; collaborators join |
| Tue 27 | Contracts v0 frozen; `content/` format agreed and lesson 1.4 loaded; gateway with local model; ingestion; core auth, groups, and entities; web shell; Latvian eval set; **model decision Tuesday evening** |
| Wed 28 | Hybrid retrieval and cited answers; rules R1–R2, feedback, and live dashboard; assistant UI; closed-mode compose proven |
| Thu 29 | Revocation propagation; rules R3–R8; proposals and approval UI; scenario builder and validator if time allows; xAPI emitter; Latvian UI polish |
| Fri 30 | Hardening, Wi-Fi-off rehearsal three times without errors, demo |

## 12. Open questions for the customer

| # | Question | Decider |
|---|---|---|
| O1 | Which information categories exist and in which environments may each be processed? | Security officer |
| O2 | Does the military and national-security exemption of the EU AI Act apply, and could the system count as high-risk? | Legal |
| O3 | Retention periods and the legal basis for learner data; is a DPIA required? | Data protection officer |
| O4 | Which hosting environments exist (on-premises, private cloud, state cloud) and what GPU capacity? | IT |
| O5 | Which ILIAS version runs today, and which HR, identity, and analytics systems must we connect to? | IT |
| O6 | Which external translation or AI services, if any, may receive non-public content? | Security officer |
| O7 | Who supplies the military terminology dictionaries and the review staff for translations? | Training command |
| O8 | Which Annex 2 scenario did the customer choose (keep ILIAS and add a layer, or replace)? | Customer / tender |
| O9 | Are these six lessons the right first priority, and which skills (wound packing, chest seals, tourniquet steps) are CLS scope for guardsmen? | Training command, medical reviewer |
| O10 | Which Latvian TCCC materials are approved for use, and are any restricted? Who approves lessons, questions, and templates? | Training command |
| O11 | What pass mark applies to the module test? | Training command |
| O12 | Is a GPU available on military servers for a local model, and what size? A large model such as Mistral Large 3 needs a multi-GPU node (one third-party guide says 8 H200 or 8 A100). | IT |
| O13 | Reuse rights for US DHA slides, tccc.org.ua, and Latvian materials? | Legal |
| O14 | Does the customer accept the model provenance rule (ADR-0013), or does it tighten the list of allowed origins? | Security officer |
| O15 | What are the current terms of the hosted Mistral API: training use of customer data, zero data retention, retention period, EU-only processing? Confirm in writing before any data goes to it (ADR-0014). Open: the owner proceeds on public data only and accepts the risk meanwhile. | Legal, security officer |
