# CLAUDE.md

Guidance for AI agents working in this repo. Humans: read it too.

## What this is

A learning platform for the Latvian National Guard (Zemessardze). Prototype due Friday 2026-10-30; the design must grow into the full product. Read `docs/spec/SPEC.md` first. Customer requirements are in Latvian: `docs/requirements/`. Requirement IDs live in `docs/spec/requirements.csv`. Domain terms: `GLOSSARY.md`.

## Non-negotiable rules (the five principles)

1. **Neutrality:** vendor SDKs, model names, and cloud services appear only inside adapters (`services/ai-gateway/app/providers/`). Docs say "X or equivalent".
2. **Modularity:** services talk only through `contracts/*.openapi.yaml`. Never read another service's tables. Never touch ILIAS's database.
3. **Switchability:** model, provider, embedder, and vector store change by config. Never hard-code them.
4. **Human control:** AI reads; humans write. AI output becomes a `draft` proposal. Never add an endpoint or job that lets AI publish, change approved content, finalize an assessment, change access rights, or trigger an adverse measure.
5. **Security by design:** no real customer documents, no secrets in git, classification checks on every retrieval, audit events on every approval, publication, revocation, and role change.

## Layout

| Path | Contents | Owner |
|---|---|---|
| `services/core/` | FastAPI: identity, courses, quizzes, progress, recommendations, proposals, audit | A, Em |
| `services/knowledge/` | FastAPI: ingestion, versions, index, search, answers | A, Ed |
| `services/ai-gateway/` | FastAPI: OpenAI-compatible model gateway | Ed |
| `web/` | Vite, React, TypeScript; Latvian first | S |
| `contracts/` | OpenAPI files, the source of truth for service interfaces | all |
| `infra/` | Postgres init (schemas and roles), compose helpers | Ed |
| `eval/` | Latvian eval set and harness | Ed |
| `docs/` | spec, ADRs, workflow, security | Ed |

## Commands

```bash
cp .env.example .env            # first time only
docker compose up --build       # whole stack; local LLM: --profile local-llm
make test                       # every service's tests
make lint                       # ruff + web lint
cd services/<name> && uv run pytest        # one service
cd services/<name> && uv run uvicorn app.main:app --reload --port <port>
cd web && npm ci && npm run dev
```

Ports: web 5173, core 8001, knowledge 8002, ai-gateway 8003, postgres 5432, minio 9000/9001, ollama 11434.

## Working rules

Follow `docs/WORKFLOW.md`: branch `<area>/<topic>`, small PRs, contract changes in their own PR first, one worktree per task. Stay inside your task's directory. Match the surrounding code's style. Test names cite requirement IDs where they apply.

## Writing

Prose in docs follows the short-sentence, active-voice style of the existing docs: omit needless words, name the actor, state things positively, one topic per paragraph.
