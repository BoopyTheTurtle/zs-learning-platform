# ZS Learning Platform: specification (prototype v0)

Status: draft v0, 2026-10-26. Prototype due Friday 2026-10-30.
Source: [customer requirements](../requirements/ZS-initial-requirements.lv.md) (Latvian).
Companions: [requirements catalog](requirements.csv), [glossary](../../GLOSSARY.md), [ADRs](../adr/), [workflow](../WORKFLOW.md).

## 1. Purpose

The platform teaches National Guard personnel. It manages courses, assessments, and progress, and it uses AI to answer questions over approved material, to help instructors author content, and to recommend what each learner should study next.

We build our own platform. It coexists with ILIAS at first, through standards-based adapters, and can supersede it later ([ADR-0001](../adr/0001-own-lms-core.md)). The prototype is a thin, working slice of the full product. Every choice must let the full product grow on top of it.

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
| Real | UC2 grounded assistant with citations; UC4 document ingestion, versioning, approval, revocation; UC3 content-creator assistant behind an approval gate |
| Thin but working | UC1 rule-based gap detection and recommendations; UC5 Latvian UI and multilingual retrieval; UC6 basic progress view |
| Stubbed behind an interface | UC7 integration (xAPI emitter only); UC6 export beyond CSV |

The [requirements catalog](requirements.csv) tags every requirement with its prototype scope (Real, Thin, Stub, or Later).

### Friday demo script

1. An instructor uploads a Latvian doctrine PDF.
2. A content owner approves it; only then does it enter the index.
3. A learner asks a question in Latvian and receives a cited answer that names the document and version.
4. The instructor asks the AI for quiz questions. They stay in `draft` until a human approves them.
5. The learner's gap view recommends content. The learner and the instructor see separate recommendations.
6. The content owner revokes the document; the same question now gets a refusal ("no approved source supports an answer").
7. An operator swaps the model with one config line.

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

1. **Database roles.** The retrieval path in `knowledge` connects as `knowledge_ai_ro`, which holds `SELECT` only. Ingestion and approval use `knowledge_rw`.
2. **Proposals.** AI output (quiz drafts, source suggestions, translations) enters `core.proposals` with status `draft`. Only a human with the right role moves it to `approved` or `rejected`. Publishing copies the approved proposal into course content and records who approved it.
3. **Service principal.** Services call each other as `service:ai`, a principal whose permission set contains `proposal:create` and `knowledge:read`, and nothing else.
4. **Audit.** Every approval, publication, revocation, and role change writes an audit event with actor, action, target, and time.

### 4.2 Identity and access

Users carry roles (`learner`, `instructor`, `content_owner`, `admin`) and a `clearance` attribute. Documents carry a `classification`. Retrieval returns a chunk only if the document version is `approved` and current, and `classification <= clearance`. The prototype issues HS256 JWTs from `core`; each service verifies them through its own `identity` module, so an OIDC/SSO provider replaces the verifier without touching callers ([ADR-0006](../adr/0006-identity-port.md)).

### 4.3 Classification

| Level | Meaning | Prototype handling |
|---|---|---|
| `public` | Open material | Any provider allowed |
| `internal` | Service information (dienesta informācija) | Local or approved private provider only |
| `restricted` | Limited-access information | Local only |
| classified | State secrets | Never enters the platform; ingestion rejects documents marked as such |

The gateway enforces the provider rule per request. The customer's security specialists confirm the real categories (open question O1).

## 5. Knowledge and RAG

### 5.1 Document lifecycle

`uploaded` → `scanned` → `extracted` → `in_review` → `approved` (indexed) → `superseded` or `revoked` → `deleted`.

- A new upload of the same document creates a new version. The previous version becomes `superseded` when the new one is approved.
- Only `approved` versions reach the index.
- Revoking or deleting a version removes its chunks and embeddings in the same transaction as the status change. Search never serves a revoked version.
- Changing a document's classification updates the metadata on every chunk before the next query.

### 5.2 Pipeline

| Stage | Decision |
|---|---|
| Intake | Size and type limits; malware scan behind a `Scanner` interface (ClamAV or equivalent) |
| Extraction | PDF, DOCX, HTML, TXT in the prototype; PPTX, XLSX, and OCR for scanned images follow |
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

Selection is evidence-led ([ADR-0007](../adr/0007-eval-driven-model-selection.md)). No published benchmark covers current small models on Latvian, so we measure. The shortlist, tested Tuesday 2026-10-27:

- two to three small multilingual LLMs that fit 6 GB VRAM when quantized;
- one hosted model as a quality ceiling, used on synthetic data only;
- embedding models BGE-M3 and Qwen3-Embedding-0.6B, or equivalents;
- an optional reranker.

The gateway logs every request: request id, caller, provider, model id, config version, token counts, latency, and a hash of the prompt. It stores prompt and response text only when the audit level asks for it.

## 7. Adaptive learning

A rule-based engine drives UC1 first. It computes a mastery score per topic from quiz attempts (a weighted moving average that favors recent attempts) and flags a gap when mastery falls below a configurable threshold. Prerequisite links between topics order the suggestions. Three outputs stay separate:

| Output | Audience | Effect |
|---|---|---|
| Learner recommendation | Learner | Suggestion only |
| Instructor recommendation | Instructor | Flag for review; the instructor decides |
| Automatic sequence change | System | Off by default; requires an explicit instructor policy; none ships Friday |

An AI-driven personalization layer and its comparison against the rule-based engine come later (requirement LRN-08).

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

- **Data.** The prototype uses synthetic and public material only; real documents wait for an approved environment ([ADR-0008](../adr/0008-synthetic-data-only.md)).
- **Secrets.** Secrets live in `.env`, never in git. `.env.example` lists the names.
- **Egress.** Only the gateway may reach external hosts, and only to providers its policy allows for the request's classification.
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
| Tue 27 | Contracts v0 frozen; gateway with local model; ingestion; core auth and entities; web shell; Latvian eval set; **model decision Tuesday evening** |
| Wed 28 | Hybrid retrieval and cited answers; quizzes and progress; assistant UI |
| Thu 29 | Proposals and approval UI; recommendations; revocation propagation; xAPI emitter; Latvian UI polish |
| Fri 30 | Hardening, rehearsal, demo |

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
