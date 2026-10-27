"""CNT-01, CNT-03, LRN-10: the content check fails on a missing source, a bad ID, or a term
missing from the glossary, and passes the sample content."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.content_format import errors, has_placeholder, validate_directory

SERVICE_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = SERVICE_ROOT / "tests" / "fixtures" / "content"
REAL_CONTENT = SERVICE_ROOT.parents[1] / "content"
SCRIPT = SERVICE_ROOT.parents[1] / "scripts" / "validate_content.py"

LESSON = "module-09/lessons/9.1-fixture-lesson.md"
QUESTIONS = "module-09/questions/9.1.yaml"
MODULE = "module-09/module.yaml"


@pytest.fixture
def content(tmp_path):
    root = tmp_path / "content"
    shutil.copytree(FIXTURES, root)
    return root


def edit(root: Path, name: str, old: str, new: str, count: int = 1) -> None:
    path = root / name
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{old!r} not in {name}"
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def messages(root: Path) -> list[str]:
    return [f"{i.path}: {i.message}" for i in errors(validate_directory(root)[1])]


def test_fixture_content_is_valid(content):
    assert messages(content) == []


def test_sample_content_is_valid():
    """The real content/ passes. Drafts may hold placeholders and missing pictures."""
    _, issues = validate_directory(REAL_CONTENT)
    assert [str(i) for i in errors(issues)] == []


def test_sample_lesson_14_stays_draft_until_a_human_approves():
    cs, _ = validate_directory(REAL_CONTENT)
    assert [e.model.meta.id for e in cs.lessons] == ["1.4"]
    assert {e.model.meta.status for e in cs.lessons} == {"draft"}
    assert len(cs.questions) == 4
    assert {e.model.status for e in cs.questions} == {"draft"}


def test_sample_lesson_has_seven_steps_in_both_languages():
    cs, _ = validate_directory(REAL_CONTENT)
    blocks = cs.lessons[0].model.blocks
    assert len(blocks["lv"].steps) == len(blocks["en"].steps) == 7


def test_missing_lesson_source_fails(content):
    edit(
        content,
        LESSON,
        'source: {doc: "Fixture Document", date: "2026-01-01", section: "Fixture 1-7"}\n',
        "",
    )
    assert any("meta.source" in m and "Field required" in m for m in messages(content))


def test_missing_question_source_fails(content):
    edit(
        content,
        QUESTIONS,
        '  source: {doc: "Fixture Document", date: "2026-01-01", section: "Fixture 1"}\n',
        "",
    )
    assert any("questions/9.1.yaml[0]: source: Field required" in m for m in messages(content))


def test_empty_source_section_fails(content):
    edit(content, LESSON, 'section: "Fixture 1-7"', 'section: ""')
    assert any("section" in m for m in messages(content))


@pytest.mark.parametrize(
    ("name", "old", "new", "expect"),
    [
        (LESSON, 'id: "9.1"', 'id: "nine"', "meta.id"),
        (QUESTIONS, "id: q-9.1-01", "id: question-1", "id"),
        (QUESTIONS, "id: q-9.1-02", "id: q-9.1-01", "duplicate question ID"),
        (QUESTIONS, "id: q-9.1-01", "id: q-9.2-01", "does not belong to lesson 9.1"),
        (QUESTIONS, "objective: ELO-90", "objective: obj-90", "objective"),
        (MODULE, "id: module-09", "id: module-9", "id"),
        (LESSON, "module: module-09", "module: module-08", "unknown module"),
        (LESSON, 'id: "9.1"', 'id: "8.1"', "does not belong to module-09"),
        (LESSON, "topic: fixture-topic", "topic: elsewhere", "is not a topic of module-09"),
    ],
)
def test_bad_ids_fail(content, name, old, new, expect):
    edit(content, name, old, new, count=1)
    assert any(expect in m for m in messages(content)), messages(content)


def test_lesson_file_name_must_carry_its_id(content):
    (content / LESSON).rename(content / "module-09/lessons/9.9-wrong-name.md")
    assert any("file name must start with '9.1-'" in m for m in messages(content))


def test_question_file_must_match_its_lesson(content):
    (content / "module-09/questions/9.1.yaml").rename(content / "module-09/questions/9.5.yaml")
    assert any("must be named '9.1.yaml'" in m for m in messages(content))


def test_unknown_glossary_term_in_a_lesson_fails(content):
    edit(content, LESSON, "terms: [fixture-term]", "terms: [fixture-term, not-in-glossary]")
    assert any("term 'not-in-glossary' is not in glossary.yaml" in m for m in messages(content))


def test_unknown_glossary_term_in_a_question_fails(content):
    edit(content, QUESTIONS, "terms: [fixture-term]", "terms: [not-in-glossary]")
    assert any("term 'not-in-glossary' is not in glossary.yaml" in m for m in messages(content))


def test_approved_item_cannot_use_a_draft_glossary_term(content):
    edit(content, LESSON, "terms: [fixture-term]", "terms: [fixture-draft-term]")
    assert any("draft glossary term 'fixture-draft-term'" in m for m in messages(content))


def test_draft_item_may_use_a_draft_glossary_term(content):
    edit(
        content,
        "module-09/lessons/9.2-fixture-draft.md",
        "---\n\n# lv",
        "terms: [fixture-draft-term]\n---\n\n# lv",
    )
    assert messages(content) == []


def test_approved_item_needs_approver_and_date(content):
    edit(content, LESSON, "approved_by: fixture-owner\n", "")
    assert any("needs approved_by and approved_at" in m for m in messages(content))


def test_draft_carries_no_approval(content):
    edit(
        content,
        "module-09/lessons/9.2-fixture-draft.md",
        "status: draft",
        "status: draft\napproved_by: someone",
    )
    assert any("a draft carries no approval" in m for m in messages(content))


def test_approver_must_be_an_id_not_a_name(content):
    edit(content, LESSON, "approved_by: fixture-owner", "approved_by: Real Name")
    assert any("approved_by" in m for m in messages(content))


def test_approved_item_cannot_keep_a_placeholder(content):
    edit(content, LESSON, "FIXTURE key point.", "<English text>")
    assert any("still contains a <placeholder>" in m for m in messages(content))


def test_approved_lesson_needs_its_picture_file(content):
    (content / "module-09/images/fixture.svg").unlink()
    assert any("image module-09/images/fixture.svg not found" in m for m in messages(content))


def test_draft_lesson_may_miss_its_picture(content):
    cs, issues = validate_directory(content)
    assert any(i.level == "warning" and "missing.svg" in i.message for i in issues)
    assert errors(issues) == []


def test_approved_lesson_under_a_draft_module_fails(content):
    edit(
        content,
        MODULE,
        "status: approved\napproved_by: fixture-owner\napproved_at: 2026-01-01T00:00:00Z\n",
        "status: draft\n",
    )
    assert any("approved lesson under draft module" in m for m in messages(content))


def test_approved_question_under_a_draft_lesson_fails(content):
    text = (content / "module-09/questions/9.2.yaml").read_text(encoding="utf-8")
    text = text.replace(
        "status: draft",
        "status: approved\n  approved_by: fixture-owner\n  approved_at: 2026-01-01T00:00:00Z",
    )
    text = text.replace('"<approved Latvian text>"', '"TESTA"')
    (content / "module-09/questions/9.2.yaml").write_text(text, encoding="utf-8")
    assert any("approved question under draft lesson '9.2'" in m for m in messages(content))


def test_more_than_seven_steps_fail(content):
    steps = "\n".join(f"{n}. FIXTURE step {n}." for n in range(1, 9))
    edit(content, LESSON, "1. FIXTURE step one.\n2. FIXTURE step two.", steps)
    edit(
        content,
        LESSON,
        "1. TESTA solis viens.\n2. TESTA solis divi.",
        steps.replace("FIXTURE", "TESTA"),
    )
    assert any("steps" in m and "at most 7" in m for m in messages(content))


def test_lv_and_en_must_have_the_same_number_of_steps(content):
    edit(content, LESSON, "2. FIXTURE step two.", "")
    assert any("different number of steps" in m for m in messages(content))


def test_missing_block_fails(content):
    edit(content, LESSON, "## remember\n\nFIXTURE remember.\n", "")
    assert any("[en] missing block 'remember'" in m for m in messages(content))


def test_missing_language_fails(content):
    text = (content / LESSON).read_text(encoding="utf-8")
    (content / LESSON).write_text(text[: text.index("# en")], encoding="utf-8")
    assert any("missing '# en' section" in m for m in messages(content))


def test_unknown_block_fails(content):
    edit(content, LESSON, "## remember\n\nTESTA atceries.", "## bonus\n\nTESTA atceries.")
    assert any("unknown block 'bonus'" in m for m in messages(content))


def test_missing_front_matter_fails(content):
    (content / LESSON).write_text("# lv\n", encoding="utf-8")
    assert any("missing front matter" in m for m in messages(content))


def test_stray_file_in_lessons_fails(content):
    (content / "module-09/lessons/notes.txt").write_text("x", encoding="utf-8")
    assert any("unexpected file" in m for m in messages(content))


def test_unknown_field_fails(content):
    edit(content, QUESTIONS, "  critical: true", "  critical: true\n  difficulty: hard")
    assert any("difficulty" in m for m in messages(content))


@pytest.mark.parametrize(
    "answer",
    [
        "answer: {option: missing}",
        "answer: {options: [right]}",
        "answer: {value: true}",
    ],
)
def test_single_choice_answer_must_name_an_option(content, answer):
    edit(content, QUESTIONS, "answer: {option: right}", answer)
    assert any("single_choice" in m for m in messages(content))


def test_true_false_answer_must_be_a_boolean(content):
    edit(content, QUESTIONS, "answer: {value: true}", "answer: {value: maybe}")
    assert any("true_false" in m for m in messages(content))


def test_tap_on_picture_needs_an_image(content):
    edit(
        content,
        QUESTIONS,
        "  type: true_false\n  critical: false\n  tier: CLS\n  status: approved",
        "  type: tap_on_picture\n  critical: false\n  tier: CLS\n  status: approved",
    )
    edit(content, QUESTIONS, "answer: {value: true}", "answer: {zone: somewhere}")
    assert any("tap_on_picture needs an image" in m for m in messages(content))


def test_duplicate_glossary_term_fails(content):
    edit(content, "glossary.yaml", "id: fixture-draft-term", "id: fixture-term")
    assert any("duplicate term ID" in m for m in messages(content))


def test_missing_glossary_fails(content):
    (content / "glossary.yaml").unlink()
    assert any("glossary.yaml: missing" in m for m in messages(content))


def test_has_placeholder():
    assert has_placeholder({"a": ["x", "<approved Latvian text>"]})
    assert not has_placeholder({"a": ["x < y but not a tag"]})


def run_script(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(root)], capture_output=True, text=True
    )


def test_validate_script_passes_on_good_content():
    result = run_script(FIXTURES)
    assert result.returncode == 0, result.stdout
    assert "0 errors" in result.stdout


def test_validate_script_fails_on_a_missing_source(content):
    edit(
        content,
        LESSON,
        'source: {doc: "Fixture Document", date: "2026-01-01", section: "Fixture 1-7"}\n',
        "",
    )
    result = run_script(content)
    assert result.returncode == 1
    assert "source" in result.stdout
