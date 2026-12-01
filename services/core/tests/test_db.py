"""NFR-07, ADR-0002: core owns its schema, its roles, and its migration history.

ADR-0015, #171: the tables of the retired lesson model are gone at head."""

from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app import db
from app.config import get_settings

SERVICE_ROOT = Path(__file__).resolve().parents[1]


def alembic_config(url: str) -> Config:
    config = Config(str(SERVICE_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(SERVICE_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def test_to_sqlalchemy_url_selects_the_psycopg_driver():
    assert db.to_sqlalchemy_url("postgresql://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    assert db.to_sqlalchemy_url("postgres://u:p@h/d") == "postgresql+psycopg://u:p@h/d"


def test_upgrade_records_the_head_revision_in_the_core_schema(pg):
    config = alembic_config(pg.url_for("core_owner"))
    command.upgrade(config, "head")
    with psycopg.connect(pg.url_for("core_owner")) as conn:
        rows = conn.execute("SELECT version_num FROM core.alembic_version").fetchall()
    assert rows == [(ScriptDirectory.from_config(config).get_current_head(),)]


def test_migration_history_has_a_single_head():
    """Parallel branches each add a migration; a merge that forks the history fails here."""
    scripts = ScriptDirectory.from_config(alembic_config("postgresql://unused/unused"))
    assert len(scripts.get_heads()) == 1


def test_upgrade_can_run_twice(pg):
    config = alembic_config(pg.url_for("core_owner"))
    command.upgrade(config, "head")
    command.upgrade(config, "head")


RETIRED_TABLES = {
    "glossary_terms",
    "courses",
    "modules",
    "topics",
    "lessons",
    "questions",
    "quiz_attempts",
    "quiz_answers",
    "lesson_progress",
}


def core_tables(url: str) -> set[str]:
    with psycopg.connect(url) as conn:
        rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'core'")
        return {row[0] for row in rows.fetchall()}


def test_nfr07_the_retired_lesson_tables_are_gone_at_head(pg):
    url = pg.url_for("core_owner")
    command.upgrade(alembic_config(url), "head")
    tables = core_tables(url)
    assert not RETIRED_TABLES & tables
    assert {"learning_courses", "learning_questions", "learning_test_attempts"} <= tables


LEGACY_ROWS = """
INSERT INTO core.lessons (id, version, current, status, content_hash, module_id, topic_id, tier,
                          title, blocks, terms)
VALUES ('9.1', 1, true, 'draft', 'h', 'module-09', 't', 'CLS', '{}', '{}', '[]');
INSERT INTO core.questions (id, version, current, status, content_hash, lesson_id, objective, type,
                            critical, tier, text, options, answer, explanation, topics, terms)
VALUES ('q-9.1-01', 1, true, 'draft', 'h', '9.1', 'o', 'true_false', false, 'CLS', '{}', '[]',
        '{}', '{}', '[]', '[]');
INSERT INTO core.quiz_attempts (id, learner_id, lesson_id, lesson_version, kind, number, rules)
VALUES ('00000000-0000-0000-0000-000000000001', 'zs-k4m7q2x9', '9.1', 1, 'first', 1, '{}');
INSERT INTO core.quiz_answers (attempt_id, question_id, position, learner_id, lesson_id,
                               lesson_version, question_version)
VALUES ('00000000-0000-0000-0000-000000000001', 'q-9.1-01', 1, 'zs-k4m7q2x9', '9.1', 1, 1);
INSERT INTO core.lesson_progress (learner_id, lesson_id, status)
VALUES ('zs-k4m7q2x9', '9.1', 'in_progress');
"""


def test_nfr07_the_downgrade_recreates_the_retired_tables_and_the_upgrade_drops_them(
    pg, core_engine
):
    """The upgrade drops the tables with rows in them, as an existing database holds them. The
    round trip touches only the retired tables, so the shared database stays usable."""
    url = pg.url_for("core_owner")  # migrations run as the owner role (#189)
    config = alembic_config(url)
    kept = core_tables(url)
    with core_engine.connect() as conn:
        users = conn.execute(text("SELECT count(*) FROM core.users")).scalar()
    try:
        command.downgrade(config, "core_app_grants")
        # The way down also drops the empty tables of later revisions (#257); the way up
        # brings them back.
        assert RETIRED_TABLES <= core_tables(url) <= kept | RETIRED_TABLES
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(LEGACY_ROWS)
    finally:
        command.upgrade(config, "head")
    assert core_tables(url) == kept
    with core_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM core.users")).scalar() == users


def test_engine_scopes_queries_to_the_core_schema(pg):
    engine = db.make_engine(pg.url_for("core_owner"))
    with engine.begin() as conn:
        assert conn.execute(text("SHOW search_path")).scalar() == "core"
        conn.execute(text("CREATE TABLE probe_scope (id int)"))
        schema = conn.execute(
            text("SELECT schemaname FROM pg_tables WHERE tablename = 'probe_scope'")
        ).scalar()
        conn.execute(text("DROP TABLE probe_scope"))
    engine.dispose()
    assert schema == "core"


def test_core_cannot_read_the_knowledge_schema(pg):
    with psycopg.connect(pg.url_for("knowledge_rw"), autocommit=True) as conn:
        conn.execute("CREATE TABLE knowledge.probe_isolation (id int)")
    engine = db.make_engine(pg.url_for("core_app"))
    try:
        with pytest.raises(ProgrammingError, match="permission denied"):
            with engine.connect() as conn:
                conn.execute(text("SELECT * FROM knowledge.probe_isolation"))
    finally:
        engine.dispose()
        with psycopg.connect(pg.url_for("knowledge_rw"), autocommit=True) as conn:
            conn.execute("DROP TABLE knowledge.probe_isolation")


def test_get_engine_needs_a_database_url(monkeypatch):
    monkeypatch.delenv("CORE_DATABASE_URL", raising=False)
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    with pytest.raises(RuntimeError, match="CORE_DATABASE_URL"):
        db.get_engine()


def test_get_engine_uses_the_configured_url(pg, monkeypatch):
    monkeypatch.setenv("CORE_DATABASE_URL", pg.url_for("core_app"))
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    with db.get_engine().connect() as conn:
        assert conn.execute(text("SELECT current_user")).scalar() == "core_app"
    db.get_engine().dispose()
    get_settings.cache_clear()
    db.get_engine.cache_clear()
