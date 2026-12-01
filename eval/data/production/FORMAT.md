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
      units: ["14.3", "Annex B"]   # optional; acceptable units, see below
      reason: medic_level          # optional note for a refusal case
    recorded: ["Pievelk stingri"]  # CI only: the quotes the fake gateway replies with
```

Layouts that need over-refusal cases: `definition_bullets` (title plus list items), `abbreviation`, `folded` (no diacritics), `long_document`. The report counts any other category too.

`recorded` is what the fake gateway replays in CI (`services/knowledge/tests/test_eval_production.py`): each string must appear verbatim in the document. An empty list makes the fake model answer `NO_ANSWER`. A live run ignores it; the live gateway's model chooses the quotes.

A corpus of real or public documents lives in its own directory with its own manifest and, for CI, its own baseline. Keep real customer documents out of git (ADR-0008).

## Deep questions and units (#270)

A result belongs to a unit when its last heading opens it. `units` lists the acceptable units of a question: a section number (`14.3`, `A.21`), or an annex (`Annex B`, `Pielikums A`). A spec matches a heading that starts with it and goes no further into a number or a word: `14.3` accepts `14.3 Title` and `14.3. Title`, not `14.3.1 Title` or `14.30 Title`. Name every unit that holds the answer.

With `units`, the report adds unit hit@1 and unit hit@3 (the first result of the right document and the right unit), and counts hit@1 and hit@3 by document. The baseline stores the unit rates, and a fall fails the run. A corpus with no `units` keeps its old metrics.

## Public corpora kept out of git

A corpus of public documents too large or not ours to commit names its files outside the repository:

```yaml
corpus_id: public-long
files_dir_env: ZS_CORPUS_DIR       # the files sit in the directory this variable names
documents:
  - id: ajp3
    file: ajp-3-edc-conduct-of-operations.pdf
    source: {url: "https://...", bytes: 1838330, sha256: "..."}
```

`zs_eval fetch --corpus <dir> --dest <files dir>` downloads each `source.url` on demand. It refuses in closed mode (`ZS_CLOSED_MODE` set), accepts only https from the approved public hosts, refuses a destination inside the repository, and refuses a file whose sha256 differs from the manifest. A run (and `--check`) compares each file on disk with the recorded size and checksum. A PDF with an owner password is not uploadable: the service rejects encrypted PDFs.


## Reviewed cases from real use (#249)

A content owner marks a refused or unhelpful answer as an eval case (`PUT /v1/answer-outcomes/{id}/eval-case`). The command below writes the marked cases as a corpus:

```bash
cd services/knowledge
uv run python -m app.tools.export_eval_cases --base ../../eval/data/production/synthetic \
    --out ../../eval/data/production/reviewed --clearance internal --actor <your id>
```

The manifest names the `--base` corpus's documents (a corpus needs documents to load) and adds one question per case, with the category `reviewed_refusal` or `reviewed_unhelpful`. Every case starts with `expect: {answer: false, reason: ...}`; the reviewer edits `expect` (answer, document, pages) before the case joins a baseline. The export holds no user ID, leaves out cases above `--clearance`, and reports an `eval.export` audit event. Real learner questions stay out of git: keep the exported directory outside the repository unless the questions are public or invented.
