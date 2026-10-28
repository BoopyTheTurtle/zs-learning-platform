"""Blind human-review sheet for Latvian fluency, and the import that folds the ratings back.

The sheet mixes answers from every model and hides the model name. A native Latvian reader fills in
the rating columns (rubric: eval/rubric/human-review.md). The import groups ratings by model with
the key file, which the reviewer does not see.
"""

import csv
import hashlib
import json
import random
import statistics
from pathlib import Path

from zs_eval.dataset import load

COLUMNS = [
    "sample_id",
    "question",
    "answer",
    "reference_answer",
    "fluency_1_5",
    "grammar_1_5",
    "terminology_1_5",
    "faithful_yes_no",
    "notes",
]


def sheet(results: list[Path], out: Path, per_model: int, seed: int) -> list[Path]:
    data = load()
    cases = {c.id: c for c in data.cases}
    rows, key = [], {}
    for path in results:
        run = json.loads(path.read_text(encoding="utf-8"))
        if run.get("smoke_only"):
            continue
        pool = [
            c
            for c in run["cases"]
            if c["expect"] == "answer" and c["score"].get("predicted") == "answer"
        ]
        picked = random.Random(f"{seed}:{run['run_id']}").sample(pool, min(per_model, len(pool)))
        for c in picked:
            sample_id = hashlib.sha256(f"{run['run_id']}:{c['id']}".encode()).hexdigest()[:8]
            key[sample_id] = {"run_id": run["run_id"], "model": run["model"], "case": c["id"]}
            rows.append(
                {
                    "sample_id": sample_id,
                    "question": c["question"],
                    "answer": c["answer"],
                    "reference_answer": cases[c["id"]].reference,
                }
            )
    random.Random(seed).shuffle(rows)
    out.mkdir(parents=True, exist_ok=True)
    sheet_path, key_path = out / "human-review.csv", out / "human-review.key.json"
    with sheet_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    key_path.write_text(json.dumps(key, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [sheet_path, key_path]


def import_ratings(ratings: Path, key: Path, out: Path) -> Path:
    mapping = json.loads(key.read_text(encoding="utf-8"))
    by_model: dict[str, dict[str, list]] = {}
    with ratings.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            entry = mapping.get(row["sample_id"])
            if not entry or not row.get("fluency_1_5", "").strip():
                continue
            bucket = by_model.setdefault(
                entry["model"],
                {"fluency": [], "grammar": [], "terminology": [], "faithful": []},
            )
            bucket["fluency"].append(int(row["fluency_1_5"]))
            if row.get("grammar_1_5", "").strip():
                bucket["grammar"].append(int(row["grammar_1_5"]))
            if row.get("terminology_1_5", "").strip():
                bucket["terminology"].append(int(row["terminology_1_5"]))
            if row.get("faithful_yes_no", "").strip():
                bucket["faithful"].append(row["faithful_yes_no"].strip().lower().startswith("y"))
    summary = {
        model: {
            "rated": len(b["fluency"]),
            "fluency_mean": statistics.fmean(b["fluency"]),
            "grammar_mean": statistics.fmean(b["grammar"]) if b["grammar"] else None,
            "terminology_mean": statistics.fmean(b["terminology"]) if b["terminology"] else None,
            "faithful_share": sum(b["faithful"]) / len(b["faithful"]) if b["faithful"] else None,
        }
        for model, b in by_model.items()
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out
