# ZS Learning Platform

A learning platform for the Latvian National Guard (Zemessardze). It manages courses and assessments, and uses AI to answer questions over approved material, help instructors author content, and recommend what to study next. Prototype due Friday 2026-10-30.

Private repo. Synthetic and public data only (see [ADR-0008](docs/adr/0008-synthetic-data-only.md)).

## Start here

| Read | For |
|---|---|
| [docs/spec/SPEC.md](docs/spec/SPEC.md) | What we build, why, and the Friday demo |
| [docs/spec/requirements.csv](docs/spec/requirements.csv) | 98 requirements with IDs, priorities, and prototype scope |
| [docs/WORKFLOW.md](docs/WORKFLOW.md) | Branches, PRs, ownership, how agents work in parallel |
| [docs/adr/](docs/adr/) | Architecture decisions |
| [GLOSSARY.md](GLOSSARY.md) | Latvian ↔ English terms |
| [CLAUDE.md](CLAUDE.md) | Rules for AI agents working here |

## Run it

```bash
cp .env.example .env
docker compose up --build        # add --profile local-llm for Ollama
```

| URL | Service |
|---|---|
| http://localhost:5173 | web |
| http://localhost:8001/docs | core |
| http://localhost:8002/docs | knowledge |
| http://localhost:8003/docs | ai-gateway |

Run lint and tests for everything with `bash scripts/check.sh`.

## Layout

`services/{core,knowledge,ai-gateway}` FastAPI services · `web/` React UI · `contracts/` OpenAPI files · `infra/` database init · `eval/` Latvian eval set · `docs/` spec and decisions.
