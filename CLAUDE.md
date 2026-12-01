# CLAUDE.md

Guidance for AI agents working in this repo. Humans: read it too.

## What this is

A learning platform for the Latvian National Guard (Zemessardze). Prototype due Friday 2026-10-30; the design must grow into the full product. Read `docs/spec/SPEC.md` first. Customer requirements are in Latvian: `docs/requirements/`. Requirement IDs live in `docs/spec/requirements.csv`. Domain terms: `GLOSSARY.md`.

## Non-negotiable rules (the five principles)

1. **Neutrality:** vendor SDKs, model names, and cloud services appear only inside adapters (`services/ai-gateway/app/providers/`). Docs say "X or equivalent".
2. **Modularity:** services talk only through `contracts/*.openapi.yaml`. Never read another service's tables. Never touch ILIAS's database.
3. **Switchability:** model, provider, embedder, and vector store change by config. Never hard-code them.
4. **Human control:** AI reads; humans write. AI output becomes a `draft` proposal. Never add an endpoint or job that lets AI publish, change approved content, finalize an assessment, change access rights, or trigger an adverse measure.
5. **Closed by default:** the closed-mode proof runs on the local model with the network off. Hosted models are for development and the labeled showcase on public content only (ADR-0014): the gateway needs `GATEWAY_HOSTED_SHOWCASE`, a host allow-list, and `docker-compose.showcase.yml`, and never runs hosted in prod. Never add a route out of the `app`, `ai`, or `data` networks, and never send non-public data to a hosted provider.
6. **Safety-critical content:** in safety-critical courses the AI narrates and approved content decides (ADR-0011). Never write medical content from memory; never edit `content/` unless asked.
7. **Model provenance:** never add, name, pull, or evaluate a model from China, Russia, or another state not friendly to NATO, or a derivative of one (ADR-0013). Every model goes into `docs/models/register.md` first. Ask the owner before pulling any weights.
8. **Security by design:** no real customer documents, no secrets in git, classification checks on every retrieval, audit events on every approval, publication, revocation, and role change.

## Layout

| Path | Contents | Owner |
|---|---|---|
| `services/core/` | FastAPI: identity, courses, quizzes, progress, recommendations, proposals, audit | A, Em |
| `services/knowledge/` | FastAPI: ingestion, versions, index, search, answers | A, Ed |
| `services/ai-gateway/` | FastAPI: OpenAI-compatible model gateway | Ed |
| `web/` | Vite, React, TypeScript; Latvian first. The image serves the built bundle from a static server (nginx or equivalent, replaceable) | S |
| `contracts/` | OpenAPI files, the source of truth for service interfaces | all |
| `infra/` | Postgres init (schemas and roles), compose helpers | Ed |
| `eval/` | Latvian eval set and harness | Ed |
| `content/` | Approved course content as files; content owner approves | content owner |
| `docs/` | spec, ADRs, workflow, security | Ed |

## Commands

```bash
cp .env.example .env            # first time only
bash scripts/setup-hooks.sh     # once per clone: secret scan and the main-branch guard
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build   # dev: ports published
docker compose up --build       # closed mode: only web is reachable; local LLM: --profile local-llm
bash scripts/check.sh           # lint and test everything, as CI does
bash scripts/verify-closed-mode.sh   # prove no service can reach the internet in closed mode
bash infra/postgres/move-to-owner-role.sh <compose project>   # once per database built before #189: dry run; --apply commits (docs/WORKFLOW.md)
docker compose exec knowledge uv run --no-dev python -m app.tools.reindex   # once per database built before #221, and after a change to the chunker or the index text: chunk, index, and embed published versions again; --dry-run counts; safe to repeat
docker compose exec knowledge uv run --no-dev python -m app.tools.embeddings   # after a change of the embedding model (and KNOWLEDGE_EMBEDDING_DIMENSIONS): build its table, embed, switch search to it; --dry-run counts; safe to repeat
bash scripts/pull-models.sh          # once, online: pull the local models named in .env
bash scripts/gateway-smoke.sh        # chat and embeddings through the gateway on the local model
cd services/<name> && uv run pytest        # one service
cd services/<name> && uv run uvicorn app.main:app --reload --port <port>
cd services/<core|knowledge> && uv run alembic upgrade head                  # needs CORE_MIGRATION_DATABASE_URL (role core_owner) / KNOWLEDGE_DATABASE_URL_RW
cd services/<core|knowledge> && uv run alembic revision -m "what changed"   # new migration; never edit a merged one
TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:55432/postgres uv run pytest   # database tests on your own Postgres; unset uses an embedded one
cd web && npm ci && npm run dev            # dev server on the host; no compose file runs it
cd web && npm run lint && npm test         # type check and the web tests, as CI runs them
```

Ports (dev overlay): web 5173, core 8001, knowledge 8002, ai-gateway 8003, postgres 5432, ollama 11434. Closed mode publishes only web. The host dev server takes 5173, or 5174 while the stack's web holds 5173.

## Working rules

`main` has no GitHub protection on our plan, so these rules are the enforcement. Never commit on or push to `main`, and never use `--no-verify` or `ZS_ALLOW_MAIN_PUSH`: work on a branch and open a PR. Follow `docs/WORKFLOW.md`: branch `<area>/<topic>`, small PRs, contract changes in their own PR first, one worktree per task. Stay inside your task's directory. Match the surrounding code's style. Test names cite requirement IDs where they apply. Before you start the stack, run the preflight in `docs/WORKFLOW.md` (branch up to date with `origin/main`, `.env` matches `.env.example`, right compose project and volumes).

## Writing

Prose in docs follows the short-sentence, active-voice style of the existing docs: omit needless words, name the actor, state things positively, one topic per paragraph.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for BoopyTheTurtle/zs-learning-platform, used through the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
