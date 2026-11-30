"""PRN-07..PRN-11, SEC-25, NFR-09, SCN-06: audit chain, human-control proofs, the AI off switch."""

import datetime as dt

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import audit
from app.content_loader import ApprovalEvent
from tests.conftest import make_token
from tests.test_quiz_api import make_world, start, submit, world  # noqa: F401  (fixtures)

LEARNER4 = "zs-p6v5j8f3"
AI = "service:ai"
ACCESS = f"/v1/admin/users/{LEARNER4}/access"
LEARNER_ACCESS = {"roles": ["learner"], "clearance": "internal"}


def ai_client(db_app) -> TestClient:
    token = make_token(AI, "ai_service")
    return TestClient(db_app, headers={"Authorization": f"Bearer {token}"})


def tail(engine, count=1):
    with engine.connect() as conn:
        total = audit.verify(conn).entries
        return audit.read(conn, after=max(total - count, 0), limit=count)


# --- the chain -------------------------------------------------------------------------------


def test_sec25_entries_chain_by_hash(core_engine):
    with core_engine.begin() as conn:
        first = audit.append(conn, "zs-a", "test.event", "t1", {"n": 1})
        second = audit.append(conn, "zs-a", "test.event", "t2", {"n": 2})
    assert second == first + 1
    with core_engine.connect() as conn:
        rows = {r["seq"]: r for r in audit.read(conn, after=first - 1, limit=2)}
        assert audit.verify(conn).valid
    assert rows[second]["prev_hash"] == rows[first]["hash"]


def test_sec25_the_first_entry_links_to_the_genesis_hash(core_engine):
    with core_engine.begin() as conn:
        audit.append(conn, "zs-a", "test.event", "t")
    with core_engine.connect() as conn:
        assert audit.read(conn, after=0, limit=1)[0]["prev_hash"] == audit.GENESIS_HASH


def test_sec25_verification_detects_tampering(core_engine, pg):
    with core_engine.begin() as conn:
        seq = audit.append(conn, "zs-a", "test.tamper", "t", {"n": 1})
        audit.append(conn, "zs-a", "test.after", "t", {"n": 2})
    with psycopg.connect(pg.admin_url, autocommit=True) as admin:
        admin.execute("SET session_replication_role = replica")  # skips the append-only trigger
        admin.execute("UPDATE core.audit_log SET actor = 'zs-evil' WHERE seq = %s", (seq,))
        try:
            with core_engine.connect() as check:
                result = audit.verify(check)
            assert not result.valid and result.broken_at == seq
        finally:
            admin.execute("UPDATE core.audit_log SET actor = 'zs-a' WHERE seq = %s", (seq,))
    with core_engine.connect() as check:
        assert audit.verify(check).valid


def test_sec25_a_removed_entry_breaks_the_chain(core_engine, pg):
    with core_engine.begin() as conn:
        for n in range(3):
            last = audit.append(conn, "zs-a", "test.gap", "t", {"n": n})
    middle = last - 1
    with psycopg.connect(pg.admin_url, autocommit=True) as admin:
        admin.execute("SET session_replication_role = replica")
        saved = admin.execute("SELECT * FROM core.audit_log WHERE seq = %s", (middle,)).fetchone()
        admin.execute("DELETE FROM core.audit_log WHERE seq = %s", (middle,))
        try:
            with core_engine.connect() as check:
                result = audit.verify(check)
            assert not result.valid and result.broken_at == last
        finally:
            restored = (*saved[:5], Jsonb(saved[5]), *saved[6:])
            admin.execute("INSERT INTO core.audit_log VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", restored)
    with core_engine.connect() as check:
        assert audit.verify(check).valid


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE core.audit_log SET actor = 'x'",
        "DELETE FROM core.audit_log",
        "TRUNCATE core.audit_log",
    ],
)
def test_sec25_the_application_role_cannot_change_or_remove_entries(core_engine, statement):
    with core_engine.begin() as conn:
        audit.append(conn, "zs-a", "test.row", "t")
    # `core_app` holds SELECT and INSERT only (#189); test_role_split.py proves the trigger.
    with pytest.raises(DBAPIError, match="permission denied"):
        with core_engine.begin() as other:
            other.execute(text(statement))


