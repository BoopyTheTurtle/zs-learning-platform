"""SEC-25, NFR-09 (#190): the move script takes an existing database to the owner-role split.

The fixture builds a database the old way: `core_app` owns the schema, runs the migrations up
to the last one before the split, and writes data. It then runs the SQL of
infra/postgres/move-to-owner-role.sh as a dry run, for real, and a second time. The tests read
the recorded states and act as each role on the result.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

import psycopg
import pytest
from alembic import command
from psycopg import errors
from sqlalchemy.engine import make_url

from app import audit, seed
from app.db import make_engine
from tests.conftest import PASSWORD
from tests.test_db import alembic_config
from tests.test_role_split import scram_verifier_matches

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "infra" / "postgres" / "move-to-owner-role.sh"
DATABASE = "zs_move_test"
EMPTY_DATABASE = "zs_move_empty"
PARKED = "core_owner_parked"
LAST_REVISION_BEFORE_THE_SPLIT = "module_outcomes"
# Quotes and a dollar sign: the script passes the password as a psql client variable.
OWNER_PASSWORD = "mv-'own\"er$pw"

OBJECTS = """
SELECT 'schema', n.nspname::text, n.nspowner::regrole::text, coalesce(n.nspacl::text[], '{}')
  FROM pg_namespace n WHERE n.nspname = 'core'
UNION ALL
SELECT c.relkind::text, c.relname::text, c.relowner::regrole::text,
       coalesce(c.relacl::text[], '{}')
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'core'
UNION ALL
SELECT 'function', p.oid::regprocedure::text, p.proowner::regrole::text,
       coalesce(p.proacl::text[], '{}')
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'core'
UNION ALL
SELECT 'trigger', t.tgname::text, t.tgenabled::text, '{}'
  FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = 'core' AND NOT t.tgisinternal
"""


@dataclass
class State:
    objects: list[tuple]  # (kind, name, owner, sorted grants) of everything in the schema
    rows: dict[str, int]
    audit_entries: list[tuple]
    owner_verifier: str | None  # None: the role does not exist

    def owners(self) -> set[str]:
        return {owner for kind, _, owner, _ in self.objects if kind != "trigger"}


@dataclass
class Move:
    admin_url: str
    app_url: str
    owner_url: str
    new_database: list[tuple]
    before: State
    after_dry_run: State
    after_first_run: State
    after_upgrade: State
    after_second_run: State
    second_run_notices: list[str]


def move_sql(finish: str, password: str = OWNER_PASSWORD) -> str:
    """The SQL body of the move script, with its client variables filled in as psql fills them."""
    script = SCRIPT.read_text(encoding="utf-8")
    body = re.search(r"<<'SQL'\r?\n(.*?)\r?\nSQL", script, re.S).group(1)
    literal = "'" + password.replace("'", "''") + "'"
    return body.replace(":'core_owner_password'", literal).replace(":finish", finish)


def run_move(admin_url: str, finish: str = "COMMIT") -> list[str]:
    notices: list[str] = []
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.add_notice_handler(lambda diagnostic: notices.append(diagnostic.message_primary))
        conn.execute(move_sql(finish))
    return notices


def objects(admin_url: str) -> list[tuple]:
    with psycopg.connect(admin_url) as conn:
        found = conn.execute(OBJECTS).fetchall()
    return sorted((kind, name, owner, tuple(sorted(acl))) for kind, name, owner, acl in found)


def state(admin_url: str) -> State:
    found = objects(admin_url)
    with psycopg.connect(admin_url) as conn:
        rows = {
            name: conn.execute(f'SELECT count(*) FROM core."{name}"').fetchone()[0]
            for kind, name, _, _ in found
            if kind == "r"
        }
        entries = conn.execute("SELECT seq, hash FROM core.audit_log ORDER BY seq").fetchall()
        verifier = conn.execute(
            "SELECT rolpassword FROM pg_authid WHERE rolname = 'core_owner'"
        ).fetchone()
    return State(found, rows, entries, verifier and verifier[0])


def run_as(url: str, statement: str):
    with psycopg.connect(url, autocommit=True) as conn:
        return conn.execute(statement)


def _url(base: str, **parts) -> str:
    return make_url(base).set(**parts).render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def move(pg, core_engine):
    """A database built before the split, moved twice. Roles belong to the whole server, so the
    suite's own `core_owner` steps aside under another name while this module runs."""
    new_database = objects(pg.admin_url)
    admin_url = _url(pg.admin_url, database=DATABASE)
    app_url = _url(pg.url_for("core_app"), database=DATABASE)
    owner_url = _url(pg.url_for("core_owner"), database=DATABASE, password=OWNER_PASSWORD)

    def drop_databases(admin):
        for name in (DATABASE, EMPTY_DATABASE):
            admin.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")

    with psycopg.connect(pg.admin_url, autocommit=True) as admin:
        drop_databases(admin)
        admin.execute(f"DROP ROLE IF EXISTS {PARKED}")  # left by a run that was killed
        admin.execute(f"ALTER ROLE core_owner RENAME TO {PARKED}")
        try:
            admin.execute(f"CREATE DATABASE {DATABASE}")
            admin.execute(f"CREATE DATABASE {EMPTY_DATABASE}")
            # What the init script did before the split (#189).
            run_as(admin_url, "CREATE SCHEMA core AUTHORIZATION core_app")
            run_as(admin_url, "REVOKE ALL ON SCHEMA public FROM PUBLIC")
            command.upgrade(alembic_config(app_url), LAST_REVISION_BEFORE_THE_SPLIT)
            engine = make_engine(app_url)
            # The roles of that revision: the medical reviewer came later (#244).
            known = tuple(u for u in seed.DEMO_USERS if "medical_reviewer" not in u.roles)
            with engine.begin() as conn, mock.patch.object(seed, "DEMO_USERS", known):
                seed.seed(conn, PASSWORD)
                audit.append(conn, "zs-a", "test.before_move", "t", {"n": 1})
                audit.append(conn, "zs-a", "test.before_move", "t", {"n": 2})
            engine.dispose()

            before = state(admin_url)
            run_move(admin_url, finish="ROLLBACK")
            after_dry_run = state(admin_url)
            run_move(admin_url)
            after_first_run = state(admin_url)
            # The next start of core: the remaining migrations run as the owner.
            command.upgrade(alembic_config(owner_url), "head")
            after_upgrade = state(admin_url)
            second_run_notices = run_move(admin_url)
            yield Move(
                admin_url=admin_url,
                app_url=app_url,
                owner_url=owner_url,
                new_database=new_database,
                before=before,
                after_dry_run=after_dry_run,
                after_first_run=after_first_run,
                after_upgrade=after_upgrade,
                after_second_run=state(admin_url),
                second_run_notices=second_run_notices,
            )
        finally:
            drop_databases(admin)
            admin.execute("DROP ROLE IF EXISTS core_owner")
            admin.execute(f"ALTER ROLE {PARKED} RENAME TO core_owner")


