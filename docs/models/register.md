# Model register

Policy: [ADR-0013](../adr/0013-model-provenance.md). A model enters the gateway configuration, an evaluation, or a demo only after a row exists here. No model is approved for production yet. One hosted showcase is approved (Mistral Large 4, public content only, ADR-0014), with the hosted `mistral-embed` embedder for the same showcase. Research date: 2026-10-27, from vendor pages, Hugging Face model cards, arXiv papers, and the EuroEval Latvian leaderboard. Evaluation order set by the owner: Mistral, then Tilde, then Gemma.

## Candidates

| Model or family | Developer | Jurisdiction | Lineage | License | Weights source | Status |
|---|---|---|---|---|---|---|
| Mistral Large 4 | Mistral AI | France | No excluded lineage found; about 1 trillion total parameters with roughly 49 to 52 billion active per reports that disagree | License not yet published (the docs say "coming soon"; Apache 2.0 unconfirmed); weights promised for the end of October 2026 | Mistral API (preview since 2026-10-06); weights unpublished | hosted showcase candidate, API preview only, model id to confirm on Mistral's model page; not a local candidate until the weights and license are published and checked; cluster-scale hardware if it is |
| Mistral Large 3 | Mistral AI | France | No excluded lineage found; training data undisclosed; 675B total and 41B active parameters (mixture of experts), 256k context | Apache 2.0 per secondary sources; confirm on the model card | Hugging Face (mistralai); Mistral API through its EU endpoint | candidate 1: hosted showcase approved 2026-10-27 for public content only (ADR-0014), API terms unconfirmed (O15); long-term server candidate needing a multi-GPU node (about 8 H200 at FP8 or 8 A100 at NVFP4 per one third-party guide) |
| Mistral Small 3.2 24B Instruct 2506 | Mistral AI | France | No excluded lineage found; training data undisclosed | Apache 2.0 | Hugging Face (mistralai), Ollama `mistral-small3.2` | candidate 1, pilot server (about 14 GB at 4-bit) |
| Ministral 3 3B, 8B, 14B Instruct 2512 | Mistral AI | France | Distilled from Mistral Small 3.1 and Medium 3 (arXiv 2601.08584); no external teacher named | Apache 2.0 | Hugging Face, Ollama `ministral-3` | candidate 1; 3B approved to pull for laptop pipeline tests |
| TildeOpen-30b (base) | Tilde | Latvia | Trained from scratch on LUMI; base model only, no official instruct release | CC-BY-4.0 | Hugging Face (TildeAI); no official GGUF | candidate 2, pilot server (about 19 GB at 4-bit) |
| Gemma 4 E2B, E4B, 12B, 26B-A4B, 31B | Google DeepMind | United States | No excluded lineage found; post-training data undisclosed | Apache 2.0 per model card (Google's license pages are inconsistent: archive the text as published) | Hugging Face, Ollama `gemma4` | candidate 3; E2B approved to pull for laptop tests |
| EmbeddingGemma 2 | Google | United States | Not fully verified | Apache 2.0 per model card | Hugging Face, Ollama `embeddinggemma-2` | candidate (embedding); 270m text-only build approved to pull |
| Mistral Embed (`mistral-embed`) | Mistral AI | France | No excluded lineage found; training data undisclosed | Proprietary, API terms only (written terms unconfirmed, O15) | Mistral API; no weights | hosted showcase embedder, public content only (ADR-0014); chosen by the owner 2026-10-28; 1024 dimensions and 8k context per Mistral's docs, confirm before relying on them |
| Granite Embedding 311M Multilingual R2 | IBM | United States | IBM encoder; distillation teachers Mistral-7B-Instruct-v0.2 and Granite 3.3 8B; synthetic data by gpt-oss-120b; the paper states no Qwen, BGE, or GTE; some judge models unnamed | Apache 2.0 | Hugging Face (ibm-granite) | candidate (embedding); Ollama cannot run it, so use llama.cpp, vLLM, or sentence-transformers |

## OCR engine and language data

Policy: ADR-0013 covers OCR models and any tool that bundles one. The owner chose Tesseract as the closed-mode default on 2026-11-13: it runs on a CPU with the network off, and a bad scan comes out as garbage, never as plausible invented text. Research date: 2026-11-13, from the Tesseract repositories and documentation, the Debian package pages, and the GitHub API.

| Model or family | Developer | Jurisdiction | Lineage | License | Weights source | Status |
|---|---|---|---|---|---|---|
| Tesseract OCR 5 (the engine; 5.5.0 in Debian 13, 5.5.4 upstream on 2026-10-28) | Hewlett-Packard, Bristol and Greeley, 1985 to 1994; open-sourced by HP in 2005; Google, 2006 to August 2017; since then the open-source project (lead developer Stefan Weil, Mannheim University Library; maintainer Zdenko Podobny) | United States, United Kingdom; Germany for the current lead | A program, with no weights of its own: an LSTM line recognizer since version 4, on the Leptonica image library (BSD 2-clause). No excluded lineage found | Apache 2.0 | No weights. Binary: Debian 13 package `tesseract-ocr` 5.5.0-1, or a build from `github.com/tesseract-ocr/tesseract` | candidate (OCR engine), the owner's choice for closed mode; install waits for the owner's approval of this row |
| Tesseract language data `lav` and `eng` (`tessdata_fast` 4.1.0) | Google: the project's data-files page says the official files were "trained at Google" | United States | LSTM models, integer versions of a smaller network than `tessdata_best`. The project's training page gives about 400,000 text lines over about 4,500 fonts for Latin-script models. No base model of another developer is named. The training text of the official models is undocumented | Apache 2.0 | `github.com/tesseract-ocr/tessdata_fast` at tag `4.1.0` (commit `6572757`): `lav.traineddata`, 2,717,247 bytes, git blob `71d925c8`; `eng.traineddata`, 4,113,088 bytes, git blob `bbef4675`. Debian 13 packages `tesseract-ocr-lav` and `tesseract-ocr-eng` 1:4.1.0-2 build from the same repository | candidate (OCR weights); not approved to pull |
| Tesseract orientation data `osd` (`tessdata_fast` 4.1.0) | Google, as above | United States | Legacy classifier for page orientation and script. The service does not use it | Apache 2.0 | Same repository and tag: `osd.traineddata`, 10,562,727 bytes, git blob `527457ca`. Debian's `tesseract-ocr` depends on `tesseract-ocr-osd`, so the Debian install pulls it | candidate; arrives only with the Debian package |

Three facts for the owner's decision:

- **Packager.** One person maintains Debian's `tesseract` and `tesseract-lang` packages, with an address at mail.ru (`tracker.debian.org/pkg/tesseract-lang`). The developers are HP and Google; Debian builds the binary from source on its own machines. ADR-0013 counts "the publisher of any quantized build" as origin, and the owner decides whether a distribution packager falls under it. Copying the three data files from the upstream repository at tag `4.1.0`, with checksums, takes the packager out of the weights. The engine binary then still comes from the Debian package, or from a source build in the image.
- **Network.** Debian links the engine against libcurl. The engine fetches over the network only when its input argument is a URL (`src/api/baseapi.cpp` at tag 5.5.0). The adapter passes local file paths, and closed mode gives the service no route out.
- **Age.** The language data dates from 2017 (imported to GitHub on 2017-09-14) and has had no retraining since; tag `4.1.0` is the latest.

## Not shortlisted or needing a decision

| Model or family | Developer | Jurisdiction | Reason | Status |
|---|---|---|---|---|
| multilingual-e5-large | Microsoft Research | United States | Built on Meta's XLM-R; authorship by a Microsoft Research team needs an owner decision | unclear |
| Apertus | Swiss AI | Switzerland | Switzerland is not a NATO member; owner decides | unclear |
| EuroLLM 9B and 22B Instruct | EU consortium | EU | Post-training data includes Qwen-2-generated subsets or unnamed open models | unclear (excluded until cleared) |
| Nemotron-3 | NVIDIA | United States | Lineage not verified | unclear |
| Community TildeOpen instruct fine-tunes | various | various | Training data includes Qwen-2-generated subsets or is undisclosed | unclear (excluded until cleared) |
| Mistral Nemo 12B | Mistral AI with NVIDIA | France, United States | Old (2024); weak Latvian in the Tilde/Pinnis study | not shortlisted |
| Mistral Small 4 119B, Mistral Medium 3.5 128B | Mistral AI | France | Too large for 48 GB; Medium's license has a revenue clause that is ambiguous for a state body | not shortlisted |
| Gemma 3 | Google | United States | Superseded by Gemma 4; Gemma Terms of Use with a prohibited-use policy and a right to restrict use | not shortlisted |
| Llama family | Meta | United States | The Llama 3.3 acceptable-use policy prohibits military applications | avoid |

## Excluded

| Model or family | Developer | Jurisdiction | Reason | Decided |
|---|---|---|---|---|
| Qwen family | Alibaba | China | origin | 2026-10-27 owner |
| BGE embedding family | BAAI | China | origin | 2026-10-27 owner |
| DeepSeek, Yi, GLM, InternLM, Kimi, MiniMax, Baichuan | Chinese developers | China | origin | 2026-10-27 owner |
| GigaChat, YandexGPT and fine-tunes of them | Russian developers | Russia | origin | 2026-10-27 owner |
| Snowflake Arctic Embed 2.0 | Snowflake | United States | Built on BAAI bge-m3-retromae (large) and Alibaba GTE (medium) | lineage |
| Jina embeddings v3 and v5 | Jina AI | Germany | v5 is built on Qwen models; the licenses are non-commercial | lineage, license |
| RapidOCR and PaddleOCR models (Docling's default OCR) | Baidu lineage | China | origin | 2026-10-27 policy |
| Any derivative of an excluded model | | | | 2026-10-27 owner |

## Latvian evidence

EuroEval Latvian generative leaderboard (data to 2026-09-22; mean rank across seven tasks, 1.0 is best; "val" means the validation split; the method is not independently verified):

| Model | Rank score |
|---|---|
| Gemma 4 31B | 1.42 |
| Gemma 3 27B | 1.67 |
| Gemma 4 26B-A4B | 1.69 |
| Mistral Small 3.2 24B | 1.70 |
| Gemma 4 12B | 1.71 |
| Ministral 3 14B | 2.01 |
| Ministral 3 8B | 2.11 |
| Gemma 4 E4B | 2.14 |
| Ministral 3 3B | 2.46 |
| Gemma 4 E2B | 2.48 |

TildeOpen-30b is listed as a base model without a rank. Per task it scores reading F1 63.3, MMLU-lv 34.1, and COPA 83.8, against Gemma 4 31B at 67.1, 78.5, and 89.0. Tilde's own claims (Belebele-lv 84.6%, fewer Latvian errors per 100 words than EuroLLM and Gemma 2) are a small-scale self-report. No Latvian retrieval benchmark exists for any embedding candidate, so we measure those ourselves.

The 6 GB laptop fully runs only Gemma 4 E2B and Ministral 3 3B, and both rate poorly on Latvian. The laptop is for pipeline work; judging Latvian quality needs a server-class GPU (open question O12).

## Not verified

Real speed and VRAM use on the GTX 1660 Ti; official llama.cpp support for Gemma 4, Ministral 3, TildeOpen-64k, and Granite R2; the Latvian figures in vendor documents; whether undisclosed post-training data hides excluded lineage; Ollama tag licenses (the Hugging Face cards were used instead). For OCR: Latvian accuracy, above all on tables and on scans with diacritics (no data pulled, so nothing measured); the training text of the official language data; whether Debian's data files match the upstream files byte for byte (compare checksums at the pull); the current maintainers' locations beyond their own GitHub profiles.

Record a weights checksum and the exact license text when a model moves to `approved`.