# --- no personal data ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "detail",
    [
        {"name": "Janis Berzins"},
        {"Email": "someone"},
        {"note": "free text"},
        {"who": "jane@example.org"},
        {"nested": {"phone": "123"}},
        {"long": "x" * 201},
        {"odd": object()},
    ],
)
def test_sec25_the_log_refuses_personal_data(core_engine, detail):
    with core_engine.begin() as conn:
        with pytest.raises(ValueError):
            audit.append(conn, "zs-a", "test.pii", "t", detail)


def test_sec25_the_log_holds_pseudonymous_ids_only(login_as, core_engine):
    admin = login_as("admin1")
    admin.put(ACCESS, json={"roles": ["learner", "instructor"], "clearance": "internal"})
    admin.put(ACCESS, json=LEARNER_ACCESS)
    admin.put("/v1/admin/ai", json={"enabled": True})
    with core_engine.connect() as conn:
        blob = str(audit.read(conn, limit=500))
    for handle in ("learner1", "learner4", "admin1", "owner1", "instructor1"):
        assert handle not in blob


# --- the API ---------------------------------------------------------------------------------


def test_nfr09_an_admin_reads_the_log_and_the_verification(login_as):
    admin = login_as("admin1")
    admin.put("/v1/admin/ai", json={"enabled": True})
    entries = admin.get("/v1/audit?limit=500").json()["entries"]
    last = entries[-1]
    assert last["action"] == "ai.switch" and last["detail"] == {"enabled": True}
    assert last["actor"] == "zs-r5q8w3t6"
    verdict = admin.get("/v1/audit/verify").json()
    assert verdict["valid"] is True and verdict["broken_at"] is None
    assert verdict["entries"] >= len(entries)


def test_nfr09_paging_continues_after_the_last_seq(login_as):
    admin = login_as("admin1")
    admin.put("/v1/admin/ai", json={"enabled": True})
    admin.put("/v1/admin/ai", json={"enabled": True})
    first = admin.get("/v1/audit?limit=1").json()["entries"]
    second = admin.get(f"/v1/audit?limit=1&after={first[0]['seq']}").json()["entries"]
    assert second and second[0]["seq"] == first[0]["seq"] + 1


@pytest.mark.parametrize("username", ["learner1", "instructor1", "owner1"])
def test_only_admins_read_the_log(login_as, username):
    client = login_as(username)
    assert client.get("/v1/audit").status_code == 403
    assert client.get("/v1/audit/verify").status_code == 403


# --- the AI principal never decides (PRN-07, PRN-08, PRN-09, PRN-11) --------------------------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "/v1/proposals/p1/approve", None),
        ("post", "/v1/proposals/p1/reject", None),
        ("post", "/v1/lessons/8.1/attempts", None),
        ("post", "/v1/attempts/00000000-0000-0000-0000-000000000000/submit", {"answers": {}}),
        ("put", ACCESS, {"roles": ["admin"], "clearance": "restricted"}),
        ("put", "/v1/admin/ai", {"enabled": False}),
        ("get", "/v1/audit", None),
        ("get", "/v1/audit/verify", None),
    ],
)
def test_prn_the_ai_principal_is_refused(db_app, method, path, body):
    response = getattr(ai_client(db_app), method)(path, **({"json": body} if body else {}))
    assert response.status_code == 403


def test_prn09_a_refused_role_change_leaves_the_user_and_the_log_alone(
    db_app, login_as, core_engine
):
    before = tail(core_engine)
    ai_client(db_app).put(ACCESS, json={"roles": ["admin"], "clearance": "restricted"})
    assert tail(core_engine) == before
    with core_engine.connect() as conn:
        roles = conn.execute(text("SELECT roles FROM core.users WHERE id = :i"), {"i": LEARNER4})
        assert roles.scalar_one() == ["learner"]


# --- role changes and approvals are audited (PRN-11) -----------------------------------------


