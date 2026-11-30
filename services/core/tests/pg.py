"""A throwaway Postgres for database tests, initialised by the real infra script.

The tests run the SQL from infra/postgres/init/01-roles.sh, so they exercise the same
schemas and roles the stack creates. Server choice:
- TEST_DATABASE_URL set (CI service container, or your own Docker): a superuser URL.
- otherwise an embedded server (pgserver), which needs no Docker.
"""

import os
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from sqlalchemy.engine import make_url

INIT_SCRIPT = Path(__file__).resolve().parents[3] / "infra" / "postgres" / "init" / "01-roles.sh"
DATABASE = "zs_test"
ROLE_PASSWORDS = {
    # The quotes prove the init script passes a password as a quoted client variable (#189).
    "core_owner": ("CORE_OWNER_DB_PASSWORD", "owner-'test\"-pw"),
    "core_app": ("CORE_DB_PASSWORD", "core-test-pw"),
    "knowledge_rw": ("KNOWLEDGE_RW_DB_PASSWORD", "rw-test-pw"),
    "knowledge_ai_ro": ("KNOWLEDGE_AI_RO_DB_PASSWORD", "ro-test-pw"),
}


@dataclass
class TestDatabase:
    admin_url: str
    role_urls: dict[str, str]

    def url_for(self, role: str) -> str:
        return self.role_urls[role]


def _url(base: str, **parts) -> str:
    return make_url(base).set(**parts).render_as_string(hide_password=False)


def init_sql(available_extensions: set[str]) -> str:
    """The SQL body of the init script, with test passwords filled in as psql fills them."""
    script = INIT_SCRIPT.read_text(encoding="utf-8")
    body = re.search(r"<<'SQL'\r?\n(.*?)\r?\nSQL", script, re.S).group(1)
    passwords = dict(ROLE_PASSWORDS.values())
    # psql replaces :'name' with the client variable as a quoted literal; do the same here.
    for variable, env_name in re.findall(r'-v (\w+)="\$(\w+)"', script):
        literal = "'" + passwords[env_name].replace("'", "''") + "'"
        body = body.replace(f":'{variable}'", literal)
    # An embedded server may lack contrib extensions; skip only those it cannot load.
    for ext in re.findall(r"CREATE EXTENSION IF NOT EXISTS (\w+);", body):
        if ext not in available_extensions:
            body = body.replace(f"CREATE EXTENSION IF NOT EXISTS {ext};", f"-- skipped: {ext}")
    return body


def _drop(admin: psycopg.Connection) -> None:
    admin.execute(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)")
    for role in ROLE_PASSWORDS:
        admin.execute(f"DROP ROLE IF EXISTS {role}")


def provision(admin_url: str) -> TestDatabase:
    with psycopg.connect(admin_url, autocommit=True) as admin:
        _drop(admin)
        admin.execute(f"CREATE DATABASE {DATABASE}")
        available = {
            row[0] for row in admin.execute("SELECT name FROM pg_available_extensions").fetchall()
        }
    with psycopg.connect(_url(admin_url, database=DATABASE), autocommit=True) as conn:
        conn.execute(init_sql(available))
    return TestDatabase(
        admin_url=_url(admin_url, database=DATABASE),
        role_urls={
            role: _url(admin_url, database=DATABASE, username=role, password=password)
            for role, (_, password) in ROLE_PASSWORDS.items()
        },
    )


def teardown(admin_url: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as admin:
        _drop(admin)


@contextmanager
def server_url() -> Iterator[str]:
    configured = os.environ.get("TEST_DATABASE_URL")
    if configured:
        yield configured
        return
    try:
        import pgserver
    except ImportError:
        pytest.skip("set TEST_DATABASE_URL or install pgserver (Python 3.11 or 3.12)")
    with tempfile.TemporaryDirectory() as data_dir:
        server = pgserver.get_server(Path(data_dir), cleanup_mode="stop")
        try:
            yield server.get_uri()
        finally:
            server.cleanup()