def test_sec25_a_dry_run_reports_and_changes_nothing(move):
    assert move.before.owners() == {"core_app"}
    assert move.before.owner_verifier is None
    assert move.after_dry_run == move.before


def test_sec25_the_move_gives_the_schema_and_every_object_in_it_to_core_owner(move):
    assert move.after_first_run.owners() == {"core_owner"}


def test_sec25_nfr09_the_moved_database_has_the_owners_and_grants_of_a_new_one(move):
    """The script applies the grants itself; the migrations that follow change none. Right
    after the move the database still holds the retired lesson tables (#184), which the
    upgrade then drops, and lacks the tables that later migrations add (#257), so the first
    comparison covers the objects both have."""
    kept = {name for _, name, *_ in move.new_database}
    moved = {name for _, name, *_ in move.after_first_run.objects}
    assert [o for o in move.after_first_run.objects if o[1] in kept] == [
        o for o in move.new_database if o[1] in moved
    ]
    assert move.after_upgrade.objects == move.new_database


def test_nfr09_the_move_keeps_every_row_and_the_audit_chain(move):
    assert move.before.rows["users"] > 0
    assert len(move.before.audit_entries) >= 2
    assert move.after_first_run.rows == move.before.rows
    for after in (move.after_first_run, move.after_second_run):
        # The upgrade drops the retired lesson tables (#184) and adds empty new ones (#257);
        # every table that was there before and stays keeps its rows.
        assert {t: n for t, n in after.rows.items() if t in move.before.rows} == {
            t: n for t, n in move.before.rows.items() if t in after.rows
        }
        assert after.audit_entries == move.before.audit_entries
    assert "users" in move.after_second_run.rows
    engine = make_engine(move.app_url)
    with engine.connect() as conn:
        assert audit.verify(conn).valid
    engine.dispose()


def test_sec25_nfr09_a_second_run_changes_nothing(move):
    second, first = move.after_second_run, move.after_upgrade
    assert (second.objects, second.rows, second.audit_entries) == (
        first.objects,
        first.rows,
        first.audit_entries,
    )
    assert any("nothing to move" in notice for notice in move.second_run_notices)


