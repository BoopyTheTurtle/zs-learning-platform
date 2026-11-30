# Working together: four people, many agents

The rules keep parallel work from colliding. They apply to people and to AI agents alike.

## Ownership

One directory has one owner team (see `.github/CODEOWNERS`). Work inside your area freely. A change outside your area goes to that area's owner as a small PR or an issue; do not edit it in passing.

| Area | Owners |
|---|---|
| `services/core/` | A (`AgateKa`), Em (`Emils-T`) |
| `services/knowledge/` | A (`AgateKa`), Ed (`BoopyTheTurtle`) |
| `services/ai-gateway/`, `eval/`, `infra/`, `.github/` | Ed |
| `web/` | S (`sintijamarkus`) |
| `content/` | Content owner (to be named; Ed until then). Content authors do not edit code; code authors do not edit wording or answers |
| `contracts/` | All four; every owner of an affected service approves |
| `docs/`, root files | Ed; anyone may propose |

## Branches

- `main` stays releasable. Nobody pushes to it directly after bootstrap (Monday 2026-10-26); the hooks below enforce this locally.
- Branch from `main`, name it `<area>/<topic>`: `knowledge/chunking`, `core/proposals-api`, `web/login`, `contracts/search-v1`.
- Keep branches under two days old. Merge small and often; rebase on `main` before opening the PR.
- Squash-merge. The PR title becomes the commit message: `area: imperative summary`.
- Never force-push `main`. Force-push your own branch only before review starts.

## Pull requests

- Aim for under 400 changed lines. Split larger work.
- One approval from an owner of each touched area. Authors do not merge their own PR without that approval.
- CI must pass: lint, tests, contract conformance, secret scan.
- Fill in the PR template: what changed, which requirement IDs it covers, how you tested it.

## Contract-first changes

A change to anything in `contracts/` goes in its own PR, merged before the code that depends on it. Callers then build against the new contract with mocks while the provider catches up. Never edit a contract inside a feature PR.

## Shared files

`docker-compose.yml`, `.env.example`, `contracts/`, and root configs are shared. Change them in separate small PRs, and merge them within the hour.

## Database migrations

Each service owns its schema and its `migrations/` directory. Name migrations with a timestamp prefix (`20261027_1430_add_proposals.py`) so independent branches rarely collide. Never edit a merged migration; add a new one.

Core's migrations run as `core_owner`, which owns the `core` schema; set `CORE_MIGRATION_DATABASE_URL` to its connection. Core serves as `core_app`, which owns nothing. A migration that adds a core table grants `core_app` the rights that table needs in the same file; no default privilege does it (SEC-25).

## Agents

Each person runs their AI agents in a separate git worktree per task:

```bash
git worktree add ../zs-<topic> -b <area>/<topic> origin/main
```

Rules for agents (also in `CLAUDE.md`):

1. Read `CLAUDE.md`, the spec section for your task, and the relevant contract before coding.
2. Stay inside your task's directory. Report, do not fix, problems elsewhere.
3. Never commit secrets, `.env` files, real documents, or model weights.
4. Run the service's tests and lint before pushing.
5. Cite requirement IDs (`AST-02`) in PR descriptions and test names where they apply.
6. Run the preflight below before starting the stack. State the branch and commit you run.

## Running the stack locally

Run this preflight before `docker compose up`. Each check below comes from a failure on 2026-10-31.

1. **Branch.** `git branch --show-current` and `git fetch`, then `git rev-list --count HEAD..origin/main`. Run the app from up-to-date `main`, or a branch rebased on it. A stale branch lacks migrations that the shared database volume already applied, and core and knowledge exit with `Can't locate revision`. Login then fails with a proxy error, because the web app cannot reach core.
2. **`.env`.** Compare its keys with `.env.example`. An old `.env` without `CORE_ENV` stops compose before anything starts.
3. **Project and volumes.** Compose names the project after the folder, and data lives in `<project>_pgdata` and `<project>_knowledge_blobs`. A different project name shows an empty or older database. If a course looks gone, list `docker volume ls` and look in the other volumes before suspecting data loss. Never `docker compose down -v`.
4. **Demo stack.** The published TCCC course and the hosted Mistral showcase (ADR-0014) belong to project `zsdemo`:

   ```bash
   docker compose -p zsdemo --env-file <demo .env> \
     -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.showcase.yml up --build -d
   ```

   Never swap in the mock gateway for a demo.
