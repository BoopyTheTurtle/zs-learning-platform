# Model register

Policy: [ADR-0013](../adr/0013-model-provenance.md). A model enters the gateway configuration, an evaluation, or a demo only after a row exists here. No model is approved yet; the evaluation order is Mistral, then Tilde, then Gemma.

| Model or family | Developer | Jurisdiction | Lineage | License | Weights source | Status | Decided |
|---|---|---|---|---|---|---|---|
| Mistral open-weight models | Mistral AI | France | to verify per model | to verify per model | to verify | candidate (first) | |
| TildeOpen and other Tilde models | Tilde | Latvia | to verify | to verify | to verify | candidate (second) | |
| Gemma family | Google | United States | to verify | Gemma terms, to verify | to verify | candidate (third) | |
| Qwen family | Alibaba | China | n/a | n/a | n/a | excluded | 2026-10-27 owner |
| BGE embedding family | BAAI | China | n/a | n/a | n/a | excluded | 2026-10-27 owner |
| DeepSeek, Yi, GLM, InternLM, Kimi, MiniMax, Baichuan | Chinese developers | China | n/a | n/a | n/a | excluded | 2026-10-27 owner |
| GigaChat, YandexGPT and fine-tunes of them | Russian developers | Russia | n/a | n/a | n/a | excluded | 2026-10-27 owner |
| Any derivative of an excluded model | | | | | | excluded | 2026-10-27 owner |

Columns marked "to verify" are filled from primary sources (model cards, vendor pages) before a model moves to `approved`. Record the weights checksum when a model is approved.
