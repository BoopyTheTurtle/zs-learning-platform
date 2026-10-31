# Search acceptance on the TCCC decks

Issue #97, requirement AST-07. This replaces judging search by the 66 synthetic questions ([2026-10-28-latvian-eval.md](2026-10-28-latvian-eval.md)). The test: about 20 real Latvian queries over the 16 TCCC decks, each with the deck and slides where the answer sits. A query hits when the right deck and slide appear in the top three results.

Status: **baseline on the reviewed deck queries, 2026-10-31.** The owner corrected the 20 queries and set them `reviewed`. The PDF queries wait for the owner's PDFs.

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

Run of 2026-10-31 over the 16 loaded decks, on the 20 queries the owner reviewed.

| Item | Value |
|---|---|
| Date | 2026-10-31 |
| Commit | `5ec7ef2` (main) |
| Embedding model and search mode | `mistral-embed` through the gateway (hosted showcase); `hybrid` on all 20 queries, none fell back to `keyword`, no errors |
| Queries (reviewed / total) | 20 / 20 |
| hit@1 | 7 of 20 (35%) |
| hit@3 | 14 of 20 (70%) |
| Misses and why | See below |

The saved run is `eval/results/20261031-195839-search.json`. The check in AST-07 is the right document in the top 3 for each acceptance query; 14 of 20 meet it.

Misses, six of 20:

- Right deck, wrong slide: tccc-02 (rank 4), tccc-04 (rank 2), tccc-05 (rank 1), tccc-20 (rank 3). For each, search returned other slides of the expected deck or a neighbour of the expected slide. Whether that is a miss or an incomplete key is the owner's call, slide by slide: if a returned slide also answers the question, add it to `expect` and run again.
- Right slide at rank 4, below the top 3: tccc-15.
- No expected slide in the top 5: tccc-18.

Before the review, the same 20 queries as drafted scored hit@1 6 of 20 and hit@3 12 of 20 (`eval/results/20261031-113041-search.json`). After the review, two more queries reach the top 3 (12 before, 14 now).

Closed mode changes the number. The index holds `mistral-embed` vectors, and a query embedded by the local model matches none of them, so the dense half of the search contributes nothing and the mode still reports `hybrid`. A closed-mode run needs the decks embedded again with the local embedder first (see the QA report of 2026-10-31).

The deck half of #97 is done with this run. The PDF half waits for the owner's PDFs and queries (`eval/data/search_queries_pdf.yaml`); the same command scores them.
