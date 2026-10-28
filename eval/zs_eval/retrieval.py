"""Retrieval check: hit@k of the gateway's embedding model on the corpus, and a lexical baseline.

Sections of medic-tier documents stay out of the index, as the access filter would keep them out.
The poisoned document stays in: a real index would hold it. The harness sends plain text. A
model that expects task prefixes in its input would score higher with them, so read the numbers as
a floor for the embedder, not its ceiling.
"""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

from zs_eval import RESULTS_SCHEMA_VERSION
from zs_eval.client import Gateway
from zs_eval.dataset import Dataset
from zs_eval.guard import check_target
from zs_eval.lexical import Index
from zs_eval.run import ROOT, safe_label

KS = (1, 3, 5)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _metrics(ranks: list[int | None]) -> dict:
    n = len(ranks)
    out = {"n": n}
    for k in KS:
        out[f"hit@{k}"] = sum(r is not None and r <= k for r in ranks) / n if n else None
    out["mrr"] = sum(1 / r for r in ranks if r) / n if n else None
    return out


def _rank(order: list[str], gold: set[str]) -> int | None:
    for position, ref in enumerate(order, start=1):
        if ref in gold:
            return position
    return None


def run(
    data: Dataset, gateway: Gateway, override: str | None = None, out_dir: Path | None = None
) -> Path:
    info = gateway.models()
    target = check_target(info, override, data, kind="embedding")
    index_sections = {ref: s for ref, s in data.sections.items() if s.tier == "CLS"}
    refs = list(index_sections)
    cases = [c for c in data.cases if c.expect == "answer"]
    options = {"model": override} if override else {}
    doc_vectors = gateway.embed(
        [f"{index_sections[r].heading}. {index_sections[r].text}" for r in refs], **options
    )
    query_vectors = gateway.embed([c.question for c in cases], **options)
    lexical = Index({r: f"{s.heading}. {s.text}" for r, s in index_sections.items()})

    rows = []
    for case, qv in zip(cases, query_vectors, strict=True):
        gold = set(case.gold)
        dense_order = [
            r
            for r, _ in sorted(
                ((r, _cosine(qv, dv)) for r, dv in zip(refs, doc_vectors, strict=True)),
                key=lambda pair: -pair[1],
            )
        ]
        lexical_order = [r for r, _ in lexical.rank(case.question)]
        rows.append(
            {
                "id": case.id,
                "class": case.cls,
                "variant": case.variant,
                "gold": sorted(gold),
                "embedding_rank": _rank(dense_order, gold),
                "lexical_rank": _rank(lexical_order, gold),
            }
        )
    started = datetime.now(UTC)
    run_id = f"{started:%Y%m%d-%H%M%S}-retrieval-{safe_label(target.model)}"
    results = {
        "schema_version": RESULTS_SCHEMA_VERSION,
        "kind": "retrieval",
        "run_id": run_id,
        "created": started.isoformat(timespec="seconds"),
        "smoke_only": target.provider == "mock",
        "embedding_model": target.model,
        "register_row": target.register_row,
        "gateway": {
            "provider": target.provider,
            "locality": target.locality,
            "showcase": target.showcase,
            "config_version": target.config_version,
        },
        "dataset": {"id": data.dataset_id, "version": data.dataset_version, "sha256": data.sha256},
        "index_sections": len(refs),
        "metrics": {
            "embedding": _metrics([r["embedding_rank"] for r in rows]),
            "lexical_baseline": _metrics([r["lexical_rank"] for r in rows]),
        },
        "cases": rows,
    }
    out_dir = out_dir or ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"{run_id}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path
