# ZS Learning Platform

A learning platform for the Latvian National Guard (Zemessardze). It manages courses and assessments, and uses AI to answer questions over approved material, help instructors author content, and recommend what to study next. Prototype due Friday 2026-10-30.

Private repo. Synthetic and public data only (see [ADR-0008](docs/adr/0008-synthetic-data-only.md)).

## Start here

| Read | For |
|---|---|
| [docs/spec/SPEC.md](docs/spec/SPEC.md) | What we build, why, and the Friday demo |
| [docs/spec/requirements.csv](docs/spec/requirements.csv) | 129 requirements with IDs, priorities, and prototype scope |
| [docs/WORKFLOW.md](docs/WORKFLOW.md) | Branches, PRs, ownership, how agents work in parallel |
| [docs/adr/](docs/adr/) | Architecture decisions |
| [docs/spec/CROSSWALK.md](docs/spec/CROSSWALK.md) | How the TCCC CLS MVP spec merges into this one |
| [GLOSSARY.md](GLOSSARY.md) | Latvian ↔ English terms |
| [CLAUDE.md](CLAUDE.md) | Rules for AI agents working here |

## Run it

```bash
cp .env.example .env
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build   # development
docker compose up --build                                                    # closed mode: only web is reachable
```

The `web` container is a static web server (nginx or equivalent, replaceable) that serves the built bundle and proxies `/api/core` and `/api/knowledge`. To work on the web app, run the dev server on the host: `cd web && npm ci && npm run dev`. It takes the next free port (5174) while the stack holds 5173.

Add `--profile local-llm` for the Ollama model runtime. Pull model weights once while online: add `-f docker-compose.online.yml`. Never use the dev or online overlays for a demo.

| URL (dev overlay) | Service |
|---|---|
| http://localhost:5173 | web (also in closed mode) |
| http://localhost:8001/docs | core |
| http://localhost:8002/docs | knowledge |
| http://localhost:8003/docs | ai-gateway |

## Local model

The gateway talks to any OpenAI-compatible server. To run one locally with Ollama:

```bash
# 1. In .env: GATEWAY_PROVIDER=openai_compatible and the two model names (see .env.example)
bash scripts/pull-models.sh                      # once, online: downloads the models into a volume
docker compose --profile local-llm up -d         # closed mode: the model answers the gateway alone
bash scripts/gateway-smoke.sh                    # chat, embeddings, limits, audit log
```

On an NVIDIA GPU add `-f docker-compose.gpu.yml` to the compose commands. Changing the model is a config change: edit the model names in `.env`, pull them, and run `docker compose up -d ai-gateway`.

Each embedding model gets its own table: a vector column of fixed size and an approximate index (#253). `KNOWLEDGE_EMBEDDING_DIMENSIONS` gives that size, and knowledge refuses a vector of any other size. To swap the embedding model, set the new model name and its size in `.env`, restart the gateway and knowledge, then build the new table and switch search to it:

```bash
docker compose exec knowledge uv run --no-dev python -m app.tools.embeddings --dry-run   # name the model, count the chunks
docker compose exec knowledge uv run --no-dev python -m app.tools.embeddings             # build, embed, switch
```

Until the command creates the new table, uploads answer 503; until it switches, search runs on keywords. The command switches only when every published chunk has its vector, drops the old table, and embeds only what is missing on a second run.

Hosted showcase (public content only, labeled, off by default): see [ADR-0014](docs/adr/0014-hosted-showcase-exception.md) and `docker-compose.showcase.yml`.

Search reads each passage with its document title and heading path, and ignores missing diacritics. Documents uploaded before that change (#221) gain it when a command chunks the published versions again from their stored originals, then indexes and embeds them (#312). It keeps every version id, page, safety-critical mark, and classification, stores each version's coverage, and a second run writes the same chunks and index:

```bash
docker compose exec knowledge uv run --no-dev python -m app.tools.reindex --dry-run   # count the versions
docker compose exec knowledge uv run --no-dev python -m app.tools.reindex             # chunk, index, and embed them again
```

Add the stack's `-p <project> --env-file <file>` and overlays as you start it. The command needs the gateway and its embedding model, and exits 1 when a version could not be embedded; that version stays as it was.

Run lint and tests for everything with `bash scripts/check.sh`. Prove closed mode with `bash scripts/verify-closed-mode.sh` (add `--overlays` to check the dev and online overlays). For a Wi-Fi-off demo, build while online, then start with `docker compose up --no-build`.

## Layout

`services/{core,knowledge,ai-gateway}` FastAPI services · `web/` React UI · `contracts/` OpenAPI files · `content/` retired course files that nothing reads (ADR-0015) · `infra/` database init · `eval/` Latvian eval set · `docs/` spec and decisions.
