"""Shared helpers for the content tests that need a database."""

import shutil
from pathlib import Path

import psycopg
from alembic import command

from app import content_tables as T
from tests.test_db import alembic_config

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "content"


def migrate(pg) -> None:
    """Migrations run as `core_owner`, the role that owns the schema."""
    command.upgrade(alembic_config(pg.url_for("core_owner")), "head")


def wipe(pg) -> None:
    """Empty the content tables. `core_app` holds no TRUNCATE right, so the owner does it."""
    with psycopg.connect(pg.url_for("core_owner"), autocommit=True) as conn:
        names = ", ".join(f"core.{t.name}" for t in T.ALL_TABLES)
        names += ", core.quiz_attempts, core.quiz_answers, core.lesson_progress"
        # CASCADE also empties the attempt and answer tables that point at content versions.
        conn.execute(f"TRUNCATE {names} CASCADE")


def copy_fixtures(tmp_path: Path) -> Path:
    root = tmp_path / "content"
    shutil.copytree(FIXTURES, root)
    return root
