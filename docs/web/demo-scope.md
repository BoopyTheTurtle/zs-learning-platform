# Web demo scope

A record of the demo of 2026-10-30. The lesson screens, the `content/` loader, and their endpoints named below left with #171 (ADR-0015): Home, the course and module pages, and the group dashboard now read the database courses.

What the web app does for the Friday 2026-10-30 demo, what it needs, and what stays simulated. The look follows the owner's UI mockup (PR #53), which stays a style guide only: `web/src/demo/` is not merged and the real app copies none of its data or strings.

## Screens, endpoints, and what must exist

| Screen | Role | Endpoints | What must exist for it to work |
|---|---|---|---|
| Sign-in and demo profiles | all | `POST /v1/auth/login` | Core with `CORE_SEED_DEMO=1`. Demo profiles show on the dev server, or on a build made with `VITE_DEMO_PROFILES=1`. One click signs in when `web/.env.local` holds `VITE_DEMO_PASSWORD` (the value of `DEV_USER_PASSWORD`; the file is git-ignored). Without it the button fills in the handle. |
| Home (Sākums) | learner | `GET /v1/me/progress`, `GET /v1/me/recommendations`, `GET /v1/courses` | Approved lessons in `content/` and the loader run. Lesson 1.4 is `draft` until the content owner approves it. The "Jāatkārto" block needs wrong answers on a topic (rule R7). |
| Learning (Mācības) | learner | `GET /v1/courses`, `GET /v1/me/progress` | Same approved content. |
| Lesson | learner, instructor | `GET /v1/lessons/{id}`, `GET /v1/content/images/...` | Approved lesson. |
| Lesson test, missed part, retry | learner | `POST /v1/lessons/{id}/attempts`, `GET /v1/attempts/{id}`, `POST /v1/attempts/{id}/submit` | Approved lesson and questions. Lesson 1.4 questions also need a medical reviewer's approval. Rules R1 and R2 run in core. |
| Group dashboard | instructor | `GET /v1/groups`, `GET /v1/groups/{id}/dashboard` (polled every 5 s), `GET /v1/learners/{id}/recommendations` | Learners in the instructor's group who have answered questions. |
| AI helper (AI palīgs) | learner, instructor, content owner | `POST /v1/answer` (knowledge), `GET /v1/ai/status` | At least one approved document (35 English TCCC PDFs wait in `in_review`), and the gateway: the hosted showcase (Mistral Large 4 chat, `mistral-embed`, see `docker-compose.showcase.yml`) or the local models. Refusals work without approved documents. |
| Documents | instructor, content owner | `GET /v1/documents`, `GET /v1/documents/{id}/versions`, `POST /v1/documents`, `POST /v1/versions/{id}/approve`, `POST /v1/versions/{id}/revoke` | Knowledge service. Only the content owner sees approve and revoke. Approving a version embeds its chunks, so it needs the gateway. |
| AI switch | admin | `GET /v1/ai/status`, `PUT /v1/admin/ai` | Core. Each switch writes an `ai.switch` audit event. |
| Audit log | admin | `GET /v1/audit/verify`, `GET /v1/audit` | Core. The model name and version column appears when an entry's `detail` carries `model` and `model_version`; today's events do not, so the column stays hidden. |
| Services | admin | `GET /health` of core, knowledge, and the gateway (through the dev proxy) | The three services running. |

## Admin sees no learner data

The administrator holds access management only (PRN-09, SEC-19). The web app gives the admin no learner screen, and core answers 403 on learner records, dashboards, and recommendations once PR #64 merges (contract PR #63 first). Until then an admin who calls those endpoints by hand still gets answers.

## Simulated, not built

Each of these shows a visible "Simulēts" badge or a labelled placeholder, never real data.

| Item | Ticket or decision | Where it shows |
|---|---|---|
| Scenarios and AI grading | #16, #18 | Scenarios tab (placeholder) |
| Access grants and requests with end dates | #58 | Admin, Access (placeholder) |
| Commander view and readiness | not built | Demo profiles list (disabled row) |
| Module-end test | #60 | not shown; tests stay per lesson |
| Per-person answer history, learner-question analytics | #59 | not shown |
| Voice answers, offline and sync | not built | not shown |
| In-app course editing | ADR-0015: instructors create courses and tests in the app, the content owner approves; ticket #108 | not shown |

## Running it

```bash
cd web && npm ci
# optional: one-click demo sign-in; use the value of DEV_USER_PASSWORD from .env
echo "VITE_DEMO_PASSWORD=<DEV_USER_PASSWORD>" > .env.local
npm run dev            # http://localhost:5173, proxies to core 8001, knowledge 8002, gateway 8003
npm run lint && npm run build
```

Fonts (Geist, Geist Mono) are bundled by `@fontsource-variable`, so closed mode loads nothing from the internet. The theme (dark forest green or warm sand) is a per-browser choice stored in `localStorage`.