5. **Gateway and provider.** If answers fail with `HTTP 502`, the knowledge log hides the reason. Call the gateway with a test token, or the provider directly, and read the body. Provider quirks live in the adapter (`services/ai-gateway/app/providers/`). Example: Mistral Large 4 answers HTTP 400 to `temperature: 0` unless `top_p` is 1 (fixed in #136).

## Moving an existing database to the owner-role split

A database built before #189 has `core_app` as the owner of the `core` schema and no `core_owner`. Core now migrates as `core_owner` at start, so on such a database core stops at the migration step. Move each existing stack once, before its first start on the new code. A new database needs no move: the init script builds the split.

`infra/postgres/move-to-owner-role.sh` does the move in one transaction. It creates `core_owner`, moves what `core_app` owns in the `core` schema to it, and grants `core_app` the rights that the migration `core_app_grants` gives. It changes roles, ownership, and grants only: every row, table, and volume stays, the published course and the model weights included. Nothing runs it at container start.

The script takes the compose project as its argument and acts on that project's running `postgres` container. Without `--apply` it runs the move and rolls back. It stops, and changes nothing, when core still runs, when the database has no `core` schema, or when a role other than `core_app` owns an object in the schema.

For the demo stack, project `zsdemo`:

1. Add `CORE_OWNER_DB_PASSWORD` to the demo `.env`.
2. Stop core and leave `postgres` running: `docker compose -p zsdemo --env-file <demo .env> stop core`.
3. Give the shell the same password, then run the dry run and the move:

   ```bash
   read -rs CORE_OWNER_DB_PASSWORD && export CORE_OWNER_DB_PASSWORD
   bash infra/postgres/move-to-owner-role.sh zsdemo
   bash infra/postgres/move-to-owner-role.sh zsdemo --apply
   ```

4. Start the stack with the demo command in the preflight above. Core applies the remaining migrations as `core_owner`.
5. Prove the roles: `COMPOSE_PROJECT_NAME=zsdemo bash infra/postgres/verify-roles.sh`.

A second run moves nothing. Every run sets `core_owner`'s password, so a run with the right value corrects a mistyped one.

## Enforcing the rules without GitHub protection

GitHub enforces branch protection on private repos only with a paid plan, and ours has none. Three layers stand in, from soft to hard:

1. **Convention.** The rules in this file and in `CLAUDE.md`. Agents read `CLAUDE.md` first.
2. **Local hooks.** Run `bash scripts/setup-hooks.sh` once per clone. It installs a secret scan, a block on commits made on `main`, and a native `pre-push` hook that refuses any push that updates or deletes `main` on the remote, including `git push origin feature:main`. Worktrees share the clone's hooks. A person can bypass hooks with `--no-verify`; agents never do.
3. **CI after the fact.** The `main-guard` job fails the run on `main` when a commit arrived without a pull request, so a direct push shows up as a red mark.

The owner's emergency override is `ZS_ALLOW_MAIN_PUSH=1 git push ...`. Agents never use it.

When a plan with branch protection becomes available, run `scripts/protect-main.sh` once. It requires a pull request, one approval, code-owner review, and passing checks.

## Daily rhythm

- 09:30 stand-up (15 minutes): yesterday, today, blockers, contract changes needed.
- Merge to `main` at least daily; tag the evening `main` as `demo-YYYYMMDD`.
- Friday 2026-10-30: feature freeze at 12:00; only fixes after.
