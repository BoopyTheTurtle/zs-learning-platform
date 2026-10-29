# Search acceptance on the TCCC decks

Issue #97, requirement AST-07. This replaces judging search by the 66 synthetic questions ([2026-10-28-latvian-eval.md](2026-10-28-latvian-eval.md)). The test: about 20 real Latvian queries over the 16 TCCC decks, each with the deck and slides where the answer sits. A query hits when the right deck and slide appear in the top three results.

Status: **queries drafted, baseline not run.** The decks are not loaded yet (#95 loads them).

## What is in place

- `eval/data/search_queries.yaml`: 20 draft queries, every one `draft, unreviewed`. They cover all 16 decks; 6 cross modules.
- `eval/data/search_queries_pdf.yaml`: empty, for the owner's queries over the longer PDFs.
- `eval/zs_eval/search.py` and `python -m zs_eval search`: the harness. Format and matching rules: [eval/data/SEARCH.md](../../eval/data/SEARCH.md).

## Before the run

1. The owner corrects the Latvian in each query and the expected slides, then sets `status: reviewed`. Until then the numbers are a smoke test, not a result.
2. #95 has loaded the 16 decks, and each deck renders and is searchable.
3. The owner supplies the PDFs and adds their queries to `search_queries_pdf.yaml`.

## How to run it

Start the dev stack with the decks loaded, then:

```bash
cd eval
uv sync
uv run python -m zs_eval search --check                 # validate the query files; no request
export JWT_SECRET=...                                    # the knowledge service's secret
export EVAL_KNOWLEDGE_URL=http://localhost:8002          # default
uv run python -m zs_eval search                          # all queries
uv run python -m zs_eval search --only-reviewed          # the corrected ones only
```

Settings, from `eval/config.yaml`:

| Setting | Meaning |
|---|---|
| `EVAL_KNOWLEDGE_URL` | Knowledge service address. Default `http://localhost:8002`. |
| `EVAL_SEARCH_TOKEN` | A ready bearer token. If unset, the harness signs one with `JWT_SECRET` (subject `service:eval`). |
| `EVAL_SEARCH_CLEARANCE` | Clearance claim of the signed token. Default `public`. Raise it only if the decks load above `public`; a learner sees only what their clearance allows. |
| `--top-k` | Results requested, 3 to 20. Default 5. Hit@3 needs at least 3. |

The run prints one line per query, hit@1 and hit@3, and each miss with the expected deck and pages and the top results returned (title, page, score, snippet). It saves `eval/results/<time>-search.json` with ranks, titles, and pages. The saved file holds no snippets, so no deck text enters git.

A deck title that does not resemble its file name makes every query on that deck miss. If the first run shows that, add the title to `aliases` in the query file, or fix the title in the service.

## Baseline

<!-- PLACEHOLDER: no run has been made. Fill this section after the first reviewed run on the loaded decks. Record the date, the commit, the embedding model the gateway served, the search mode (`hybrid` or `keyword`), the number of reviewed queries, hit@1, hit@3, and the misses. Do not edit numbers in by hand from memory. -->

| Item | Value |
|---|---|
| Date | not run |
| Commit | not run |
| Embedding model and search mode | not run |
| Queries (reviewed / total) | not run |
| hit@1 | not run |
| hit@3 | not run |
| Misses and why | not run |

Issue #97 stays open until this table holds a real run.
