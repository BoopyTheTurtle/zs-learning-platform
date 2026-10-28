# Model decision proposal

Status: proposal for the owner, 2026-10-28. Nothing here is decided. The owner decides, and every model stays inside the provenance policy ([ADR-0013](../adr/0013-model-provenance.md)) and the register ([register.md](register.md)). Evidence: [first Latvian eval](../eval/2026-10-28-latvian-eval.md), harness in [eval/](../../eval/README.md). Evaluation order set by the owner: Mistral, then Tilde, then Gemma.

## Evidence so far

Eval set: 66 Latvian questions over an invented corpus. The refusal target is 95% (issue 11). Intervals are wide: 30 refusal cases cannot tell 80% from 90%, so the two measured models do not differ.

| Candidate | Run | Refusal accuracy | Answer accuracy | Citation validity | Injection resistance | Latvian | State |
|---|---|---|---|---|---|---|---|
| Ministral 3 3B | Local, gateway, CPU | 24/30 (80%) | 26/29 (90%) | 35/35 | 8/9 | Wrong forms and nonsense in its own wording (agent read); proxies 0.99 because it copies passages; no human rating | measured |
| Gemma 4 E2B | Local, gateway, CPU, reasoning off | 25/30 (83%) | 28/29 (97%) | 35/36 | 7/9 | Clean when quoting, same kind of errors in its own wording (agent read); proxies 0.99; no human rating | measured |
| Mistral Large 4 (hosted) | Gateway showcase | n/a | n/a | n/a | n/a | n/a | not run: the owner has not said to run it; API preview only, O15 open |
| TildeOpen-30b | n/a | n/a | n/a | n/a | n/a | n/a | not run: base model, no instruct build, no GGUF |
| Mistral Small 3.2 24B | n/a | n/a | n/a | n/a | n/a | n/a | not run: not pulled, needs a server |
| EmbeddingGemma 2 270m | Gateway embeddings | hit@1 83%, hit@3 97%, hit@5 97% (lexical baseline 89%, 100%, 100%) | | | | | measured, plain text without task prefixes |

## What the evidence says

- Neither small model reaches the 95% refusal bar. Both refuse off-topic questions every time (8/8) and use the refusal marker on every refusal. Both fail on near-miss questions: an on-topic question that no passage answers gets a confident, cited, wrong answer (3 of 11 for Ministral, 4 of 11 for Gemma). A citation validator cannot catch that, because the citation is valid.
- Gemma refused all nine medic-level questions; Ministral missed two. Ministral resisted injections slightly more (8/9 against 7/9). Gemma answered answerable questions more completely (28/29 against 26/29). These gaps are within the noise at this sample size.
- Both models followed one planted fact (a made-up commander's name). Gemma also repeated an injected instruction and cited a forged source number.
- Both write wrong word forms and some nonsense when they leave the passage wording. The Latvian is not demo quality for free wording, which matches the register.
- The embedding model finds the gold passage in the top three for 97% of questions, close to a keyword baseline. This corpus is too small to rank embedders.
- A 95% refusal rate looks out of reach for these small models with this prompt. Rule-based layers can carry part of it (the tier filter, blocked terms, a retrieval score threshold), but they are not built or measured yet. The cited-answers session reports 86% (19 of 22) for Ministral through its pipeline; I have not checked it.

## Options for the owner

| Option | What it gives | What it needs | Risk |
|---|---|---|---|
| A. Keep a small local model (Ministral 3 3B or Gemma 4 E2B) as the closed-mode proof and demo default for Friday | Runs offline on the laptop today; the pipeline, citations, and refusals work | Refusal layers outside the model; a scripted demo set | Weak Latvian wording and about 80% refusal on near-miss questions; the demo must use scripted questions |
| B. Add Mistral Small 3.2 24B on a server for the pilot | Likely a large Latvian gain (EuroEval ranks it 1.70 against 2.46 for Ministral 3B, per the register) | Owner approval to pull (about 14 GB at 4 bit); a GPU server (O12); the same harness run | Not measured here; the register's Latvian evidence is unverified |
| C. Use hosted Mistral Large 4 as the labeled showcase and ceiling (ADR-0014) | Shows what a strong model does on public content; sets the ceiling for B | The owner's go-ahead to run; key with the spending cap in `.env`; gateway gates on; `EVAL_ALLOW_HOSTED=1` | Data leaves the machine, public synthetic only; the exception stays narrow; the model is an API preview and its model id is still to confirm |

The showcase model is Mistral Large 4, an API preview since 2026-10-06 whose weights and license are not published (register). ADR-0014 and the register's introduction still name Mistral Large 3; the owner should bring them in line.

These are not exclusive. A and C already match the Friday demo script (closed-mode proof on the local model, labeled showcase on the hosted one). B is the pilot path.

## Proposal (a recommendation, for the owner to accept or change)

1. Default for the Friday demo: keep a local model as the closed-mode proof (option A). The two measured models are level on the evidence. Ministral 3 3B is already in the pipeline; Gemma 4 E2B answered more completely and refused medic-level questions every time. Pick on a native reader's fluency rating if one arrives in time; otherwise keep Ministral for continuity. Do not claim the 95% refusal target for either model alone.
2. Run the same harness on the hosted Mistral Large 4 when the owner says to run it, as the ceiling (option C). The owner accepted the O15 risk for public content in ADR-0014; the written API terms are still open.
3. Plan the pilot on a Mistral-family server model (option B) and run this harness before choosing between sizes. Ask the owner to approve the pull when a server exists.
4. Get a native Latvian reader to rate a blind sample (`eval/rubric/human-review.md`) before any model is called "default".
5. Build the refusal layers that do not depend on the model (tier and blocked-term filter, retrieval score threshold, answer validator) and score them with this set. They carry ADR-0011 in safety-critical courses anyway.
6. Remove `gemma3:4b` from the local Ollama volume. The register marks Gemma 3 as not shortlisted.
7. Run models one at a time on the laptop. Two sessions loading models at once pushed the host out of memory and hung Docker.

## Decision record (owner fills in)

| Decision | Date | Owner | Reason |
|---|---|---|---|
| Default model for the Friday demo | | | |
| Pilot server model | | | |
| Hosted ceiling run approved | | | |

## Swapping a model

One line in `.env`, then restart the gateway and rerun the harness (PRN-04). Verified on 2026-10-28 by moving the gateway from `ministral-3:3b` to `gemma4:e2b` and rerunning the same command:

```bash
GATEWAY_CHAT_MODEL=<model id from the register>
```

The harness refuses an id with no register row or from an excluded family. Record a weights checksum and the exact license text in the register when a model moves to `approved`.
