"""SEC-19, CNT-01, PRN-11: a course has an owner, and only the owner or a content owner changes it
(#305).

Every instructor reads every course; an instructor who does not own a course gets 403
`not_course_owner` from every operation that changes it. A transfer writes an audit event.
"""

from types import SimpleNamespace

import psycopg
import pytest
from alembic import command
from sqlalchemy import text

from tests import courses_helpers
from tests.courses_helpers import DOC, ID, audit_entries
from tests.questions_helpers import (
    add_module,
    approved_question,
    make_course,
    question_body,
    write_question,
)
from tests.test_db import alembic_config
from tests.test_problem_reports import slide

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

TITLE = {"lv": "Cits", "en": "Other"}
REVISION_BEFORE_OWNERS = "merge_access_and_suggestions"


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def other(login_as):
    return login_as("instructor2")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def course(instructor, owner):
    """A draft course of instructor1: one module with an approved and a draft question, and a
    final test."""
    made = make_course(instructor)
    module = add_module(instructor, made["id"])
    approved = approved_question(instructor, owner, module)
    draft = write_question(instructor, module, question_body(module))
    final = instructor.post(
        f"/v1/courses/{made['id']}/final-test",
        json={"composition": {"mode": "pick", "question_ids": [approved["id"]]}},
    )
    assert final.status_code == 201, final.text
    return SimpleNamespace(id=made["id"], module=module, draft=draft, final_id=final.json()["id"])


def changes(course) -> list[tuple[str, str, dict | None]]:
    """Every operation that changes a course, with a body that would otherwise be accepted."""
    module = course.module
    return [
        ("patch", f"/v1/courses/{course.id}", {"title": TITLE}),
        ("delete", f"/v1/courses/{course.id}", None),
        ("post", f"/v1/courses/{course.id}/modules", {"title": TITLE, "document_id": str(DOC)}),
        ("put", f"/v1/courses/{course.id}/modules/order", {"module_ids": [module["id"]]}),
        ("patch", f"/v1/modules/{module['id']}", {"title": TITLE}),
        ("patch", f"/v1/modules/{module['id']}", {"outcomes": "Nosauc sodus."}),
        ("delete", f"/v1/modules/{module['id']}", None),
        ("post", f"/v1/modules/{module['id']}/questions", question_body(module)),
        ("post", f"/v1/modules/{module['id']}/question-drafts", None),
        ("patch", f"/v1/questions/{course.draft['id']}", {"text": TITLE}),
        ("delete", f"/v1/questions/{course.draft['id']}", None),
        ("post", f"/v1/courses/{course.id}/final-test", {"composition": {"mode": "pick"}}),
        ("patch", f"/v1/tests/{module['test_id']}", {"pass_mark_percent": 50}),
        ("patch", f"/v1/tests/{course.final_id}", {"max_attempts": 9}),
        ("delete", f"/v1/tests/{course.final_id}", None),
        ("post", "/v1/proposals", {"kind": "course_publication", "course_id": course.id}),
    ]


def snapshot(client, course) -> tuple:
    return (
        client.get(f"/v1/courses/{course.id}").json(),
        client.get(f"/v1/modules/{course.module['id']}/questions").json(),
        client.get(f"/v1/tests/{course.final_id}").json(),
        client.get(f"/v1/tests/{course.module['test_id']}").json(),
        client.get("/v1/proposals", params={"course_id": course.id}).json(),
    )


def call(client, method, url, body):
    if body is None:
        return client.request(method.upper(), url)
    return client.request(method.upper(), url, json=body)


# --- the owner -------------------------------------------------------------------------------


def test_cnt01_the_creator_owns_a_new_course(instructor):
    made = make_course(instructor)
    assert made["owner_id"] == made["created_by"] == ID["instructor1"]
    (summary,) = instructor.get("/v1/catalog/courses").json()
    assert summary["owner_id"] == ID["instructor1"]


def test_sec19_another_instructor_reads_the_course_and_changes_nothing(instructor, other, course):
    assert other.get(f"/v1/courses/{course.id}").status_code == 200
    before = snapshot(instructor, course)
    for method, url, body in changes(course):
        response = call(other, method, url, body)
        assert response.status_code == 403, (method, url, response.text)
        assert response.json()["code"] == "not_course_owner", (method, url)
    assert snapshot(instructor, course) == before


def test_sec19_a_content_owner_changes_a_question_of_any_course(owner, course):
    edited = owner.patch(f"/v1/questions/{course.draft['id']}", json={"text": TITLE})
    assert edited.status_code == 200, edited.text
    assert edited.json()["text"] == TITLE


def test_sec19_an_administrator_still_writes_the_final_test_of_any_course(login_as, course):
    changed = login_as("admin1").patch(f"/v1/tests/{course.final_id}", json={"max_attempts": 4})
    assert changed.status_code == 200, changed.text


def test_sec19_ownership_comes_after_visibility(other):
    unknown = "11111111-1111-4111-8111-111111111111"
    assert other.patch(f"/v1/courses/{unknown}", json={"title": TITLE}).status_code == 404


# --- transfer --------------------------------------------------------------------------------


