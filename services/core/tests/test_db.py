"""NFR-07, ADR-0002: core owns its schema, its roles, and its migration history."""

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
