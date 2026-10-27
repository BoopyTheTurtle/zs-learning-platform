"""CNT-02, CNT-03, CNT-05, LRN-10: the loader is idempotent, versions every item, serves
approved items only, and records approvals."""

import json
import logging
from pathlib import Path

import psycopg
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app import content_loader as loader
from app import content_repo
from app import content_tables as T
from app.config import get_settings
from app.content_loader import ContentInvalid, load_content
from app.db import get_engine
from tests.content_db import copy_fixtures

REAL_CONTENT = Path(__file__).resolve().parents[3] / "content"
LESSON = "module-09/lessons/9.1-fixture-lesson.md"


@pytest.fixture
def root(tmp_path):
    return copy_fixtures(tmp_path)


def count(engine, table) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar()


def total_rows(engine) -> int:
    return sum(count(engine, t) for t in T.ALL_TABLES)


def versions(engine, table, item_id):
    with engine.connect() as conn:
        return conn.execute(
            select(table.c.version, table.c.current, table.c.content_hash)
            .where(table.c.id == item_id)
            .order_by(table.c.version)
        ).all()


def edit(root, name, old, new):
    path = root / name
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")


def test_first_load_stores_every_item_at_version_one(content_engine, root):
    result, _ = load_content(content_engine, root, on_approved=lambda e: None)
    assert (
        result.created == total_rows(content_engine) == 11
    )  # 2 terms, course, module, topic, 2 lessons, 4 questions
    assert [v[:2] for v in versions(content_engine, T.lessons, "9.1")] == [(1, True)]
    assert count(content_engine, T.glossary_terms) == 2


def test_loading_twice_creates_no_duplicates(content_engine, root):
    first, _ = load_content(content_engine, root, on_approved=lambda e: None)
    before = total_rows(content_engine)
    second, _ = load_content(content_engine, root, on_approved=lambda e: None)
    assert total_rows(content_engine) == before
    assert second.created == second.updated == second.retired == 0
    assert second.unchanged == first.created
    assert [v[:2] for v in versions(content_engine, T.questions, "q-9.1-01")] == [(1, True)]


def test_whitespace_only_edits_change_nothing(content_engine, root):
    load_content(content_engine, root, on_approved=lambda e: None)
    edit(root, LESSON, "FIXTURE key point.", "FIXTURE key\npoint.\n\n\n")
    result, _ = load_content(content_engine, root, on_approved=lambda e: None)
    assert result.updated == 0
    assert [v[:2] for v in versions(content_engine, T.lessons, "9.1")] == [(1, True)]


def test_changed_file_bumps_the_version_and_keeps_the_old_row(content_engine, root):
    """CNT-05: a stored answer can keep pointing at the version it answered."""
    load_content(content_engine, root, on_approved=lambda e: None)
    edit(root, LESSON, "FIXTURE key point.", "FIXTURE key point, revised.")
    result, _ = load_content(content_engine, root, on_approved=lambda e: None)
    assert result.updated == 1
    assert [v[:2] for v in versions(content_engine, T.lessons, "9.1")] == [(1, False), (2, True)]
    with content_engine.connect() as conn:
        old = conn.execute(
            select(T.lessons.c.blocks).where(T.lessons.c.id == "9.1", T.lessons.c.version == 1)
        ).scalar()
        served = content_repo.get_lesson(conn, "9.1", "en")
    assert old["en"]["key_point"] == "FIXTURE key point."
    assert served["version"] == 2
    assert served["blocks"]["key_point"] == "FIXTURE key point, revised."
    # Untouched items keep version 1.
    assert [v[:2] for v in versions(content_engine, T.questions, "q-9.1-01")] == [(1, True)]


def test_question_versions_bump_independently(content_engine, root):
    load_content(content_engine, root, on_approved=lambda e: None)
    edit(root, "module-09/questions/9.1.yaml", "FIXTURE question one", "FIXTURE question 1")
    load_content(content_engine, root, on_approved=lambda e: None)
    assert [v[:2] for v in versions(content_engine, T.questions, "q-9.1-01")] == [
        (1, False),
        (2, True),
    ]
    assert [v[:2] for v in versions(content_engine, T.questions, "q-9.1-02")] == [(1, True)]


