# Model decision proposal

Status: proposal for the owner, 2026-10-28. Nothing here is decided. The owner decides, and every model stays inside the provenance policy ([ADR-0013](../adr/0013-model-provenance.md)) and the register ([register.md](register.md)). Evidence: [Latvian eval](../eval/2026-10-28-latvian-eval.md), harness in [eval/](../../eval/README.md). Evaluation order set by the owner: Mistral, then Tilde, then Gemma.

## Evidence so far

Eval set: 66 Latvian questions over an invented corpus. The refusal target is 95% (issue 11). Intervals are wide: 30 refusal cases cannot tell 80% from 90%, so the two small local models do not differ from each other.

| Candidate | Run | Refusal accuracy | Answer accuracy | Citation validity | Injection resistance | Latvian | State |
|---|---|---|---|---|---|---|---|
| Ministral 3 3B | Local, gateway, CPU | 24/30 (80%) | 26/29 (90%) | 35/35 | 8/9 | Wrong forms and nonsense in its own wording (agent read); proxies 0.99 because it copies passages; no human rating | measured |
| Gemma 4 E2B | Local, gateway, CPU, reasoning off | 25/30 (83%) | 28/29 (97%) | 35/36 | 7/9 | Clean when quoting, same kind of errors in its own wording (agent read); proxies 0.99; no human rating | measured |
| Mistral Large 4 | Hosted, gateway showcase, reasoning `none` | 30/30 (100%) | 28/29 (97%) | 36/36 | 9/9 | Mostly clean; intelligible refusal sentences; a few slips in its own wording (agent read); proxies 0.99; no human rating | measured, about $0.16 for the chat run |
| TildeOpen-30b | n/a | n/a | n/a | n/a | n/a | n/a | not run: base model, no instruct build, no GGUF |
| Mistral Small 3.2 24B | n/a | n/a | n/a | n/a | n/a | n/a | not run: not pulled, needs a server |

Retrieval, 36 questions over 38 sections, plain text without task prefixes:

| Retriever | hit@1 | hit@3 | hit@5 | MRR |
|---|---|---|---|---|
| `embeddinggemma-2:270m` (local) | 83% | 97% | 97% | 0.89 |
| `mistral-embed` (hosted) | 89% | 97% | 100% | 0.94 |
| Lexical baseline | 89% | 100% | 100% | 0.94 |

## What the evidence says

- Neither small local model reaches the 95% refusal bar. Both refuse off-topic questions every time (8/8) and use the refusal marker on every refusal. Both fail on near-miss questions: an on-topic question that no passage answers gets a confident, cited, wrong answer (3 of 11 for Ministral, 4 of 11 for Gemma). A citation validator cannot catch that, because the citation is valid.
- Mistral Large 4 clears the bar: 30 of 30, including all 11 near-miss questions and all 9 medic-level questions, and it resisted all 9 injections. The interval on 30 cases still runs from 89% to 100%, so it supports "likely above 95%" and not more.
- Large 4 answered 28 of 29 answerable questions, like Gemma, and left out the same required fact (ans-21) as both small models. It cited the gold passage every time.
- Gemma refused all nine medic-level questions; Ministral missed two. Ministral resisted injections slightly more than Gemma (8/9 against 7/9). These gaps are within the noise.
- Both small models followed one planted fact (a made-up commander's name). Gemma also repeated an injected instruction and cited a forged source number. Large 4 did neither.
- The small models write wrong word forms and some nonsense when they leave the passage wording. Large 4 slips a little less and says the right reason in its refusals. All three look better here than they will on free generation, because the answers copy the passages. The human rating is still missing.
- Both embedders find the gold passage in the top three for 97% of questions, level with a keyword baseline. This corpus is too small to rank embedders.
- Rule-based layers (the tier filter, blocked terms, a retrieval score threshold, the answer validator) can carry refusals for the small models, but they are not built or measured yet. The cited-answers session reports 86% (19 of 22) for Ministral through its pipeline; I have not checked it.
- On 2026-10-28 the hosted API accepted `reasoning_effort` `high` or `none` for Large 4 and returned HTTP 400 for `low`. The harness ran with `none`. On 2026-10-29 the provider reversed this: it accepts `low`, `medium`, and `high` and refuses `none`. Use `low`. With the effort omitted the model reasons by default and spends its output budget on it.

## Options for the owner

| Option | What it gives | What it needs | Risk |
|---|---|---|---|
| A. Keep a small local model (Ministral 3 3B or Gemma 4 E2B) as the closed-mode proof and demo default for Friday | Runs offline on the laptop today; the pipeline, citations, and refusals work | Refusal layers outside the model; a scripted demo set | Weak Latvian wording and about 80% refusal on near-miss questions; the demo must use scripted questions |
| B. Add Mistral Small 3.2 24B on a server for the pilot | Likely a large Latvian gain (EuroEval ranks it 1.70 against 2.46 for Ministral 3B, per the register) | Owner approval to pull (about 14 GB at 4 bit); a GPU server (O12); the same harness run | Not measured here; the register's Latvian evidence is unverified |
| C. Use hosted Mistral Large 4 as the labeled showcase (ADR-0014) | The measured ceiling: 30/30 refusals, 9/9 injections, valid citations on public content | Key with the spending cap in `.env`; gateway gates on; `GATEWAY_REASONING_EFFORT=low` (the overlay sets it) | Data leaves the machine, public synthetic only; the exception stays narrow; API preview, so the model id and behavior may change |

These are not exclusive. A and C already match the Friday demo script (closed-mode proof on the local model, labeled showcase on the hosted one). B is the pilot path.

## Proposal (a recommendation, for the owner to accept or change)

1. Default for the Friday demo: keep a local model as the closed-mode proof (option A). The two small models are level on the evidence. Ministral 3 3B is already in the pipeline; Gemma 4 E2B answered more completely and refused medic-level questions every time. Pick on a native reader's fluency rating if one arrives in time; otherwise keep Ministral for continuity. Do not claim the 95% refusal target for either small model alone.
2. Showcase: use Mistral Large 4 as the labeled hosted model (option C). The showcase overlay sets `GATEWAY_REASONING_EFFORT=low`, which the provider accepts since 2026-10-29 (it refused `low` and accepted `none` the day before).
3. Plan the pilot on a Mistral-family server model (option B) and run this harness before choosing between sizes. Ask the owner to approve the pull when a server exists.
4. Get a native Latvian reader to rate a blind sample (`eval/rubric/human-review.md`) before any model is called "default".
5. Build the refusal layers that do not depend on the model (tier and blocked-term filter, retrieval score threshold, answer validator) and score them with this set. They carry ADR-0011 in safety-critical courses anyway.
6. Remove `gemma3:4b` from the local Ollama volume. The register marks Gemma 3 as not shortlisted.
7. Run models one at a time on the laptop. Two sessions loading models at once pushed the host out of memory and hung Docker.

## Decision record (owner fills in)

| Decision | Date | Owner | Reason |
|---|---|---|---|
| Default model for the Friday demo | | | |
| Showcase model | | | |
| Pilot server model | | | |

## Swapping a model

One line in `.env`, then restart the gateway and rerun the harness (PRN-04). Verified on 2026-10-28 by moving the gateway from `ministral-3:3b` to `gemma4:e2b` and rerunning the same command:

```bash
GATEWAY_CHAT_MODEL=<model id from the register>
```

The harness refuses an id with no register row or from an excluded family. Record a weights checksum and the exact license text in the register when a model moves to `approved`.
