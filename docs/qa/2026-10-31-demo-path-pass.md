# Demo path pass, 2026-10-31

A QA pass over the whole demo path of the plan in issue #90 (ticket #111): upload, search, open the course, take a module test, get an AI-graded answer with a cited reason, ask for a human review, report a problem. One tester ran it in two modes, hosted showcase and closed mode, on a throwaway copy of the demo data. The tester drove the services by script, role by role, and the web app in the built-in browser. The running demo stack and its data stayed untouched.

## Environments

| Name | What it is |
|---|---|
| **QA copy** | The demo database and document store (Docker project `zsdemo`) copied into their own project `zsqa`, with the web app on `:15173`. A throwaway password on the copy only. `main` at `2c1ae47`. |
| **Hosted showcase** | The gateway calls Mistral Large 4 (chat) and `mistral-embed` on public content (ADR-0014), through the showcase overlay. Core's grading budget is raised to 3000 tokens (finding 1). |
| **Closed mode** | Base compose file only, with the `local-llm` profile. `gemma4:e2b` answers and grades, `embeddinggemma-2:270m` embeds. No outbound access. CPU only: no GPU ran. |

## Results

| # | Step | Result | Env | Evidence |
|---|---|---|---|---|
| 1.1 | A learner cannot upload | PASS | hosted | 403 |
| 1.2 | An instructor uploads a synthetic text file; it publishes on upload | PASS | hosted | 201 in 4.4 s; status `published`, 1 page |
| 1.3 | Search finds it, with page, snippet, and page-image path | PASS | hosted | 0.5 s, `hybrid`, page 1 |
| 1.4 | Page text and page image open | PASS | hosted | both 200 |
| 1.5 | Latvian cited answer on the new document | PASS | hosted | 19.8 s; names the title, version 1, page 1; hosted label |
| 1.6 | Withdraw: search and answer drop it | PASS | hosted | status `withdrawn`; search no longer returns it; the same question is refused `no_source` |
| 1.7 | Upload and withdrawal reach the audit log | PASS | hosted | `version.upload` and `version.withdraw`, reported by `service:knowledge` |
| 2.1 | Latvian search over the 16 TCCC decks | PARTIAL | hosted | hit@1 6 of 20, hit@3 12 of 20 on the drafted, unreviewed queries (see `docs/eval/2026-10-29-search-acceptance.md`) |
| 2.2 | Cited Latvian answers on 5 TCCC questions | PARTIAL | hosted | 2 answered, 3 refused `no_source`; 6 to 16 s each |
| 2.3 | Medic-level and off-topic questions refused | PASS | hosted | `medic_level` in 0.0 s; weather question `no_source` in 8.8 s |
| 3.1 | The course opens: 16 modules, medical-review notice | PASS | hosted | "Šī kursa saturam vēl nav veikta medicīniskā pārbaude." |
| 3.2 | Read the 17 slides of module 1; progress records them | PASS | hosted | 17 of 17 |
| 3.3 | Module test: choice questions scored by rule, feedback with explanation and source page | PASS | both | UI and API |
| 3.4 | A free-text answer is AI-graded with reason, quote, page, and the AI-evaluated label | FAIL, then PASS | hosted | At the default budget every free-text answer waited for a human (finding 1). With 3000 tokens: reason, quote on page 14, `ai_evaluated`, model `mistral-large-4`, 12.7 s for the submit |
| 3.5 | The module completes at 80% | PASS | hosted | status `completed`, test passed, slides 17 of 17 |
| 3.6 | A learner asks a human to review an AI grade | PASS | hosted | API 201 and browser: "Pārskatīšana pieprasīta"; the AI grade stands |
| 3.7 | The request reaches the learner's instructor, and only that one | PASS | hosted | `instructor1` sees it, with the learner's pseudonymous ID; `instructor2` sees nothing |
| 3.8 | The instructor overrides; history is kept; the score follows | PASS | hosted | history `ai`, `human`; the attempt stays `awaiting_review` while a second free-text answer waits, as designed |
| 3.9 | Report a problem; the owner's queue; close it | PASS | hosted | queue shows the role, not the reporter; a learner gets 403 on the queue |
| 3.10 | The instructor dashboard shows module-test activity | FAIL | hosted | `answers: 0` after two attempts: it counts lesson quizzes only (finding 2) |
| 3.11 | Learner Home | FAIL | hosted | "Mācību saturs vēl nav apstiprināts" with a published course (finding 3) |
| 3.12 | Course card names its module count | FAIL | hosted | "Nav moduļu" for 16 modules (finding 4) |
| 4.1 | The admin sees no learner data | PASS | hosted | 403 on progress, dashboard, review queue |
| 4.2 | A learner reaches no desk API | PASS | hosted | 403 on audit, AI switch, review queue, report queue |
| 4.3 | An instructor of another group is shut out | PASS | hosted | 404 on the other group's dashboard |
| 4.4 | With the AI off, the server refuses answers and search; lessons and tests keep working | PASS | hosted | 503 `ai_switched_off` on both; the course and a test attempt still open (QA 2026-10-28 #75 was FAIL) |
| 4.5 | The audit log names the model and its version | PASS | hosted | 11 of 12 `ai.answer` events carry `mistral-large-4` and `dev-1`; the twelfth is a refusal before any model call (QA 2026-10-28 #73 was FAIL) |
| 4.6 | The audit chain verifies | PASS | hosted | 142 entries, none broken |
| 4.7 | The audit log holds no question or answer text | PASS | hosted | two samples checked |
| 4.8 | Every hosted answer carries the label | PASS | hosted | `showcase: true`, `public_cloud` |
| 5.1 | Sign-in, role lands on its shell | PASS | hosted | learner tab bar; instructor desk with "Pārskatīšanas rinda" |
| 5.2 | The test result shows the AI-evaluated badge, the reason, and the review button | PASS | hosted | browser, after about 20 s of grading |
| 5.3 | The instructor's queue page | PASS | hosted | learner ID, question, answer, expected points, reason it waits |
| 5.4 | Parked pages stay out of the tab bar | FAIL | hosted | "Scenāriji" showed in the learner's tab bar (finding 7) |
| 5.5 | Sign-in returns to a page the role may open | FAIL | hosted | after switching from learner to instructor, the app returned to the learner's test URL (QA 2026-10-28 #78, still open) |
| 5.6 | The session lasts | FAIL | hosted | the web app never calls `POST /v1/auth/refresh`, so the 15-minute limit stands (#77) |
| 6.1 | Control: a container on the default network reaches the internet | PASS | closed | `REACHED`, so the probes below mean something |
| 6.2 | No service reaches or resolves anything outside | PASS | closed | core, knowledge, ai-gateway: connect and DNS blocked; postgres and ollama: connect blocked |
| 6.3 | Network topology | PASS | closed | `app`, `ai`, `data` internal; `edge` holds only web; `ai` holds the gateway and ollama; `data` holds core, knowledge, postgres |
| 6.4 | Only web is published, and it reaches every service | PASS | closed | `/api/core`, `/api/knowledge`, `/api/gateway` health 200 |
| 6.5 | Latvian search with the local embedder | FAIL | closed | keyword only: the index holds hosted vectors (finding 5) |
| 6.6 | Cited Latvian answers on the local model | PARTIAL | closed | 2 of 3 answered, in 70 and 72 s; one refused `invalid_answer` after 107 s |
| 6.7 | Medic-level and off-topic questions refused | PASS | closed | `medic_level` in 0.0 s; the weather question `no_source`, but after 84 s, because the model ran |
| 6.8 | Free-text grading on the local model | FAIL | closed | 76.5 s; the quote did not check out (`ai_unverified`), so the answer waits for a human |
| 6.9 | Answer latency under 20 s (SPEC section 10) | FAIL | closed | 70 to 107 s on CPU; the reference laptop's GPU path was not tried |

Not covered: the GPU overlay, Wi-Fi physically off (closed mode makes the network unreachable by construction, which the probes show), the commander view, the content owner's question queue (approving AI drafts, covered by PR tests), learner4 (both groups), mobile widths, and contrast and keyboard checks (done on 2026-10-28 and not repeated).

## Findings

| # | Severity | Finding | Status |
|---|---|---|---|
| 1 | Blocker | With the hosted reasoning model, core's default grading budget (600 tokens) is used up by the model's reasoning. The gateway answers 502 "no answer text", core reads that as "AI off", and every free-text answer waits for a human. At 2000 tokens the same request grades in 17.6 s. The running demo stack has this defect now. | Fix on branch `infra/showcase-grading-token-budget` (the overlay sets 3000). Needs a merge and a rebuild of the demo stack. |
| 2 | Major | The instructor dashboard (ANA-07, NFR-12, old demo step 3) reads the lesson quizzes. Module tests, review requests, and AI grades never appear on it. | Not built. Needs a ticket: a dashboard over module tests. |
| 3 | Major | Learner Home reads only the lesson flow, so a published course reads as "no content approved". | Fixed on branch `web/qa-fixes-2026-10-31`. |
| 4 | Major | Latvian's "zero" plural form covers 10 to 20 and 30, so 16 modules read "Nav moduļu". | Fixed on `web/qa-fixes-2026-10-31`. |
| 5 | Major | Search matches vectors only from the model that embeds the query. The index holds `mistral-embed` vectors, so in closed mode the dense half returns nothing while the mode still says `hybrid`. No command re-embeds the corpus; a re-upload of all 16 decks would. | Needs a ticket: a re-embed command, and a mode that says `keyword` when no vector matches. |
| 6 | Major | The local model answers in 70 to 107 s on CPU, refuses one of three Latvian answers as invalid, and its grading quote fails verification. This is the risk the plan names ("local models write poor Latvian"). | Needs the owner: a GPU, a larger local model, or a human-graded closed mode. |
| 7 | Minor | "Scenāriji", a parked page, shows in the tab bar. | Fixed on `web/qa-fixes-2026-10-31` (the route stays). |
| 8 | Major | The assistant answers 2 of 5 TCCC questions in Latvian on the hosted model (QA 2026-10-28 #72, #50). | Open. Needs the corrected queries (#97) first. |
| 9 | Major | `scripts/verify-closed-mode.sh` ended with `docker compose down -v`, which also deletes the `ollama` volume: 10 GB of local models that take an online pull. | Fixed on branch `scripts/closed-mode-keep-model-volume`. |
| 10 | Major | Sessions end after 15 minutes: the endpoint exists, and the web app does not use it (#77). | Open. |

## Dead code and parked code

Nothing was deleted. The code below belongs to the lesson flow of lesson 1.4 and to the file-based content loader, which ADR-0015 superseded. It still runs, because other screens depend on it.

| Where | What | Depends on it |
|---|---|---|
| `services/core/app/content_loader.py`, `content_format.py`, `content_repo.py`, `content_tables.py`, `routes_content.py`; `content/` | The file-based loader. The core container still runs it at start. | The lesson screens |
| `services/core/app/quiz_*.py`, `routes_quiz.py`, `recommendations.py`, `dashboard.py` | Lesson quizzes with rules R1 and R2, recommendations, the group dashboard | The instructor dashboard, learner Home, `/learn`, `/lessons/*` |
| `web/src/pages/HomePage.tsx` (lesson branch), `LearnPage.tsx`, `LessonPage.tsx`, `LessonTestPage.tsx`, `DashboardPage.tsx` | The lesson screens | The same |
| `web/src/pages/ScenariosPage.tsx` | A labeled placeholder | Nothing; the route stays reachable by URL |
| `web/src/mock/*` | Sample data, switched on by `VITE_MOCK_*` variables | Development only |

Removal waits on finding 2: the instructor dashboard needs a module-test version before the lesson version can go.

## Acceptance of #111

| Criterion | Status |
|---|---|
| The path works end to end: upload, search, open the course, take the module test, AI-graded answer with a cited reason, request human review, report a problem | Met in hosted mode, after the grading-budget fix (finding 1). Not met in closed mode: search runs keyword-only and local grading does not verify (findings 5 and 6). |
| Every step is PASS, FAIL, or BLOCKED in a new QA report | Met: this report. |
| Missing pieces appear on the demo page as "not built" | The demo script in `docs/spec/SPEC.md`, section 3, lists them. No page in the app shows them yet. |

## Left behind

The QA copy runs as Docker project `zsqa` (containers, the volumes `zsqa_pgdata` and `zsqa_knowledge_blobs`, and the network set). It holds the QA uploads and attempts and never touches `zsdemo`. The `zs_ollama` volume was mounted into it as an external volume and is unchanged. Stop it with `docker compose -p zsqa down` and remove the two `zsqa_` volumes by name when the report is no longer needed. Never name `zs_ollama` in that cleanup.