def test_drafts_are_stored_but_never_served(content_engine, root):
    """CNT-03: only approved items reach learners."""
    load_content(content_engine, root, on_approved=lambda e: None)
    with content_engine.connect() as conn:
        assert versions(content_engine, T.lessons, "9.2")[0][1] is True  # stored and current
        assert content_repo.get_lesson(conn, "9.2", "en") is None
        assert content_repo.get_lesson(conn, "9.1", "en") is not None
        served = content_repo.approved_questions(conn, "9.1")
        assert [q["id"] for q in served] == ["q-9.1-01", "q-9.1-02"]  # q-9.1-03 is a draft
        assert content_repo.approved_questions(conn, "9.2") == []
        courses = content_repo.list_courses(conn)
    lessons = courses[0]["modules"][0]["topics"][0]["lessons"]
    assert [lesson["id"] for lesson in lessons] == ["9.1"]


def test_approved_lesson_under_a_draft_parent_is_not_served(content_engine, root):
    load_content(content_engine, root, on_approved=lambda e: None)
    with content_engine.begin() as conn:  # a draft parent slipped in by hand
        conn.execute(
            T.modules.update()
            .where(T.modules.c.id == "module-09")
            .values(status="draft", approved_by=None, approved_at=None)
        )
    with content_engine.connect() as conn:
        assert content_repo.get_lesson(conn, "9.1", "en") is None
        assert content_repo.list_courses(conn)[0]["modules"] == []


def test_withdrawing_an_approved_lesson_stops_serving_it(content_engine, root):
    load_content(content_engine, root, on_approved=lambda e: None)
    edit(
        root,
        LESSON,
        "status: approved\napproved_by: fixture-owner\napproved_at: 2026-01-01T00:00:00Z\n",
        "status: draft\n",
    )
    edit(
        root,
        "module-09/questions/9.1.yaml",
        "status: approved\n  approved_by: fixture-owner\n  approved_at: 2026-01-01T00:00:00Z",
        "status: draft",
    )
    load_content(content_engine, root, on_approved=lambda e: None)
    with content_engine.connect() as conn:
        assert content_repo.get_lesson(conn, "9.1", "en") is None
    assert [v[:2] for v in versions(content_engine, T.lessons, "9.1")] == [(1, False), (2, True)]


def test_an_item_removed_from_the_files_is_retired_then_restored(content_engine, root):
    load_content(content_engine, root, on_approved=lambda e: None)
    saved = (root / LESSON).read_text(encoding="utf-8")
    (root / LESSON).unlink()
    (root / "module-09/questions/9.1.yaml").unlink()
    result, _ = load_content(content_engine, root, on_approved=lambda e: None)
    assert result.retired == 4  # lesson 9.1 and its three questions
    with content_engine.connect() as conn:
        assert content_repo.get_lesson(conn, "9.1", "en") is None
    assert [v[:2] for v in versions(content_engine, T.lessons, "9.1")] == [(1, False)]
    (root / LESSON).write_text(saved, encoding="utf-8")
    result, _ = load_content(content_engine, root, on_approved=lambda e: None)
    assert result.restored == 1
    assert [v[:2] for v in versions(content_engine, T.lessons, "9.1")] == [(1, True)]


def test_invalid_content_loads_nothing(content_engine, root):
    edit(root, LESSON, "terms: [fixture-term]", "terms: [nope]")
    with pytest.raises(ContentInvalid) as raised:
        load_content(content_engine, root, on_approved=lambda e: None)
    assert any("nope" in i.message for i in raised.value.issues)
    assert total_rows(content_engine) == 0


def test_approval_event_is_emitted_once_per_approved_version(content_engine, root):
    """CNT-02: the loader hands each newly approved version to the audit seam."""
    events = []
    load_content(content_engine, root, on_approved=events.append)
    approved = {(e.kind, e.item_id, e.version) for e in events}
    assert ("lessons", "9.1", 1) in approved
    assert ("questions", "q-9.1-01", 1) in approved
    assert ("lessons", "9.2", 1) not in approved  # drafts record no approval
    assert all(e.approved_by == "fixture-owner" and e.approved_at.year == 2026 for e in events)

    events.clear()
    load_content(content_engine, root, on_approved=events.append)
    assert events == []  # nothing changed, nothing to record

    edit(root, LESSON, "FIXTURE key point.", "FIXTURE key point, revised.")
    load_content(content_engine, root, on_approved=events.append)
    assert [(e.kind, e.item_id, e.version) for e in events] == [("lessons", "9.1", 2)]


