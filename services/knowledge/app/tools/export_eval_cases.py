"""Export the outcomes a content owner marked as eval cases, in the eval set's production format
(#249, RAG-06).

    python -m app.tools.export_eval_cases --base ../../eval/data/production/synthetic \
        --out ../../eval/data/production/reviewed --clearance internal --actor <your id>

The command writes `<out>/manifest.yaml` (format: `eval/data/production/FORMAT.md`). The manifest
names the documents of the `--base` corpus, because a production corpus needs documents to load,
and carries one question per marked outcome. A case holds the question text, a category
(`reviewed_refusal` or `reviewed_unhelpful`), and `expect.answer: false` with the refusal reason.
Nobody has yet said the service should have answered, so the reviewer edits `expect` in the file
(`answer: true`, `document`, `pages`) before the case joins a baseline.

An export holds no user ID and no answer ID. It leaves out every case that touched content above
`--clearance` (default `public`) or named a document above it, and reports one `eval.export` audit
event with the count and the clearance, never a question. It reads `knowledge_rw`
(KNOWLEDGE_DATABASE_URL_RW). With no marked case it writes nothing and exits 0.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import Engine

from app.audit import AuditEvent, AuditSink, build_audit_sink, emit_safely
from app.config import get_settings
from app.db import get_rw_engine
from app.identity import CLEARANCES
from app.outcomes import marked_cases

HEADER = (
    "# Reviewed refusals and unhelpful answers (#249). Format: data/production/FORMAT.md.\n"
    "# Every case expects a refusal until a reviewer edits `expect` (answer, document, pages).\n"
)


@dataclass(frozen=True)
class Exported:
    cases: int
    path: Path | None


def _case(outcome: dict) -> dict:
    refused = outcome["status"] == "refused"
    expect: dict = {"answer": False}
    if outcome["reason"]:
        expect["reason"] = outcome["reason"]
    return {
        "id": f"outcome-{str(outcome['id'])[:8]}",
        "category": "reviewed_refusal" if refused else "reviewed_unhelpful",
        "question": outcome["question"],
        "expect": expect,
    }


def run(
    engine: Engine, sink: AuditSink, *, clearance: str, base: Path, out: Path, actor: str
) -> Exported:
    if clearance not in CLEARANCES:
        raise ValueError(f"clearance must be one of {', '.join(CLEARANCES)}")
    raw = yaml.safe_load((base / "manifest.yaml").read_text(encoding="utf-8")) or {}
    cases = [_case(o) for o in marked_cases(engine, clearance)]
    if not cases:
        return Exported(0, None)
    out.mkdir(parents=True, exist_ok=True)
    documents = []
    for item in raw.get("documents") or []:
        item = dict(item)
        item["file"] = os.path.relpath(base / str(item["file"]), out).replace(os.sep, "/")
        documents.append(item)
    manifest = {
        "format_version": 1,
        "corpus_id": out.name,
        "documents": documents,
        "questions": cases,
    }
    path = out / "manifest.yaml"
    body = yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False)
    path.write_text(HEADER + body, encoding="utf-8")
    emit_safely(
        sink,
        AuditEvent(
            "eval.export", actor, "eval-export", {"cases": len(cases), "clearance": clearance}
        ),
    )
    return Exported(len(cases), path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.tools.export_eval_cases",
        description="Write the marked eval cases as a production corpus.",
    )
    parser.add_argument("--base", type=Path, required=True, help="corpus whose documents to name")
    parser.add_argument("--out", type=Path, required=True, help="directory to write")
    parser.add_argument("--clearance", default="public", choices=CLEARANCES)
    parser.add_argument("--actor", required=True, help="your pseudonymous ID, for the audit event")
    args = parser.parse_args(argv)
    result = run(
        get_rw_engine(),
        build_audit_sink(get_settings()),
        clearance=args.clearance,
        base=args.base,
        out=args.out,
        actor=args.actor,
    )
    print(f"exported {result.cases} cases" + (f" to {result.path}" if result.path else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