def test_prn11_a_role_change_writes_an_audit_event(login_as, core_engine):
    admin = login_as("admin1")
    changed = admin.put(
        ACCESS, json={"roles": ["learner", "instructor"], "clearance": "restricted"}
    )
    try:
        assert changed.status_code == 200
        assert changed.json() == {"roles": ["instructor", "learner"], "clearance": "restricted"}
        event = tail(core_engine)[0]
        assert event["action"] == "user.access" and event["target"] == LEARNER4
        assert event["actor"] == "zs-r5q8w3t6"
        assert event["detail"]["old_roles"] == ["learner"]
        assert event["detail"]["new_roles"] == ["instructor", "learner"]
    finally:
        admin.put(ACCESS, json=LEARNER_ACCESS)


def test_sec19_an_administrator_cannot_change_their_own_access(login_as, core_engine):
    admin = login_as("admin1")
    own = "/v1/admin/users/zs-r5q8w3t6/access"
    before = tail(core_engine)
    for body in (
        {"roles": ["admin"], "clearance": "restricted"},
        {"roles": ["learner"], "clearance": "public"},
    ):
        assert admin.put(own, json=body).status_code == 403
    assert tail(core_engine) == before  # a refused change writes nothing
    with core_engine.connect() as conn:
        row = conn.execute(
            text("SELECT roles, clearance FROM core.users WHERE id = 'zs-r5q8w3t6'")
        ).one()
    assert (row.roles, row.clearance) == (["admin"], "restricted")


def test_access_change_validates_input(login_as):
    admin = login_as("admin1")
    unknown = admin.put("/v1/admin/users/nobody/access", json=LEARNER_ACCESS)
    assert unknown.status_code == 404
    for bad in (
        {"roles": ["root"], "clearance": "public"},
        {"roles": ["learner"], "clearance": "secret"},
        {"roles": [], "clearance": "public"},
    ):
        assert admin.put(ACCESS, json=bad).status_code == 422


def test_cnt02_the_loader_sink_records_an_approval(core_engine):
    audit.approval_sink(core_engine)(
        ApprovalEvent(
            kind="lessons",
            item_id="9.9",
            version=3,
            approved_by="zs-c7n2x5k8",
            approved_at=dt.datetime.now(dt.UTC),
            content_hash="ab" * 32,
        )
    )
    event = tail(core_engine)[0]
    assert (event["actor"], event["action"], event["target"]) == (
        "zs-c7n2x5k8",
        "content.approve",
        "lessons/9.9",
    )
    assert event["detail"] == {"version": 3, "content_hash": "ab" * 32}


# --- the off switch (SCN-06) -----------------------------------------------------------------


def test_scn06_with_ai_off_a_learner_still_completes_a_lesson_test(world, login_as):  # noqa: F811
    admin = login_as("admin1")
    learner = login_as("learner1")
    assert learner.get("/v1/ai/status").json() == {"enabled": True}
    assert admin.put("/v1/admin/ai", json={"enabled": False}).json() == {"enabled": False}
    try:
        assert learner.get("/v1/ai/status").json() == {"enabled": False}
        attempt = start(learner).json()
        result = submit(learner, attempt)
        assert result.status_code == 200
        assert result.json()["passed"] is True
    finally:
        admin.put("/v1/admin/ai", json={"enabled": True})
    assert learner.get("/v1/ai/status").json() == {"enabled": True}


def test_scn06_switching_the_ai_is_audited(login_as, core_engine):
    admin = login_as("admin1")
    admin.put("/v1/admin/ai", json={"enabled": False})
    admin.put("/v1/admin/ai", json={"enabled": True})
    assert [e["detail"] for e in tail(core_engine, 2)] == [{"enabled": False}, {"enabled": True}]


def test_scn06_only_admins_switch_the_ai(login_as):
    for username in ("learner1", "instructor1", "owner1"):
        assert login_as(username).put("/v1/admin/ai", json={"enabled": False}).status_code == 403


def test_scn06_a_missing_setting_counts_as_off(core_engine):
    from app.routes_audit import ai_enabled

    with core_engine.connect() as conn:
        assert ai_enabled(conn) is True
    with core_engine.connect() as conn:
        conn.execute(text("DELETE FROM core.app_settings WHERE key = 'ai_enabled'"))
        try:
            assert ai_enabled(conn) is False
        finally:
            conn.rollback()
