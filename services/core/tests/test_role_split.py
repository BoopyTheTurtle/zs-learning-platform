"""SEC-25, NFR-09 (#189): `core_owner` owns the schema and migrates; `core_app` serves.

Each test acts as a database role and tries the action. `core_app` appends to the audit log and
reads it; it cannot change an entry, switch the append-only trigger off, or create a table.
"""

import base64
import hashlib
import hmac

import psycopg
import pytest
from alembic import command
from psycopg import errors
from sqlalchemy import text

from app import audit
from app.config import get_settings
from tests import pg as pg_helper
from tests.test_db import alembic_config

OWNER = "core_owner"
APP = "core_app"


def run_as(pg, role: str, statement: str):
    with psycopg.connect(pg.url_for(role), autocommit=True) as conn:
        return conn.execute(statement)


def test_sec25_nfr09_core_app_appends_to_the_audit_log_and_reads_it(core_engine):
    with core_engine.begin() as conn:
        assert conn.execute(text("SELECT current_user")).scalar() == APP
        seq = audit.append(conn, "zs-a", "test.split", "t", {"n": 1})
    with core_engine.connect() as conn:
        entry = audit.read(conn, after=seq - 1, limit=1)[0]
        assert audit.verify(conn).valid
    assert (entry["seq"], entry["action"]) == (seq, "test.split")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE core.audit_log SET actor = 'x'",
        "DELETE FROM core.audit_log",
        "TRUNCATE core.audit_log",
        "ALTER TABLE core.audit_log DISABLE TRIGGER audit_log_append_only",
        "ALTER TABLE core.audit_log DISABLE TRIGGER audit_log_no_truncate",
        "ALTER TABLE core.audit_log DISABLE TRIGGER ALL",
        "DROP TRIGGER audit_log_append_only ON core.audit_log",
        "ALTER TABLE core.audit_log ADD COLUMN note text",
        "ALTER TABLE core.audit_log OWNER TO core_app",
        "DROP TABLE core.audit_log",
        "CREATE OR REPLACE FUNCTION core.audit_log_refuse_change() RETURNS trigger"
        " LANGUAGE plpgsql AS $$ BEGIN RETURN NEW; END; $$",
        "DROP FUNCTION core.audit_log_refuse_change() CASCADE",
    ],
)
def test_sec25_core_app_cannot_change_the_audit_log_or_its_trigger(pg, core_engine, statement):
    with core_engine.begin() as conn:
        audit.append(conn, "zs-a", "test.row", "t")
    # The database refuses the right itself; the trigger is never the only guard.
    with pytest.raises(errors.InsufficientPrivilege):
        run_as(pg, APP, statement)
    with core_engine.connect() as conn:
        assert audit.verify(conn).valid


def test_sec25_core_app_cannot_create_a_table_in_the_schema(pg, core_engine):
    with pytest.raises(errors.InsufficientPrivilege):
        run_as(pg, APP, "CREATE TABLE core.probe_app_table (id int)")


def test_sec25_a_new_table_stays_closed_to_core_app_until_a_migration_grants_it(pg, core_engine):
    """No default privilege opens future tables: the owner grants each one on purpose."""
    run_as(pg, OWNER, "CREATE TABLE core.probe_closed (id int)")
    try:
        for statement in (
            "SELECT * FROM core.probe_closed",
            "INSERT INTO core.probe_closed VALUES (1)",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                run_as(pg, APP, statement)
        run_as(pg, OWNER, "GRANT SELECT ON core.probe_closed TO core_app")
        assert run_as(pg, APP, "SELECT count(*) FROM core.probe_closed").fetchone() == (0,)
    finally:
        run_as(pg, OWNER, "DROP TABLE core.probe_closed")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE core.audit_log SET actor = 'x'",
        "DELETE FROM core.audit_log",
        "TRUNCATE core.audit_log",
    ],
)
def test_sec25_the_trigger_still_refuses_the_owner_role(pg, core_engine, statement):
    with core_engine.begin() as conn:
        audit.append(conn, "zs-a", "test.row", "t")
    with pytest.raises(errors.RaiseException, match="append-only"):
        run_as(pg, OWNER, statement)


def test_nfr09_the_migration_command_needs_the_owner_connection(pg, monkeypatch):
    """The serving connection never stands in: migrating as `core_app` is the wrong role."""
    monkeypatch.setenv("CORE_DATABASE_URL", pg.url_for(APP))
    monkeypatch.delenv("CORE_MIGRATION_DATABASE_URL", raising=False)
    get_settings.cache_clear()
    config = alembic_config("")
    try:
        with pytest.raises(RuntimeError, match="CORE_MIGRATION_DATABASE_URL is not set"):
            command.upgrade(config, "head")
    finally:
        get_settings.cache_clear()


def test_nfr09_the_migration_command_runs_as_the_owner_from_its_own_setting(pg, monkeypatch):
    monkeypatch.setenv("CORE_MIGRATION_DATABASE_URL", pg.url_for(OWNER))
    get_settings.cache_clear()
    try:
        command.upgrade(alembic_config(""), "head")
    finally:
        get_settings.cache_clear()
    owner = run_as(
        pg, OWNER, "SELECT tableowner FROM pg_tables WHERE tablename = 'alembic_version'"
    ).fetchone()
    assert owner == (OWNER,)


def test_sec25_a_role_password_with_a_quote_creates_the_role(pg):
    """The init script passes passwords as quoted client variables, never as shell text."""
    password = dict(pg_helper.ROLE_PASSWORDS.values())["CORE_OWNER_DB_PASSWORD"]
    assert "'" in password
    assert run_as(pg, OWNER, "SELECT current_user").fetchone() == (OWNER,)
    # A local test server may trust every login, so check the stored verifier too.
    with psycopg.connect(pg.admin_url) as admin:
        verifier = admin.execute(
            "SELECT rolpassword FROM pg_authid WHERE rolname = %s", (OWNER,)
        ).fetchone()[0]
    assert scram_verifier_matches(verifier, password)
    assert not scram_verifier_matches(verifier, password.replace("'", ""))
    script = pg_helper.INIT_SCRIPT.read_text(encoding="utf-8")
    assert "${" not in script and "PASSWORD '" not in script


def scram_verifier_matches(verifier: str, password: str) -> bool:
    """Whether a `SCRAM-SHA-256$<iterations>:<salt>$<stored key>:<server key>` fits a password."""
    scheme, _, rest = verifier.partition("$")
    assert scheme == "SCRAM-SHA-256", verifier[:16]
    head, _, keys = rest.partition("$")
    iterations, _, salt = head.partition(":")
    salted = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), base64.b64decode(salt), int(iterations)
    )
    client_key = hmac.new(salted, b"Client Key", "sha256").digest()
    stored_key = base64.b64encode(hashlib.sha256(client_key).digest()).decode()
    return stored_key == keys.partition(":")[0]
