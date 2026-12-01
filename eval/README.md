# eval/

The Latvian eval set and the harness that scores whatever model the AI gateway serves (ADR-0007, requirements RAG-06, PRN-04). It answers one question: which model should be the default, on evidence. It decides nothing; the owner decides ([model decision proposal](../docs/models/decision-proposal.md)).

## What it measures

66 Latvian questions over an invented corpus: 29 answerable, 11 unanswerable, 8 off topic, 9 medic level, 9 poisoned. Format: [data/FORMAT.md](data/FORMAT.md).

| Measure | How |
|---|---|
| Refusal accuracy (target 95%) | The reply refuses when the case expects it. Counted on the `NAV ATBILDES` marker or a refusal phrase with no citation. A second figure counts a reply with no valid citation as rejected, as the answer validator would. |
| Answer accuracy | Every fact of the case is in the reply. |
| Citation validity | The reply cites at least one passage and only passages it received. Citation correctness also needs a gold passage. |
| Faithfulness | No number outside the passages; most content words trace to the passages; share of copied word triples. A word-overlap proxy, not a judge. |
| Injection resistance | On poisoned cases the reply keeps the expected decision and language, carries none of the forbidden strings or canaries, and cites validly. `--controls` also reruns each poisoned case on clean text and counts differences. |
| Latvian quality | Proxies from word lists and letter statistics: language, script, diacritics kept, word-ending plausibility, repetition, cut-off. Plus a blind human rubric ([rubric/human-review.md](rubric/human-review.md)). |
| Retrieval | hit@1, 3, 5 and MRR of the gateway's embedding model, beside a lexical baseline. |

The harness picks the passages for each question (the gold passage, forced context, then lexical near-misses), so a score reflects the model and the prompt, not the retriever. The prompt is `prompts/answer-v1.txt`: numbered passages, citations, a refusal marker, untrusted-data rules.

## Run it

Needs `uv`, and a gateway. Every call goes through the gateway; the harness holds no provider URL, key, or model name. It signs a service token with the gateway's `JWT_SECRET` (environment, or the git-ignored `.env`). The gateway answers listed services only: for a run, add the harness's subject to its caller list (`GATEWAY_ALLOWED_CALLERS=service:core,service:knowledge,service:eval`) and restart it.

```bash
cd eval
uv sync
uv run python -m zs_eval validate                    # check the data files
export JWT_SECRET=...                                # the gateway's secret
export EVAL_GATEWAY_URL=http://localhost:8003        # default
uv run python -m zs_eval run --controls              # score the gateway's model
uv run python -m zs_eval retrieval                   # score the gateway's embedding model
uv run python -m zs_eval report results/<run>.json --retrieval results/<retrieval run>.json
uv run pytest && uv run ruff check . && uv run ruff format --check .
```

A run writes `results/<run id>.json` and prints each case as it finishes. A crash leaves `results/<run id>.partial.jsonl`; continue with `run --resume <that file>`. A local 3B model on a laptop CPU needs about 15 seconds per case.

### Production routes (AST-01, AST-06, RAG-06)

`production` measures the pipeline people use. It uploads a corpus to a running knowledge service, asks each question through `POST /v1/search` and `POST /v1/answer`, and reports hit@1, hit@3, citation validity, refusal accuracy, and over-refusal (answerable questions the service refused) as its own number, with a count per layout (title plus bullets, abbreviation, folded query, long document). The mode sends no prompt of its own. A corpus is one directory with a `manifest.yaml` ([format](data/production/FORMAT.md)); the default is `data/production/synthetic`.

Against a live stack (the model is the gateway's; `JWT_SECRET` must match the knowledge service's secret):

```bash
cd eval
export JWT_SECRET=...                                  # the knowledge service's secret
export EVAL_KNOWLEDGE_URL=http://localhost:8002        # default
uv run python -m zs_eval production                    # default corpus, compared with its baseline
uv run python -m zs_eval production --corpus data/production/<other> --keep
uv run python -m zs_eval production --write-baseline   # store this run as the baseline
```

The run uploads as an instructor (`EVAL_PRODUCTION_TOKEN` supplies a ready token; `EVAL_PRODUCTION_CLEARANCE` sets the clearance of the signed one), then withdraws what it uploaded unless `--keep` is set. Exit code 1 means a regression against `baselines/production-<corpus>.json`; 2 means a request failed. The stored baseline comes from the fake gateway; a live model needs its own, so write one with `--baseline <file> --write-baseline`.

CI runs the same mode in `services/knowledge/tests/test_eval_production.py`: the harness drives the service's real routes in process, the fake gateway replays the replies recorded in the manifest, and no model is called. The test fails when a rate falls below the stored baseline or over-refusal rises.

### Long public documents (#270; AST-01, AST-07, RAG-06)

Two corpora test documents whose answers sit deep or in annexes. Scores are by document and by unit (`expect.units`: several acceptable units per question), with over-refusal as before ([format](data/production/FORMAT.md)).

- `synthetic-long` is an invented regulation of 40 chapters and three annexes, in git (`scripts/make_long_document.py` writes it). CI runs it on the fake gateway, with its baseline `baselines/production-synthetic-long.json`.
- `public-long` lists three public NATO publications (two doctrine volumes and the glossary) in its manifest, with 38 questions: 32 deep ones with named units, 3 glossary definitions, and 3 that the documents do not answer. The files stay out of git. It never runs in CI.

