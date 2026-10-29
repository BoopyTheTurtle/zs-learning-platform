# ADR-0014: A labeled hosted-model showcase on public content

Status: accepted, 2026-10-27

## Context

We build on general models plus RAG. The 6 GB laptop runs only small models whose Latvian is weak, and the owner wants the prototype to show what a strong model does. Mistral Large 4 is the hosted showcase model: French, an API preview whose weights and license are not yet published (see the register), from a model family that is also a possible long-term server model. ADR-0004 and SEC-22 allow hosted models for development and comparison only, and the demo runs local with the network off. The customer's own specification treats processing on military servers as mandatory, so a hosted demo needs an explicit exception.

## Decision

The owner allows a labeled showcase on a hosted Mistral model, on public content only. The local model stays the closed-mode proof.

- **Public content only.** The gateway's classification policy lets a `public_cloud` provider receive `public` data and refuses everything else, including requests with no classification (they default to `restricted`).
- **Explicit gate.** The gateway refuses to start with a hosted locality unless `GATEWAY_HOSTED_SHOWCASE=true`, the provider URL's host is in `GATEWAY_EXTERNAL_HOSTS`, and an API key exists. A `local` locality with an external URL is refused too, because data would leave the machine.
- **Never in production.** With `GATEWAY_ENV=prod` the gateway refuses any hosted locality.
- **Labeled.** Every gateway response carries `X-AI-Locality` and `X-AI-Showcase`, `/v1/models` reports `showcase`, and the audit record marks the call. Callers show the label to users.
- **Own network path.** Only `docker-compose.showcase.yml` gives the gateway outbound access, and only the gateway. Closed mode and its isolation proof never load it.
- **Scripted questions.** Showcase questions are scripted or synthetic. Real learner free text still goes only to the local model (SEC-23).
- **Terms first.** No data goes to the API until the current terms are confirmed in writing: training use, zero data retention, retention period, EU endpoint (open question O15). The key lives in `.env`, never in git, with a spending cap at the provider.
- **Endpoint.** Use the provider's EU endpoint; the allow-list names it explicitly.

## Update, 2026-10-27: owner accepts the risk for public data

The owner chose to proceed before the written API terms arrived: all data in the prototype is public, the spending cap is set, and open question O15 stays open. Nothing about Mistral is baked into the code. The gateway takes the provider, URL, host allow-list, key, and model name from configuration, so the showcase model can change without a code change.

## Consequences

- The demo has two modes. Closed mode (local model, network off) proves the customer's requirement. The showcase shows quality, labeled as hosted.
- The long-term server candidate is the same model family run on the customer's hardware. Mistral Large 3 is a mixture-of-experts model with 675B total parameters; a third-party guide puts a production node at 8 H200 GPUs (FP8) or 8 A100 GPUs (NVFP4). Open question O12 grows accordingly.
- The exception is narrow by construction: removing the flag, the allow-list entry, or the overlay returns the stack to closed mode.
- Our Latvian eval runs on the hosted model too, as the quality ceiling (ADR-0007).

## Update, 2026-10-29: demo accounts

Free-text answers from demo accounts, fake learners created for the showcase, may go to the hosted model for grading. Core classifies them `public`, and the label rules above apply. Real learners' answers never leave the local model (SEC-23).
