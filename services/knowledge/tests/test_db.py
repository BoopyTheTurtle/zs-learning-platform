"""PRN-07, ADR-0003: the AI read path cannot change the knowledge base, and each service
keeps to its own schema."""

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


@pytest.fixture
def probe_table(pg):
    """A table created by knowledge_rw, as ingestion would create one, holding one row."""
    with psycopg.connect(pg.url_for("knowledge_rw"), autocommit=True) as conn:
        conn.execute("CREATE TABLE knowledge.probe_doc (id int PRIMARY KEY, body text)")
        conn.execute("INSERT INTO knowledge.probe_doc VALUES (1, 'approved text')")
    yield "knowledge.probe_doc"
    with psycopg.connect(pg.url_for("knowledge_rw"), autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS knowledge.probe_doc")


def run_as(engine, statement: str):
    with engine.begin() as conn:
        return conn.execute(text(statement))


def test_to_sqlalchemy_url_selects_the_psycopg_driver():
    assert db.to_sqlalchemy_url("postgresql://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    assert db.to_sqlalchemy_url("postgres://u:p@h/d") == "postgresql+psycopg://u:p@h/d"


def test_upgrade_records_the_head_revision_in_the_knowledge_schema(pg):
    url = pg.url_for("knowledge_rw")
    command.upgrade(alembic_config(url), "head")
    with psycopg.connect(url) as conn:
        rows = conn.execute("SELECT version_num FROM knowledge.alembic_version").fetchall()
    # The head of the migration scripts, so a new migration needs no edit here.
    head = ScriptDirectory.from_config(alembic_config(url)).get_current_head()
    assert head is not None and rows == [(head,)]


def test_upgrade_can_run_twice(pg):
    config = alembic_config(pg.url_for("knowledge_rw"))
    command.upgrade(config, "head")
    command.upgrade(config, "head")


@pytest.mark.parametrize("role", ["knowledge_rw", "knowledge_ai_ro"])
def test_both_engines_scope_queries_to_the_knowledge_schema(pg, role):
    engine = db.make_engine(pg.url_for(role))
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SHOW search_path")).scalar() == "knowledge"
            assert conn.execute(text("SELECT current_user")).scalar() == role
    finally:
        engine.dispose()


def test_read_only_role_reads_nothing_the_writer_creates_until_granted(pg, probe_table):
    """Ticket 33: no default privilege hands new tables to the AI role."""
    ro = db.make_engine(pg.url_for("knowledge_ai_ro"))
    try:
        with pytest.raises(ProgrammingError, match="permission denied"):
            run_as(ro, f"SELECT body FROM {probe_table} WHERE id = 1")
        with psycopg.connect(pg.url_for("knowledge_rw"), autocommit=True) as conn:
            conn.execute(f"GRANT SELECT ON {probe_table} TO knowledge_ai_ro")
        body = run_as(ro, f"SELECT body FROM {probe_table} WHERE id = 1").scalar()
    finally:
        ro.dispose()
    assert body == "approved text"


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO knowledge.probe_doc VALUES (2, 'injected')",
        "UPDATE knowledge.probe_doc SET body = 'tampered'",
        "DELETE FROM knowledge.probe_doc",
        "TRUNCATE knowledge.probe_doc",
        "DROP TABLE knowledge.probe_doc",
        "ALTER TABLE knowledge.probe_doc ADD COLUMN note text",
        "CREATE TABLE knowledge.probe_new (id int)",
        "CREATE INDEX probe_idx ON knowledge.probe_doc (body)",
    ],
)
def test_read_only_role_cannot_change_the_knowledge_base(pg, probe_table, statement):
    ro = db.make_engine(pg.url_for("knowledge_ai_ro"))
    try:
        with pytest.raises(ProgrammingError, match="permission denied|must be owner"):
            run_as(ro, statement)
    finally:
        ro.dispose()
    rw = db.make_engine(pg.url_for("knowledge_rw"))
    try:
        rows = run_as(rw, f"SELECT id, body FROM {probe_table}").all()
    finally:
        rw.dispose()
    assert rows == [(1, "approved text")]


def test_read_only_role_cannot_become_the_writer(pg):
    ro = db.make_engine(pg.url_for("knowledge_ai_ro"))
    try:
        with pytest.raises(ProgrammingError, match="permission denied"):
            run_as(ro, "SET ROLE knowledge_rw")
    finally:
        ro.dispose()


def test_writer_can_change_the_knowledge_base(pg, probe_table):
    rw = db.make_engine(pg.url_for("knowledge_rw"))
    try:
        run_as(rw, f"INSERT INTO {probe_table} VALUES (2, 'second')")
        count = run_as(rw, f"SELECT count(*) FROM {probe_table}").scalar()
    finally:
        rw.dispose()
    assert count == 2


@pytest.mark.parametrize("role", ["knowledge_rw", "knowledge_ai_ro"])
def test_knowledge_roles_cannot_read_the_core_schema(pg, role):
    with psycopg.connect(pg.url_for("core_owner"), autocommit=True) as conn:
        conn.execute("CREATE TABLE core.probe_isolation (id int)")
    engine = db.make_engine(pg.url_for(role))
    try:
        with pytest.raises(ProgrammingError, match="permission denied"):
            run_as(engine, "SELECT * FROM core.probe_isolation")
    finally:
        engine.dispose()
        with psycopg.connect(pg.url_for("core_owner"), autocommit=True) as conn:
            conn.execute("DROP TABLE core.probe_isolation")


@pytest.mark.parametrize(
    ("getter", "variable"),
    [
        (db.get_rw_engine, "KNOWLEDGE_DATABASE_URL_RW"),
        (db.get_ai_ro_engine, "KNOWLEDGE_DATABASE_URL_AI_RO"),
    ],
)
def test_engines_need_their_database_url(monkeypatch, getter, variable):
    monkeypatch.delenv(variable, raising=False)
    get_settings.cache_clear()
    getter.cache_clear()
    with pytest.raises(RuntimeError, match=variable):
        getter()


def test_engines_use_the_configured_urls(pg, monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_DATABASE_URL_RW", pg.url_for("knowledge_rw"))
    monkeypatch.setenv("KNOWLEDGE_DATABASE_URL_AI_RO", pg.url_for("knowledge_ai_ro"))
    for cached in (get_settings, db.get_rw_engine, db.get_ai_ro_engine):
        cached.cache_clear()
    try:
        for getter, role in (
            (db.get_rw_engine, "knowledge_rw"),
            (db.get_ai_ro_engine, "knowledge_ai_ro"),
        ):
            assert run_as(getter(), "SELECT current_user").scalar() == role
    finally:
        db.get_rw_engine().dispose()
        db.get_ai_ro_engine().dispose()
        for cached in (get_settings, db.get_rw_engine, db.get_ai_ro_engine):
            cached.cache_clear()