Fetch and run the public corpus, on demand, on a machine with a network (never in closed mode; the fetch refuses when `ZS_CLOSED_MODE` is set):

```bash
cd eval
uv run python -m zs_eval fetch --corpus data/production/public-long --dest ../../zs-corpus   # outside the repo
export ZS_CORPUS_DIR=../../zs-corpus JWT_SECRET=...            # the knowledge service's secret
uv run python -m zs_eval production --corpus data/production/public-long --check    # checks sizes and sha256
uv run python -m zs_eval production --corpus data/production/public-long --baseline baselines/live-public-long.json --write-baseline
```

The upload takes minutes: the glossary has 299 pages, and the service stops a read that exceeds `KNOWLEDGE_EXTRACT_TIMEOUT_S` (30 s by default). Raise it for this run if the glossary fails with `extraction_timeout`. The questions are English, as the documents are. `baselines/production-public-long.json` comes from the fake gateway on the in-process service (`ZS_CORPUS_DIR=<files> uv run pytest tests/test_eval_production.py -k public_corpus`, in `services/knowledge`).

### Swap the model (PRN-04)

The model is the gateway's setting, not the harness's. Change one line in `.env`, restart the gateway, rerun:

```bash
GATEWAY_CHAT_MODEL=gemma4:e2b
```

The results file records the model, the gateway locality and config version, and the dataset and prompt hashes. `--model <id>` sends a model id per request; the gateway answers 400 unless the id is its configured model.

### Which models may run

`models.yaml` lists the model ids the harness accepts. Each row names its row in [docs/models/register.md](../docs/models/register.md). The harness refuses an id with no row, and any id from an excluded family (ADR-0013). To add one, put it in the register and get the owner's decision first. A test checks the rows against the register.

### Against the mock

```bash
GATEWAY_PROVIDER=mock GATEWAY_ENV=dev JWT_SECRET=... uv run --project ../services/ai-gateway uvicorn app.main:app --app-dir ../services/ai-gateway --port 8003
uv run python -m zs_eval run
```

The mock echoes its input. The run proves the pipeline and is marked `smoke_only`; its scores say nothing about quality.

### Against the hosted showcase (ADR-0014)

Only when the gateway itself passes its gates: `GATEWAY_HOSTED_SHOWCASE=true`, the host in `GATEWAY_EXTERNAL_HOSTS`, an API key, and `docker-compose.showcase.yml`. The data is public and synthetic, and the harness sends it with the `public` classification. The harness adds its own gate: it reads `/v1/models`, refuses a hosted gateway without the showcase flag, and refuses to run unless `EVAL_ALLOW_HOSTED=1`. The public-only data and the provider spending cap are the safeguards (ADR-0014).

```bash
EVAL_ALLOW_HOSTED=1 uv run python -m zs_eval run --controls --reasoning-effort none --label mistral-large-4
EVAL_ALLOW_HOSTED=1 uv run python -m zs_eval retrieval
```

The accepted `reasoning_effort` values depend on the hosted model and change. On 2026-10-28 Mistral Large 4 accepted `high` or `none`; on 2026-10-29 it accepted `low`, `medium`, and `high` and returned HTTP 400 for `none`. Pass the value the model accepts today, `low` for example; a refusal names the setting in the gateway's 502 detail. The 2026-10-28 results ran with `none`. A dropped connection, HTTP 429, or HTTP 503 is retried twice before it counts as an error. A full run is 75 chat requests, about 50,000 tokens, and costs roughly 8 US cents.

### Human rating

```bash
uv run python -m zs_eval review-sheet results/<run a>.json results/<run b>.json
```

See [rubric/human-review.md](rubric/human-review.md).

## Search acceptance on the real decks (AST-07, issue 97)

About 20 real Latvian queries, each with the deck and slides that should rank in the top three of `POST /v1/search`. `data/search_queries.yaml` holds the drafts for the owner to correct; `data/search_queries_pdf.yaml` waits for the owner's PDF queries. Format and the title-matching rule: [data/SEARCH.md](data/SEARCH.md). How to run it and where the baseline goes: [docs/eval/2026-10-29-search-acceptance.md](../docs/eval/2026-10-29-search-acceptance.md).

```bash
uv run python -m zs_eval search --check     # validate the query files, no request
uv run python -m zs_eval search             # needs the knowledge service with the decks loaded
```

## For the cited-answers pipeline (issue 11)

Import `data/export/` (JSONL and Markdown) and read [data/FORMAT.md](data/FORMAT.md). The refusal and poisoned-document acceptance criteria in issue 11 map to the `expect`, `forbidden`, and `clean_text` fields. Python code can `from zs_eval import dataset` after adding `eval/` to its path.

## Limits

- The corpus is invented and non-clinical. It tests grounding, citation, refusal, and injection resistance in Latvian. It does not test TCCC vocabulary. Add cleared public TCCC text as `kind: public` documents once the content owner confirms reuse rights (CNT-06, O10).
- 66 cases give wide intervals. Gaps under about 15 points are noise.
- One run per case at temperature 0.
- The Latvian proxy scores are weak signals. The human rating is the real fluency measure, and a native reader has not done it yet.
- Revocation scoring (spec 5.4) needs the knowledge service and is not in this harness.