def test_sec25_nfr09_core_app_keeps_working_after_the_move(move):
    engine = make_engine(move.app_url)
    try:
        with engine.connect() as conn:
            seq = audit.append(conn, "zs-a", "test.after_move", "t", {"n": 3})
            assert audit.read(conn, after=seq - 1, limit=1)[0]["action"] == "test.after_move"
            assert audit.verify(conn).valid
            conn.rollback()  # leave the audit log as the move left it
    finally:
        engine.dispose()
    assert run_as(move.app_url, "SELECT count(*) FROM core.users").fetchone()[0] > 0
    run_as(move.app_url, "UPDATE core.users SET id = id")
    run_as(move.app_url, "DELETE FROM core.users WHERE false")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE core.audit_log SET actor = 'x'",
        "DELETE FROM core.audit_log",
        "TRUNCATE core.audit_log",
        "ALTER TABLE core.audit_log DISABLE TRIGGER audit_log_append_only",
        "ALTER TABLE core.audit_log DISABLE TRIGGER audit_log_no_truncate",
        "ALTER TABLE core.audit_log OWNER TO core_app",
        "DROP FUNCTION core.audit_log_refuse_change() CASCADE",
        "CREATE TABLE core.probe_app_table (id int)",
    ],
)
def test_sec25_core_app_cannot_change_the_audit_log_after_the_move(move, statement):
    with pytest.raises(errors.InsufficientPrivilege):
        run_as(move.app_url, statement)
    assert state(move.admin_url).audit_entries == move.before.audit_entries


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE core.audit_log SET actor = 'x'",
        "DELETE FROM core.audit_log",
        "TRUNCATE core.audit_log",
    ],
)
def test_sec25_the_audit_trigger_still_refuses_changes_after_the_move(move, statement):
    with pytest.raises(errors.RaiseException, match="append-only"):
        run_as(move.owner_url, statement)


def test_sec25_a_new_table_stays_closed_to_core_app_after_the_move(move):
    run_as(move.owner_url, "CREATE TABLE core.probe_closed (id int)")
    try:
        with pytest.raises(errors.InsufficientPrivilege):
            run_as(move.app_url, "SELECT * FROM core.probe_closed")
    finally:
        run_as(move.owner_url, "DROP TABLE core.probe_closed")


def test_sec25_an_owner_password_with_quotes_survives_the_move(move):
    assert "'" in OWNER_PASSWORD and '"' in OWNER_PASSWORD
    assert run_as(move.owner_url, "SELECT current_user").fetchone() == ("core_owner",)
    # A local test server may trust every login, so check the stored verifier too.
    for after in (move.after_first_run, move.after_second_run):
        assert scram_verifier_matches(after.owner_verifier, OWNER_PASSWORD)
        assert not scram_verifier_matches(after.owner_verifier, OWNER_PASSWORD.replace("'", ""))
    script = SCRIPT.read_text(encoding="utf-8")
    assert "${" not in move_sql("COMMIT", "") and "PASSWORD '" not in script


def test_sec25_the_move_refuses_an_object_that_another_role_owns(move):
    """The script moves what `core_app` owns and guesses at nothing else."""
    run_as(move.admin_url, "CREATE TABLE core.probe_stray (id int)")
    try:
        with pytest.raises(errors.RaiseException, match="probe_stray"):
            run_move(move.admin_url)
        assert state(move.admin_url).owners() == {"core_owner", "postgres"}
    finally:
        run_as(move.admin_url, "DROP TABLE core.probe_stray")
    assert state(move.admin_url).objects == move.after_second_run.objects


def test_sec25_the_move_refuses_a_database_without_the_core_schema(move):
    empty_url = _url(move.admin_url, database=EMPTY_DATABASE)
    before = state(move.admin_url)
    with pytest.raises(errors.RaiseException, match="no core schema"):
        run_move(empty_url)
    # The refusal comes first: the role's password stays as it was.
    assert state(move.admin_url) == before


def test_sec25_the_move_changes_roles_ownership_and_grants_only():
    """No statement that removes or writes data, and none that changes a table's shape."""
    sql = re.sub(r"--[^\n]*", "", move_sql("COMMIT"))
    forbidden = (
        r"\b(DROP|TRUNCATE|REVOKE|COPY)\b|\bDELETE\s+FROM\b|\bINSERT\s+INTO\b|\bSET\b"
        r"|\b(CREATE|ALTER)\s+(?!ROLE\b)\w+"
    )
    assert re.findall(forbidden, sql, re.I) == []
    for needed in ("CREATE ROLE", "ALTER ROLE", "REASSIGN OWNED BY core_app TO core_owner"):
        assert needed in sql


def test_sec25_the_move_never_runs_at_container_start():
    """Postgres runs every script in the init directory on first start; the move stays out."""
    assert SCRIPT.parent.name != "init"
    assert not list((SCRIPT.parent / "init").glob("*move*"))
    wiring = [*ROOT.glob("docker-compose*.yml"), *ROOT.glob("services/*/Dockerfile")]
    assert len(wiring) > 3
    for path in wiring:
        assert SCRIPT.name not in path.read_text(encoding="utf-8"), path.name
