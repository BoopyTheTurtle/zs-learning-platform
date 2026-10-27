"""Shared helpers for the content tests that need a database."""

import shutil
from pathlib import Path

from alembic import command
from sqlalchemy import text

from app import content_tables as T
from tests.test_db import alembic_config

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "content"


def migrate(url: str) -> None:
    command.upgrade(alembic_config(url), "head")


def wipe(engine) -> None:
    with engine.begin() as conn:
        names = ", ".join(f"core.{t.name}" for t in T.ALL_TABLES)
        names += ", core.quiz_attempts, core.quiz_answers, core.lesson_progress"
        # CASCADE also empties the attempt and answer tables that point at content versions.
        conn.execute(text(f"TRUNCATE {names} CASCADE"))


def copy_fixtures(tmp_path: Path) -> Path:
    root = tmp_path / "content"
    shutil.copytree(FIXTURES, root)
    return root
