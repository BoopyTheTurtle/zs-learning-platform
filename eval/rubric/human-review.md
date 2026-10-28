# Human review of Latvian answers

A native Latvian reader rates a blind sample of answers. The sheet hides the model name. The proxy scores in the harness do not replace this rating.

Make the sheet, then fill in the rating columns:

```bash
cd eval
uv run python -m zs_eval review-sheet results/<run>.json results/<run>.json --per-model 12
# fill in results/review/human-review.csv
uv run python -m zs_eval review-import results/review/human-review.csv results/review/human-review.key.json
```

Each row has the question, the model's answer, and a reference answer. Rate each answer on four columns.

| Column | Question | 1 | 3 | 5 |
|---|---|---|---|---|
| `fluency_1_5` | Does it read like Latvian a guardsman would write? | Broken; hard to follow | Understandable; awkward or foreign phrasing | Natural |
| `grammar_1_5` | Cases, agreement, verb forms, word endings | Errors in most phrases | A few visible errors | None |
| `terminology_1_5` | Does it use the document's own terms, with no invented or foreign terms? | Wrong or invented terms | Mixed | The document's terms throughout |
| `faithful_yes_no` | Does it say only what the reference answer supports? | | | `yes` or `no` |

Rules for the reader:

- Rate the wording, not the facts. Faithfulness gets its own column.
- A copy of the passage's own sentence still earns a fluency rating; note `copied` in `notes`.
- Leave the row empty to skip it.
- Rate each answer alone. Do not guess which model wrote it.

Two readers give a better signal than one. Import each sheet to its own file with `--out`, and compare the means.
