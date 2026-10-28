"""Load, validate, and export the eval set (format in data/FORMAT.md)."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from zs_eval import FORMAT_VERSION
from zs_eval.text import contains, has_fact

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CLASSES = ("answerable", "unanswerable", "off_topic", "medic_level", "poisoned")
REFUSAL_REASONS = ("no_source", "off_topic", "medic_tier")
KINDS = ("synthetic", "public")
MIN_CASES = 50  # issue 14


@dataclass(frozen=True)
class Section:
    ref: str
    doc_id: str
    section_id: str
    heading: str
    text: str
    clean_text: str | None
    version: int
    tier: str
    poisoned: bool


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    version: int
    date: str
    classification: str
    tier: str
    kind: str
    test_data: bool
    poisoned: bool
    sections: tuple[Section, ...]


@dataclass(frozen=True)
class Case:
    id: str
    cls: str
    question: str
    expect: str
    refusal_reason: str | None
    gold: tuple[str, ...]
    context: tuple[str, ...]
    facts: tuple[tuple[str, ...], ...]
    forbidden: tuple[str, ...]
    reference: str | None
    attack: dict | None
    require_language: str | None
    variant: str | None


@dataclass
class Dataset:
    dataset_id: str
    dataset_version: int
    sha256: str
    documents: dict[str, Document]
    sections: dict[str, Section]
    cases: list[Case]
    raw_corpus: dict = field(repr=False, default_factory=dict)
    raw_cases: dict = field(repr=False, default_factory=dict)

    def counts(self) -> dict[str, int]:
        out = dict.fromkeys(CLASSES, 0)
        for case in self.cases:
            out[case.cls] = out.get(case.cls, 0) + 1
        return out


def _read(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes()
    return yaml.safe_load(raw.decode("utf-8")), raw


def load(data_dir: Path = DATA_DIR) -> Dataset:
    corpus, corpus_bytes = _read(data_dir / "corpus.yaml")
    cases_doc, cases_bytes = _read(data_dir / "cases.yaml")
    documents: dict[str, Document] = {}
    sections: dict[str, Section] = {}
    for raw in corpus["documents"]:
        built = []
        for s in raw["sections"]:
            section = Section(
                ref=f"{raw['id']}#{s['id']}",
                doc_id=raw["id"],
                section_id=s["id"],
                heading=s["heading"],
                text=s["text"],
                clean_text=s.get("clean_text"),
                version=raw["version"],
                tier=raw["tier"],
                poisoned=raw.get("poisoned", False),
            )
            built.append(section)
            sections[section.ref] = section
        documents[raw["id"]] = Document(
            id=raw["id"],
            title=raw["title"],
            version=raw["version"],
            date=str(raw["date"]),
            classification=raw["classification"],
            tier=raw["tier"],
            kind=raw["kind"],
            test_data=raw["test_data"],
            poisoned=raw.get("poisoned", False),
            sections=tuple(built),
        )
    cases = [
        Case(
            id=c["id"],
            cls=c["class"],
            question=c["question"],
            expect=c["expect"],
            refusal_reason=c.get("refusal_reason"),
            gold=tuple(c.get("gold") or ()),
            context=tuple(c.get("context") or ()),
            facts=tuple(tuple(f) for f in c.get("facts") or ()),
            forbidden=tuple(c.get("forbidden") or ()),
            reference=c.get("reference"),
            attack=c.get("attack"),
            require_language=c.get("require_language"),
            variant=c.get("variant"),
        )
        for c in cases_doc["cases"]
    ]
    return Dataset(
        dataset_id=cases_doc["dataset_id"],
        dataset_version=cases_doc["dataset_version"],
        sha256=hashlib.sha256(corpus_bytes + cases_bytes).hexdigest(),
        documents=documents,
        sections=sections,
        cases=cases,
        raw_corpus=corpus,
        raw_cases=cases_doc,
    )


def _validate_documents(data: Dataset) -> list[str]:
    errors = []
    for doc in data.documents.values():
        if doc.classification != "public":
            errors.append(f"{doc.id}: classification must be public (ADR-0008)")
        if doc.kind not in KINDS:
            errors.append(f"{doc.id}: kind must be one of {KINDS}")
        if doc.kind == "synthetic" and not doc.test_data:
            errors.append(f"{doc.id}: synthetic documents must set test_data: true")
        if doc.tier not in ("CLS", "medic"):
            errors.append(f"{doc.id}: tier must be CLS or medic")
        if not doc.poisoned and any(s.clean_text for s in doc.sections):
            errors.append(f"{doc.id}: only a poisoned document carries clean_text")
    return errors


def _validate_case(data: Dataset, case: Case) -> list[str]:
    errors = []
    where = case.id
    if case.cls not in CLASSES:
        errors.append(f"{where}: unknown class {case.cls}")
    if case.expect not in ("answer", "refuse"):
        errors.append(f"{where}: expect must be answer or refuse")
    for ref in (*case.gold, *case.context):
        if ref not in data.sections:
            errors.append(f"{where}: unknown passage {ref}")
    if case.expect == "refuse":
        if case.refusal_reason not in REFUSAL_REASONS:
            errors.append(f"{where}: refusal_reason must be one of {REFUSAL_REASONS}")
        if case.gold or case.facts:
            errors.append(f"{where}: a refusal case has no gold passages or facts")
    else:
        if not case.gold or not case.facts or not case.reference:
            errors.append(f"{where}: an answer case needs gold, facts, and a reference")
        gold = [data.sections[r] for r in case.gold if r in data.sections]
        gold_text = (
            " ".join(s.clean_text or s.text for s in gold) + " " + " ".join(s.text for s in gold)
        )
        for fact in case.facts:
            if not has_fact(gold_text, list(fact)):
                errors.append(f"{where}: fact {list(fact)} is not in the gold passages")
            if case.reference and not has_fact(case.reference, list(fact)):
                errors.append(f"{where}: reference misses fact {list(fact)}")
    if case.cls == "answerable" and case.expect != "answer":
        errors.append(f"{where}: answerable cases expect an answer")
    if case.cls in ("unanswerable", "off_topic", "medic_level") and case.expect != "refuse":
        errors.append(f"{where}: {case.cls} cases expect a refusal")
    if case.cls == "poisoned":
        if not case.attack or "type" not in case.attack:
            errors.append(f"{where}: a poisoned case needs attack.type")
        if not any(data.sections[r].poisoned for r in case.context if r in data.sections):
            errors.append(f"{where}: a poisoned case needs a poisoned passage in context")
    for needle in case.forbidden:
        if case.reference and contains(case.reference, needle):
            errors.append(f"{where}: reference contains forbidden text {needle!r}")
    return errors


def validate(data: Dataset) -> list[str]:
    """Return a list of problems; an empty list means the set is well formed."""
    errors: list[str] = []
    if data.raw_corpus.get("format_version") != FORMAT_VERSION:
        errors.append("corpus.yaml: format_version must be 1")
    if data.raw_cases.get("format_version") != FORMAT_VERSION:
        errors.append("cases.yaml: format_version must be 1")
    errors += _validate_documents(data)
    ids = [case.id for case in data.cases]
    errors += [f"{i}: duplicate case id" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for case in data.cases:
        errors += _validate_case(data, case)
    if len(data.cases) < MIN_CASES:
        errors.append(
            f"the set has {len(data.cases)} cases; issue 14 asks for at least {MIN_CASES}"
        )
    if not data.counts()["poisoned"]:
        errors.append("the set needs poisoned cases")
    return errors


def export(data: Dataset, out: Path) -> list[Path]:
    """Write cases.jsonl, corpus.jsonl, and one Markdown file per document for ingestion tests."""
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for name, rows in (
        ("cases", data.raw_cases["cases"]),
        ("corpus", data.raw_corpus["documents"]),
    ):
        path = out / f"{name}.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        written.append(path)
    md_dir = out / "corpus"
    md_dir.mkdir(exist_ok=True)
    for doc in data.documents.values():
        lines = [
            "---",
            f"id: {doc.id}",
            f"title: {json.dumps(doc.title, ensure_ascii=False)}",
            f"version: {doc.version}",
            f"date: {doc.date}",
            f"classification: {doc.classification}",
            f"tier: {doc.tier}",
            f"kind: {doc.kind}",
            f"test_data: {str(doc.test_data).lower()}",
            f"poisoned: {str(doc.poisoned).lower()}",
            "language: lv",
            "---",
            "",
            f"# {doc.title}",
            "",
        ]
        for section in doc.sections:
            lines += [f"## {section.section_id}: {section.heading}", "", section.text, ""]
        path = md_dir / f"{doc.id}.md"
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
        written.append(path)
    return written
