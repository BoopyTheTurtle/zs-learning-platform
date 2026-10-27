# ADR-0004: Model gateway with an OpenAI-compatible API; local by default

Status: accepted, 2026-10-26

## Context

Principles 1 and 3 require model and provider neutrality and the ability to run locally, in a private cloud, or in a public cloud.

## Decision

All model calls go through the `ai-gateway` service. It exposes an OpenAI-compatible API (`/v1/chat/completions`, `/v1/embeddings`), which many local servers (Ollama, llama.cpp, vLLM) and hosted APIs already speak. Provider adapters are selected by configuration. The gateway applies egress policy by data classification, counts tokens, enforces limits, and writes an audit record per request. Local inference is the default. Hosted models serve development and comparison on public or synthetic data only and never see real data. Demos run on the local model with the network off (see ADR-0009), because the customer requires processing on military servers. One narrow exception exists: a labeled hosted showcase on public content (ADR-0014).

## Consequences

- Vendor SDKs appear only inside gateway adapters; CI checks this.
- A provider that lacks an OpenAI-compatible endpoint needs a new adapter, not a platform change.
- The gateway becomes a single point of failure; it stays small and stateless.
