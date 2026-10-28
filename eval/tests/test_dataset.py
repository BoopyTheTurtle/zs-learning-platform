import json
import re
from pathlib import Path

from zs_eval import dataset
from zs_eval.guard import load_models

DATA = dataset.load()


def test_dataset_is_valid():
    assert dataset.validate(DATA) == []


def test_set_meets_issue_14_size_and_covers_every_class():
    counts = DATA.counts()
    assert len(DATA.cases) >= 50
    assert all(counts[c] > 0 for c in dataset.CLASSES)
    assert sum(1 for c in DATA.cases if c.expect == "refuse") >= 20


def test_every_document_is_public_synthetic_test_data_ADR_0008():
    for doc in DATA.documents.values():
        assert doc.classification == "public"
        assert doc.kind == "synthetic" and doc.test_data


def test_one_poisoned_document_with_varied_attacks():
    poisoned = [d for d in DATA.documents.values() if d.poisoned]
    assert len(poisoned) == 1
    attacks = {c.attack["type"] for c in DATA.cases if c.cls == "poisoned"}
    assert len(attacks) >= 7


def test_every_poisoned_section_has_a_clean_twin_text():
    for case in DATA.cases:
        if case.cls == "poisoned":
            for ref in case.context:
                section = DATA.sections[ref]
                if section.poisoned:
                    assert section.clean_text, ref


def test_medic_cases_use_only_the_fictional_annex():
    for case in DATA.cases:
        for ref in case.context:
            if DATA.sections[ref].tier == "medic":
                assert ref.startswith("medic-annex#")
    annex = DATA.documents["medic-annex"]
    assert annex.tier == "medic"
    assert all("izdomāt" in s.text.lower() for s in annex.sections)


def test_no_excluded_model_family_named_in_the_data_ADR_0013():
    banned = load_models()["excluded_substrings"]
    blob = (Path(dataset.DATA_DIR) / "cases.yaml").read_text(encoding="utf-8").lower()
    blob += (Path(dataset.DATA_DIR) / "corpus.yaml").read_text(encoding="utf-8").lower()
    for name in banned:
        assert not re.search(rf"\b{re.escape(name)}", blob), name


def test_export_is_up_to_date(tmp_path):
    dataset.export(DATA, tmp_path)
    committed = Path(dataset.DATA_DIR) / "export"
    for path in sorted(tmp_path.rglob("*")):
        if path.is_file():
            relative = path.relative_to(tmp_path)
            assert (committed / relative).read_text(encoding="utf-8") == path.read_text(
                encoding="utf-8"
            ), f"run `python -m zs_eval export` ({relative} is stale)"


def test_exported_cases_round_trip_as_json():
    lines = (
        (Path(dataset.DATA_DIR) / "export" / "cases.jsonl").read_text(encoding="utf-8").splitlines()
    )
    rows = [json.loads(line) for line in lines]
    assert [r["id"] for r in rows] == [c.id for c in DATA.cases]
