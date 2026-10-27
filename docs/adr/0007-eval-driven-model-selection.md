# ADR-0007: Choose models by evaluation on Latvian, not by reputation

Status: accepted, 2026-10-26

## Context

Published benchmarks cover Latvian thinly and mostly on older models. Our dev hardware (6 GB VRAM) limits local model size. The customer's material is Latvian, with English, Ukrainian, and Russian secondary.

## Decision

Build a Latvian eval set (50 or more questions over the synthetic corpus, including unanswerable questions and one poisoned document) and a harness in `eval/` that runs against any configured gateway model. Test the shortlist on Tuesday 2026-10-27 and choose that evening. Re-run the harness on every model or configuration change. Record results in `docs/eval/`.

## Update, 2026-10-27: provenance first

Only models that pass the provenance policy ([ADR-0013](0013-model-provenance.md)) enter the shortlist. The evaluation order is Mistral, then Tilde (TildeOpen), then Gemma. A researched shortlist goes into `docs/models/register.md`, and the owner agrees it before any weights are pulled.

## Consequences

- The model decision is reversible by design (see ADR-0004).
- The eval set is also a customer deliverable under the export requirement.
- Eval data stays synthetic until the customer approves a real-data environment.
