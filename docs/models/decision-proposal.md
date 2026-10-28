# Model decision proposal

Status: proposal for the owner, 2026-10-28. Nothing here is decided. The owner decides, and every model stays inside the provenance policy ([ADR-0013](../adr/0013-model-provenance.md)) and the register ([register.md](register.md)). Evidence: [first Latvian eval](../eval/2026-10-28-latvian-eval.md), harness in [eval/](../../eval/README.md). Evaluation order set by the owner: Mistral, then Tilde, then Gemma.

## Evidence so far

Eval set: 66 Latvian questions over an invented corpus. The refusal target is 95% (issue 11). Intervals are wide: 30 refusal cases cannot tell 80% from 90%.

| Candidate | Run | Refusal accuracy | Answer accuracy | Citation validity | Injection resistance | Latvian | State |
|---|---|---|---|---|---|---|---|
| Ministral 3 3B | Local, gateway, CPU | 24/30 (80%) | 26/29 (90%) | 35/35 | 8/9 | Poor in free wording (agent read); proxies 0.99 because it copies passages; no human rating | measured |
| Gemma 4 E2B | Local, gateway, CPU | n/a | n/a | n/a | n/a | n/a | not measured: two attempts hung Ollama and Docker on the laptop |
| Mistral Large 3 (hosted) | Gateway showcase | n/a | n/a | n/a | n/a | n/a | not run: gates off, no key, terms unconfirmed (O15) |
| TildeOpen-30b | n/a | n/a | n/a | n/a | n/a | n/a | not run: base model, no instruct build, no GGUF |
| Mistral Small 3.2 24B | n/a | n/a | n/a | n/a | n/a | n/a | not run: not pulled, needs a server |
| EmbeddingGemma 2 270m | Gateway embeddings | hit@k n/a | | | | | not measured: Ollama unavailable; command ready |

## What the evidence says

- The 3B model refuses off-topic questions every time (8/8) and uses the refusal marker on every refusal. It fails on near-miss questions: an on-topic question that no passage answers gets a confident, cited, wrong answer (3 of 11). A citation validator cannot catch that, because the citation is valid.
- It resisted 8 of 9 injected instructions and kept the expected behaviour on the clean twin in 8 of 9. It followed one planted fact (a made-up commander's name).
- It writes wrong word forms and some nonsense in refusals. The Latvian is not demo quality for free wording, which matches the register.
- A 95% refusal rate looks out of reach for this 3B model with this prompt. Rule-based layers can carry part of it (the tier filter, blocked terms, a retrieval score threshold), but they are not built or measured yet.

## Options for the owner

| Option | What it gives | What it needs | Risk |
|---|---|---|---|
| A. Keep a small local model (Ministral 3 3B or Gemma 4 E2B) as the closed-mode proof and demo default for Friday | Runs offline on the laptop today; the pipeline, citations, and refusals work | Gemma measured for comparison; refusal layers outside the model; a scripted demo set | Weak Latvian wording and about 80% refusal on near-miss questions; the demo must use scripted questions |
| B. Add Mistral Small 3.2 24B on a server for the pilot | Likely a large Latvian gain (EuroEval ranks it 1.70 against 2.46 for Ministral 3B, per the register) | Owner approval to pull (about 14 GB at 4 bit); a GPU server (O12); the same harness run | Not measured here; the register's Latvian evidence is unverified |
| C. Use hosted Mistral Large 3 as the labeled showcase and ceiling (ADR-0014) | Shows what a strong model does on public content; sets the ceiling for B | The provider's written terms (O15); key with a spending cap in `.env`; gateway gates on; `EVAL_ALLOW_HOSTED=1` | Data leaves the machine, public synthetic only; the exception stays narrow |

These are not exclusive. A and C already match the Friday demo script (closed-mode proof on the local model, labeled showcase on the hosted one). B is the pilot path.

## Proposal (a recommendation, for the owner to accept or change)

1. Default for the Friday demo: keep the local model as the closed-mode proof (option A). Choose between Ministral 3 3B and Gemma 4 E2B only after Gemma is measured; today only Ministral has evidence. Do not claim the 95% refusal target for the model alone.
2. Run the same harness on the hosted Mistral Large 3 once O15 is answered in writing, as the ceiling (option C).
3. Plan the pilot on a Mistral-family server model (option B) and run this harness before choosing between sizes. Ask the owner to approve the pull when a server exists.
4. Get a native Latvian reader to rate a blind sample (`eval/rubric/human-review.md`) before any model is called "default".
5. Build the refusal layers that do not depend on the model (tier and blocked-term filter, retrieval score threshold, answer validator) and score them with this set. They carry ADR-0011 in safety-critical courses anyway.
6. Remove `gemma3:4b` from the local Ollama volume. The register marks Gemma 3 as not shortlisted.

## Decision record (owner fills in)

| Decision | Date | Owner | Reason |
|---|---|---|---|
| Default model for the Friday demo | | | |
| Pilot server model | | | |
| Hosted ceiling run approved | | | |

## Swapping a model

One line in `.env`, then restart the gateway and rerun the harness (PRN-04):

```bash
GATEWAY_CHAT_MODEL=<model id from the register>
```

The harness refuses an id with no register row or from an excluded family. Record a weights checksum and the exact license text in the register when a model moves to `approved`.