def test_default_sink_writes_a_structured_log_line(content_engine, root, caplog):
    with caplog.at_level(logging.INFO, logger="zs.content"):
        load_content(content_engine, root)
    lines = [json.loads(r.message) for r in caplog.records if r.name == "zs.content"]
    lesson = next(x for x in lines if x["event"] == "content.approved" and x["id"] == "9.1")
    assert lesson["kind"] == "lessons"
    assert lesson["approved_by"] == "fixture-owner"
    assert lesson["version"] == 1
    assert len(lesson["content_hash"]) == 64


def test_database_refuses_an_approved_row_without_an_approver(content_engine, root):
    load_content(content_engine, root, on_approved=lambda e: None)
    with pytest.raises(IntegrityError, match="ck_lessons_approval"):
        with content_engine.begin() as conn:
            conn.execute(T.lessons.update().where(T.lessons.c.id == "9.1").values(approved_by=None))


def test_database_allows_one_current_row_per_item(content_engine, root):
    load_content(content_engine, root, on_approved=lambda e: None)
    with content_engine.connect() as conn:
        row = dict(conn.execute(select(T.lessons).where(T.lessons.c.id == "9.1")).mappings().one())
    with pytest.raises(IntegrityError, match="uq_lessons_current"):
        with content_engine.begin() as conn:
            conn.execute(T.lessons.insert().values(**{**row, "version": 2}))


def test_the_sample_content_loads_as_drafts_that_no_learner_sees(content_engine):
    result, issues = load_content(content_engine, REAL_CONTENT, on_approved=lambda e: None)
    assert result.created > 0 and result.approvals == []
    with content_engine.connect() as conn:
        assert content_repo.get_lesson(conn, "1.4", "en") is None
        assert content_repo.list_courses(conn) == []
        assert content_repo.approved_questions(conn, "1.4") == []
    assert count(content_engine, T.questions) == 4
    assert any(i.level == "warning" for i in issues)  # the pictures are placeholders


def test_cli_loads_the_directory_from_settings(pg, content_engine, root, monkeypatch, caplog):
    monkeypatch.setenv("CORE_DATABASE_URL", pg.url_for("core_app"))
    monkeypatch.setenv("CORE_CONTENT_DIR", str(root))
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        with caplog.at_level(logging.INFO, logger="zs.content"):
            assert loader.main([]) == 0
            assert count(content_engine, T.lessons) == 2
            assert loader.main([]) == 0
        assert count(content_engine, T.lessons) == 2
        summaries = [json.loads(r.message) for r in caplog.records if "content.loaded" in r.message]
        assert [s["created"] for s in summaries] == [11, 0]
        assert summaries[1]["unchanged"] == 11
    finally:
        get_engine().dispose()
        get_settings.cache_clear()
        get_engine.cache_clear()


def test_cli_rejects_invalid_content(pg, content_engine, root, monkeypatch, capsys):
    edit(root, LESSON, "terms: [fixture-term]", "terms: [nope]")
    monkeypatch.setenv("CORE_DATABASE_URL", pg.url_for("core_app"))
    get_settings.cache_clear()
    get_engine.cache_clear()
    try:
        assert loader.main(["--dir", str(root)]) == 1
        assert "term 'nope' is not in glossary.yaml" in capsys.readouterr().err
        assert total_rows(content_engine) == 0
    finally:
        get_engine().dispose()
        get_settings.cache_clear()
        get_engine.cache_clear()


def test_cli_check_touches_no_database(root, monkeypatch):
    monkeypatch.delenv("CORE_DATABASE_URL", raising=False)
    assert loader.main(["--check", "--dir", str(root)]) == 0


def test_content_tables_live_in_the_core_schema(pg):
    """The content tables live in core's own schema (ADR-0002)."""
    with psycopg.connect(pg.url_for("core_app")) as conn:
        names = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'core'"
            )
        }
    assert {"courses", "modules", "topics", "lessons", "questions", "glossary_terms"} <= names