def transfer(client, course_id, to):
    return client.put(f"/v1/courses/{course_id}/owner", json={"owner_id": to})


def test_prn11_the_owner_transfers_the_course_and_the_audit_log_records_it(
    instructor, other, course, core_engine
):
    moved = transfer(instructor, course.id, ID["instructor2"])
    assert moved.status_code == 200, moved.text
    assert moved.json()["owner_id"] == ID["instructor2"]
    assert moved.json()["created_by"] == ID["instructor1"]
    [entry] = audit_entries(core_engine, "course.owner_change", f"course/{course.id}")
    assert entry == {
        "actor": ID["instructor1"],
        "detail": {"previous_owner": ID["instructor1"], "owner": ID["instructor2"]},
    }
    # The new owner changes the course; the previous owner no longer does.
    assert other.patch(f"/v1/courses/{course.id}", json={"title": TITLE}).status_code == 200
    refused = instructor.patch(f"/v1/courses/{course.id}", json={"title": TITLE})
    assert refused.status_code == 403 and refused.json()["code"] == "not_course_owner"


def test_prn11_a_content_owner_transfers_any_course(owner, course, core_engine):
    assert transfer(owner, course.id, ID["instructor2"]).status_code == 200
    [entry] = audit_entries(core_engine, "course.owner_change", f"course/{course.id}")
    assert entry["actor"] == ID["owner1"]


def test_sec19_another_instructor_cannot_take_the_course(other, course, instructor):
    refused = transfer(other, course.id, ID["instructor2"])
    assert refused.status_code == 403 and refused.json()["code"] == "not_course_owner"
    assert instructor.get(f"/v1/courses/{course.id}").json()["owner_id"] == ID["instructor1"]


@pytest.mark.parametrize("who", ["learner1", "admin1"])
def test_sec19_other_roles_transfer_nothing(login_as, course, who):
    assert transfer(login_as(who), course.id, ID["instructor2"]).status_code == 403


@pytest.mark.parametrize("to", ["learner1", "owner1", "admin1", "nobody", "inactive"])
def test_sec19_the_new_owner_must_be_an_active_instructor(instructor, course, core_engine, to):
    target = ID.get(to, to)
    if to == "inactive":
        target = ID["instructor2"]
        with core_engine.begin() as conn:
            conn.execute(text("UPDATE core.users SET active = false WHERE id = :u"), {"u": target})
    try:
        assert transfer(instructor, course.id, target).status_code == 422
    finally:
        with core_engine.begin() as conn:
            conn.execute(text("UPDATE core.users SET active = true WHERE id = :u"), {"u": target})
    assert audit_entries(core_engine, "course.owner_change", f"course/{course.id}") == []


def test_prn11_naming_the_current_owner_changes_nothing(instructor, course, core_engine):
    assert transfer(instructor, course.id, ID["instructor1"]).status_code == 200
    assert audit_entries(core_engine, "course.owner_change", f"course/{course.id}") == []


# --- reading follows the owner (#246) --------------------------------------------------------


def test_sec19_reports_and_numbers_follow_the_owner(instructor, other, owner, course):
    filed = instructor.post("/v1/problem-reports", json=slide(course.module["id"]))
    assert filed.status_code == 201, filed.text
    stats = f"/v1/courses/{course.id}/question-stats"
    assert len(instructor.get("/v1/problem-reports").json()) == 1
    assert other.get("/v1/problem-reports").json() == []
    assert other.get(stats).status_code == 404

    assert transfer(owner, course.id, ID["instructor2"]).status_code == 200
    assert instructor.get("/v1/problem-reports").json() == []
    assert instructor.get(stats).status_code == 404
    assert len(other.get("/v1/problem-reports").json()) == 1
    assert other.get(stats).status_code == 200


# --- the migration ---------------------------------------------------------------------------


def test_cnt01_the_migration_makes_each_creator_the_owner(pg, core_engine):
    """A database of courses made before #305 upgrades, and each course's creator owns it."""
    url = pg.url_for("core_owner")
    config = alembic_config(url)
    made = {
        "00000000-0000-4000-8000-000000000501": ID["instructor1"],
        "00000000-0000-4000-8000-000000000502": "a-creator-with-no-user-row",
    }
    try:
        command.downgrade(config, REVISION_BEFORE_OWNERS)
        with psycopg.connect(url, autocommit=True) as conn:
            for course_id, creator in made.items():
                conn.execute(
                    "INSERT INTO core.learning_courses (id, title, safety_critical, created_by)"
                    ' VALUES (%s, \'{"lv": "a"}\', false, %s)',
                    (course_id, creator),
                )
        command.upgrade(config, "head")
        with psycopg.connect(url, autocommit=True) as conn:
            owners = dict(
                conn.execute(
                    "SELECT id::text, owner_id FROM core.learning_courses WHERE id::text = ANY(%s)",
                    (list(made),),
                ).fetchall()
            )
            nullable = conn.execute(
                "SELECT is_nullable FROM information_schema.columns"
                " WHERE table_schema = 'core' AND table_name = 'learning_courses'"
                " AND column_name = 'owner_id'"
            ).fetchone()[0]
    finally:
        command.upgrade(config, "head")
    assert owners == made
    assert nullable == "NO"
