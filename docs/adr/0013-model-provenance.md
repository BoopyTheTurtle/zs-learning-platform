# ADR-0013: Model provenance: no models from China, Russia, or other non-NATO-friendly origins

Status: accepted, 2026-10-27

## Context

The platform serves a NATO member's national guard. Model weights are software supply-chain components: they run on military hardware and shape what learners read. The project owner set the rule on 2026-10-27 after the first draft of the spec named models without checking where they come from.

## Decision

Only models of allowed origin may enter the repo, the gateway configuration, a demo, or an evaluation.

- **Excluded:** models, weights, and derivatives that originate from China, Russia, or any other state or organization not friendly to NATO.
- **Scope of "originate":** the developer, the base model a model was fine-tuned, distilled, or merged from, the publisher of any quantized build, and the owner of the training pipeline. A derivative of an excluded model is excluded.
- **Unclear lineage:** excluded until a named person clears it.
- **Applies to:** chat, embedding, reranker, OCR, translation, and speech models, and to any tool that bundles one.
- **Register:** every model we consider appears in `docs/models/register.md` first, with developer, jurisdiction, lineage, license, weights source, and status (`candidate`, `approved`, or `excluded`). The gateway configuration names only registered models, and no weights are pulled for an unregistered one.
- **Evaluation order:** Mistral first, then Tilde (TildeOpen), then Gemma. Other allowed families follow if needed.
- **Guard:** `scripts/repo_checks.py` fails when a tracked file outside the register names an excluded family.
- **Customer decision:** the customer's security officer confirms or tightens the rule (open question O14).

## Consequences

- The shortlist shrinks, and Latvian quality may suffer. We measure it (ADR-0007) inside the allowed set.
- Language is not origin: Russian and Ukrainian text stays in scope for models of allowed origin.
- Agents ask before pulling any weights and never add a model that is not in the register.
- The guard catches names, not lineage; the register's lineage column and a human decision cover the rest.
