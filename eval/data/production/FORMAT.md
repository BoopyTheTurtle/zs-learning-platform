# Production corpora, format version 1

`zs_eval production` loads a corpus into a running knowledge service and asks its questions through the service's own routes (AST-01, AST-06, RAG-06). A corpus is one directory under `data/production/` with a `manifest.yaml`. A new corpus needs no code: add a directory, pass it with `--corpus`.

```yaml
format_version: 1
corpus_id: synthetic            # names the baseline file: baselines/production-<corpus_id>.json
documents:
  - id: duty                    # local name; questions refer to it
    file: docs/duty.html        # relative to the directory; PDF, DOCX, PPTX, TXT, or HTML
    title: Dienesta kārtības pamati
    classification: public      # default internal
    safety_critical: false      # absent keeps the service default, true
questions:
  - id: def-tourniquet
    category: definition_bullets   # free text; the report counts over-refusal per category
    question: "Kas ir žņaugs?"
    expect:
      answer: true                 # false: the service must refuse
      document: bleeding           # required when answer is true; a result or citation must come from it
      pages: "1"                   # optional; page numbers as in search_queries.yaml
      reason: medic_level          # optional note for a refusal case
    recorded: ["Pievelk stingri"]  # CI only: the quotes the fake gateway replies with
```

Layouts that need over-refusal cases: `definition_bullets` (title plus list items), `abbreviation`, `folded` (no diacritics), `long_document`. The report counts any other category too.

`recorded` is what the fake gateway replays in CI (`services/knowledge/tests/test_eval_production.py`): each string must appear verbatim in the document. An empty list makes the fake model answer `NO_ANSWER`. A live run ignores it; the live gateway's model chooses the quotes.

A corpus of real or public documents lives in its own directory with its own manifest and, for CI, its own baseline. Keep real customer documents out of git (ADR-0008).
