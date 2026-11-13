"""CNT-01, CNT-02, CNT-03, SEC-19, PRN-07, PRN-09: courses, modules, and their publication."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.seed import ALPHA, BRAVO
from tests import courses_helpers
from tests.conftest import make_token
from tests.courses_helpers import (
    CURRENT_VERSION,
    DOC,
    ID,
    OLD_VERSION,
    OTHER_DOC,
    OTHER_VERSION,
    PAGES,
    add_module,
    approve_a_question,
    audit_entries,
    make_course,
    publish,
)

# Fixtures live in courses_helpers; naming them here lets pytest find them.
catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

NOT_A_COURSE = "11111111-1111-4111-8111-111111111111"
TITLE = {"lv": "a", "en": "a"}


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def ai(db_app):
    token = make_token("service:ai", "ai_service")
    return TestClient(db_app, headers={"Authorization": f"Bearer {token}"})


def propose(client, course_id):
    return client.post("/v1/proposals", json={"kind": "course_publication", "course_id": course_id})


def record_attempt(engine, learner_id, module_id):
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO core.learning_module_progress"
                " (learner_id, module_id, attempts, best_score_percent, last_score_percent)"
                " VALUES (:l, :m, 1, 50, 50)"
            ),
            {"l": learner_id, "m": module_id},
        )


# --- creating and editing (CNT-01) -----------------------------------------------------------


def test_cnt01_an_instructor_creates_a_draft_course(instructor):
    course = make_course(instructor, safety_critical=True)
    assert course["status"] == "draft"
    assert course["medical_review"] == "not_performed"
    assert course["group_ids"] == [ALPHA]
    assert course["created_by"] == ID["instructor1"]
    assert course["modules"] == [] and course["final_test_id"] is None


@pytest.mark.parametrize("who", ["owner1", "learner1", "admin1"])
def test_cnt01_only_instructors_create_courses(login_as, who):
    body = {"title": TITLE, "safety_critical": False, "group_ids": [ALPHA]}
    assert login_as(who).post("/v1/courses", json=body).status_code == 403


def test_prn07_the_ai_service_cannot_create_a_course(ai):
    body = {"title": TITLE, "safety_critical": False, "group_ids": [ALPHA]}
    assert ai.post("/v1/courses", json=body).status_code == 403


def test_cnt02_no_request_can_set_the_status(instructor):
    body = {"title": TITLE, "safety_critical": False, "group_ids": [ALPHA], "status": "published"}
    assert instructor.post("/v1/courses", json=body).status_code == 422
    course = make_course(instructor)
    patch = instructor.patch(f"/v1/courses/{course['id']}", json={"status": "published"})
    assert patch.status_code == 422


def test_sec19_a_course_goes_only_to_groups_the_instructor_leads(instructor):
    body = {"title": TITLE, "safety_critical": False, "group_ids": [BRAVO]}
    assert instructor.post("/v1/courses", json=body).status_code == 422
    body["group_ids"] = ["grp-nobody"]
    assert instructor.post("/v1/courses", json=body).status_code == 422


def test_cnt01_a_draft_course_takes_every_field(instructor):
    course = make_course(instructor)
    response = instructor.patch(
        f"/v1/courses/{course['id']}",
        json={"title": {"lv": "Jauns", "en": "New"}, "safety_critical": True},
    )
    assert response.status_code == 200
    assert response.json()["title"]["lv"] == "Jauns" and response.json()["safety_critical"] is True


def test_cnt01_a_published_course_takes_only_title_description_and_groups(instructor, owner):
    course = make_course(instructor)
    add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    url = f"/v1/courses/{course['id']}"
    ok = instructor.patch(url, json={"title": {"lv": "Labots", "en": "Fixed"}})
    assert ok.status_code == 200 and ok.json()["status"] == "published"
    changed = instructor.patch(url, json={"safety_critical": True})
    assert changed.status_code == 409 and changed.json()["code"] == "course_published"
    assert instructor.patch(url, json={"safety_critical": False}).status_code == 200


def test_cnt01_a_draft_without_attempts_can_be_deleted(instructor):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    assert instructor.delete(f"/v1/courses/{course['id']}").status_code == 204
    assert instructor.get(f"/v1/courses/{course['id']}").status_code == 404
    assert instructor.get(f"/v1/modules/{module['id']}").status_code == 404


def test_cnt01_a_published_course_cannot_be_deleted(instructor, owner):
    course = make_course(instructor)
    add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    response = instructor.delete(f"/v1/courses/{course['id']}")
    assert response.status_code == 409 and response.json()["code"] == "course_published"


def test_cnt01_a_course_with_an_attempt_cannot_be_deleted(instructor, core_engine):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    record_attempt(core_engine, ID["learner1"], module["id"])
    response = instructor.delete(f"/v1/courses/{course['id']}")
    assert response.status_code == 409 and response.json()["code"] == "has_attempts"
    response = instructor.delete(f"/v1/modules/{module['id']}")
    assert response.status_code == 409 and response.json()["code"] == "has_attempts"


# --- modules (CNT-01) ------------------------------------------------------------------------


def test_cnt01_a_module_links_a_document_and_takes_its_current_version(instructor, catalog):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    assert module["document_id"] == str(DOC) and module["version_id"] == str(CURRENT_VERSION)
    assert module["page_count"] == PAGES and module["position"] == 1 and module["test_id"]
    assert catalog.calls[-1][1:] == (DOC, None)


def test_cnt01_the_caller_token_goes_to_knowledge(instructor, catalog):
    add_module(instructor, make_course(instructor)["id"])
    assert catalog.calls[-1][0]  # the instructor's bearer token, not a service token


@pytest.mark.parametrize(
    "link",
    [
        {"document_id": str(uuid4())},
        {"document_id": str(DOC), "version_id": str(OLD_VERSION)},
        {"document_id": str(DOC), "version_id": str(OTHER_VERSION)},
    ],
    ids=["unknown document", "superseded version", "version of another document"],
)
def test_cnt01_a_bad_link_answers_422_unknown_document(instructor, link):
    course = make_course(instructor)
    response = instructor.post(f"/v1/courses/{course['id']}/modules", json={"title": TITLE, **link})
    assert response.status_code == 422 and response.json()["code"] == "unknown_document"


def test_cnt01_a_silent_knowledge_service_answers_409(instructor, catalog):
    course = make_course(instructor)
    catalog.unavailable = True
    body = {"title": TITLE, "document_id": str(DOC)}
    response = instructor.post(f"/v1/courses/{course['id']}/modules", json=body)
    assert response.status_code == 409 and response.json()["code"] == "knowledge_unavailable"


def test_cnt01_modules_keep_their_order_and_a_position_inserts(instructor):
    course = make_course(instructor)
    first = add_module(instructor, course["id"])
    second = add_module(instructor, course["id"])
    inserted = add_module(instructor, course["id"], position=1)
    body = instructor.get(f"/v1/courses/{course['id']}").json()
    assert [m["id"] for m in body["modules"]] == [inserted["id"], first["id"], second["id"]]
    assert [m["position"] for m in body["modules"]] == [1, 2, 3]


def test_cnt01_the_order_is_set_with_every_module_exactly_once(instructor):
    course = make_course(instructor)
    a, b = add_module(instructor, course["id"]), add_module(instructor, course["id"])
    url = f"/v1/courses/{course['id']}/modules/order"
    reordered = instructor.put(url, json={"module_ids": [b["id"], a["id"]]})
    assert [m["id"] for m in reordered.json()] == [b["id"], a["id"]]
    assert instructor.put(url, json={"module_ids": [a["id"]]}).status_code == 422
    assert instructor.put(url, json={"module_ids": [a["id"], a["id"]]}).status_code == 422
    unknown = {"module_ids": [a["id"], b["id"], str(uuid4())]}
    assert instructor.put(url, json=unknown).status_code == 422


def test_cnt01_a_module_is_renamed_relinked_and_moved(instructor):
    course = make_course(instructor)
    a, b = add_module(instructor, course["id"]), add_module(instructor, course["id"])
    renamed = instructor.patch(
        f"/v1/modules/{b['id']}",
        json={"title": {"lv": "Jauns", "en": "New"}, "document_id": str(OTHER_DOC), "position": 1},
    )
    assert renamed.status_code == 200
    body = renamed.json()
    assert body["document_id"] == str(OTHER_DOC) and body["version_id"] == str(OTHER_VERSION)
    assert body["page_count"] == 5 and body["position"] == 1
    assert instructor.get(f"/v1/modules/{a['id']}").json()["position"] == 2


def test_cnt01_a_removed_module_closes_the_gap(instructor):
    course = make_course(instructor)
    a, b, c = (add_module(instructor, course["id"]) for _ in range(3))
    assert instructor.delete(f"/v1/modules/{b['id']}").status_code == 204
    modules = instructor.get(f"/v1/courses/{course['id']}").json()["modules"]
    assert [(m["id"], m["position"]) for m in modules] == [(a["id"], 1), (c["id"], 2)]


def test_cnt01_a_published_course_refuses_every_change_to_its_modules(instructor, owner):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    order = {"module_ids": [module["id"]]}
    calls = [
        instructor.post(
            f"/v1/courses/{course['id']}/modules", json={"title": TITLE, "document_id": str(DOC)}
        ),
        instructor.put(f"/v1/courses/{course['id']}/modules/order", json=order),
        instructor.patch(f"/v1/modules/{module['id']}", json={"title": TITLE}),
        instructor.delete(f"/v1/modules/{module['id']}"),
    ]
    assert [(r.status_code, r.json()["code"]) for r in calls] == [(409, "course_published")] * 4


# --- who sees what (CNT-03, SEC-19, PRN-09) ---------------------------------------------------


def test_cnt03_a_learner_sees_a_course_only_once_it_is_published(instructor, owner, login_as):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    learner = login_as("learner1")
    assert learner.get("/v1/catalog/courses").json() == []
    assert learner.get(f"/v1/courses/{course['id']}").status_code == 404
    assert learner.get(f"/v1/modules/{module['id']}").status_code == 404
    publish(instructor, owner, course["id"])
    listed = learner.get("/v1/catalog/courses").json()
    assert [c["id"] for c in listed] == [course["id"]] and listed[0]["module_count"] == 1
    assert learner.get(f"/v1/courses/{course['id']}").json()["status"] == "published"
    assert learner.get(f"/v1/modules/{module['id']}").status_code == 200


def test_sec19_a_learner_of_another_group_sees_nothing(instructor, owner, login_as):
    course = make_course(instructor)
    add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    outsider = login_as("learner3")  # Bravo only
    assert outsider.get("/v1/catalog/courses").json() == []
    hidden = outsider.get(f"/v1/courses/{course['id']}")
    missing = outsider.get(f"/v1/courses/{NOT_A_COURSE}")
    assert hidden.status_code == missing.status_code == 404 and hidden.json() == missing.json()
    assert login_as("learner4").get(f"/v1/courses/{course['id']}").status_code == 200  # in Alpha


def test_cnt03_unpublishing_hides_the_course_again(instructor, owner, login_as):
    course = make_course(instructor)
    add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    assert owner.post(f"/v1/courses/{course['id']}/unpublish").status_code == 200
    assert login_as("learner1").get(f"/v1/courses/{course['id']}").status_code == 404


def test_cnt03_staff_read_every_course_draft_or_published(instructor, owner, login_as):
    course = make_course(instructor)
    for who in (instructor, owner, login_as("admin1"), login_as("instructor2")):
        assert [c["id"] for c in who.get("/v1/catalog/courses").json()] == [course["id"]]
        assert who.get(f"/v1/courses/{course['id']}").status_code == 200


def test_cnt03_the_catalog_is_ordered_by_title(instructor):
    make_course(instructor, title={"lv": "Bb", "en": "b"})
    make_course(instructor, title={"lv": "Aa", "en": "a"})
    titles = [c["title"]["lv"] for c in instructor.get("/v1/catalog/courses").json()]
    assert titles == ["Aa", "Bb"]


def test_prn09_an_administrator_reads_courses_and_writes_none(login_as, instructor):
    admin = login_as("admin1")
    course = make_course(instructor)
    url = f"/v1/courses/{course['id']}"
    assert admin.patch(url, json={"safety_critical": True}).status_code == 403
    assert admin.delete(url).status_code == 403
    assert admin.post(f"{url}/modules", json={}).status_code == 403


def test_cnt03_a_malformed_id_is_a_plain_404(instructor):
    assert instructor.get("/v1/courses/not-a-uuid").status_code == 404
    assert instructor.get("/v1/modules/not-a-uuid").status_code == 404


# --- publication through proposals (CNT-02, PRN-07) ------------------------------------------


def test_cnt02_a_course_without_modules_cannot_be_proposed(instructor):
    course = make_course(instructor)
    assert propose(instructor, course["id"]).status_code == 422


def test_cnt02_publication_waits_for_the_content_owner(instructor, core_engine, owner):
    course = make_course(instructor)
    approve_a_question(instructor, owner, add_module(instructor, course["id"]))
    proposal = propose(instructor, course["id"])
    assert proposal.status_code == 201
    body = proposal.json()
    assert body["kind"] == "course_publication" and body["status"] == "draft"
    assert body["origin"] == "human" and body["proposed_by"] == ID["instructor1"]
    assert body["target_id"] == body["course_id"] == course["id"]
    assert instructor.get(f"/v1/courses/{course['id']}").json()["status"] == "draft"
    assert audit_entries(core_engine, "course.publish", f"course/{course['id']}") == []


@pytest.mark.parametrize("who", ["instructor1", "learner1", "admin1"])
def test_cnt02_only_the_content_owner_decides(instructor, login_as, who, owner):
    course = make_course(instructor)
    approve_a_question(instructor, owner, add_module(instructor, course["id"]))
    proposal_id = propose(instructor, course["id"]).json()["id"]
    other = login_as(who)
    assert other.post(f"/v1/proposals/{proposal_id}/approve").status_code == 403
    assert other.post(f"/v1/proposals/{proposal_id}/reject").status_code == 403


def test_prn07_the_ai_service_cannot_propose_a_publication_or_decide(instructor, ai, owner):
    course = make_course(instructor)
    approve_a_question(instructor, owner, add_module(instructor, course["id"]))
    assert propose(ai, course["id"]).status_code == 403
    proposal_id = propose(instructor, course["id"]).json()["id"]
    assert ai.post(f"/v1/proposals/{proposal_id}/approve").status_code == 403
    assert ai.get("/v1/proposals").status_code == 403


def test_cnt02_approval_publishes_and_writes_an_audit_event(instructor, owner, core_engine):
    course = make_course(instructor)
    approve_a_question(instructor, owner, add_module(instructor, course["id"]))
    proposal_id = propose(instructor, course["id"]).json()["id"]
    response = owner.post(f"/v1/proposals/{proposal_id}/approve", json={"note": "ok"})
    assert response.status_code == 200
    assert response.json()["status"] == "approved" and response.json()["decided_by"] == ID["owner1"]
    published = instructor.get(f"/v1/courses/{course['id']}").json()
    assert published["status"] == "published" and published["published_by"] == ID["owner1"]
    assert published["published_at"]
    events = audit_entries(core_engine, "course.publish", f"course/{course['id']}")
    assert events == [{"actor": ID["owner1"], "detail": {"proposal": proposal_id}}]


def test_cnt02_a_decided_proposal_cannot_be_decided_again(instructor, owner):
    course = make_course(instructor)
    approve_a_question(instructor, owner, add_module(instructor, course["id"]))
    proposal_id = propose(instructor, course["id"]).json()["id"]
    assert owner.post(f"/v1/proposals/{proposal_id}/approve").status_code == 200
    for action in ("approve", "reject"):
        again = owner.post(f"/v1/proposals/{proposal_id}/{action}")
        assert again.status_code == 409 and again.json()["code"] == "not_draft"


def test_cnt02_rejection_keeps_the_course_a_draft_and_is_audited(instructor, owner, core_engine):
    course = make_course(instructor)
    approve_a_question(instructor, owner, add_module(instructor, course["id"]))
    proposal_id = propose(instructor, course["id"]).json()["id"]
    response = owner.post(f"/v1/proposals/{proposal_id}/reject", json={"note": "not yet"})
    assert response.status_code == 200 and response.json()["status"] == "rejected"
    assert instructor.get(f"/v1/courses/{course['id']}").json()["status"] == "draft"
    assert len(audit_entries(core_engine, "proposal.reject", f"proposal/{proposal_id}")) == 1
    assert propose(instructor, course["id"]).status_code == 201  # may ask again


def test_cnt02_a_second_open_request_answers_409(instructor, owner):
    course = make_course(instructor)
    approve_a_question(instructor, owner, add_module(instructor, course["id"]))
    assert propose(instructor, course["id"]).status_code == 201
    again = propose(instructor, course["id"])
    assert again.status_code == 409 and again.json()["code"] == "already_proposed"


def test_cnt02_a_published_course_is_not_proposed_again(instructor, owner):
    course = make_course(instructor)
    add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    again = propose(instructor, course["id"])
    assert again.status_code == 409 and again.json()["code"] == "course_published"


def test_cnt02_a_course_that_lost_its_modules_cannot_be_approved(instructor, owner):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    approve_a_question(instructor, owner, module)
    proposal_id = propose(instructor, course["id"]).json()["id"]
    assert instructor.delete(f"/v1/modules/{module['id']}").status_code == 204
    assert owner.post(f"/v1/proposals/{proposal_id}/approve").status_code == 422
    assert instructor.get(f"/v1/courses/{course['id']}").json()["status"] == "draft"


def test_cnt02_the_owner_lists_open_proposals_newest_first(instructor, owner):
    first, second = make_course(instructor), make_course(instructor)
    for course in (first, second):
        approve_a_question(instructor, owner, add_module(instructor, course["id"]))
        propose(instructor, course["id"])
    listed = owner.get("/v1/proposals").json()
    assert [p["course_id"] for p in listed] == [second["id"], first["id"]]
    by_course = owner.get("/v1/proposals", params={"course_id": first["id"]}).json()
    assert [p["course_id"] for p in by_course] == [first["id"]]
    assert (
        owner.get(
            "/v1/proposals", params={"status": "approved", "kind": "course_publication"}
        ).json()
        == []
    )
    assert owner.get("/v1/proposals", params={"kind": "question"}).json() == []


def test_cnt02_unpublish_is_the_owners_and_is_audited(instructor, owner, core_engine):
    course = make_course(instructor)
    add_module(instructor, course["id"])
    url = f"/v1/courses/{course['id']}/unpublish"
    draft = owner.post(url)
    assert draft.status_code == 409 and draft.json()["code"] == "not_published"
    publish(instructor, owner, course["id"])
    assert instructor.post(url).status_code == 403
    response = owner.post(url)
    assert response.status_code == 200 and response.json()["status"] == "draft"
    assert response.json()["published_at"] is None
    events = audit_entries(core_engine, "course.unpublish", f"course/{course['id']}")
    assert [e["actor"] for e in events] == [ID["owner1"]]
    # the course is a draft again: it can be edited and published anew
    assert (
        instructor.patch(f"/v1/courses/{course['id']}", json={"safety_critical": True}).status_code
        == 200
    )


def test_prn07_a_question_proposal_is_for_the_ai_service_and_waits_for_its_ticket(instructor, ai):
    body = {"kind": "question", "module_id": str(uuid4()), "question": {}, "generation": {}}
    assert instructor.post("/v1/proposals", json=body).status_code == 403
    assert ai.post("/v1/proposals", json=body).status_code == 501


def test_cnt01_a_module_states_its_learning_outcomes(instructor):
    course = make_course(instructor)
    plain = add_module(instructor, course["id"])
    assert plain["outcomes"] is None  # nobody stated any
    stated = add_module(instructor, course["id"], outcomes="  Nosauc sarga pienākumus.  ")
    assert stated["outcomes"] == "Nosauc sarga pienākumus."  # trimmed
    assert instructor.get(f"/v1/modules/{stated['id']}").json()["outcomes"] == stated["outcomes"]
    too_long = instructor.post(
        f"/v1/courses/{course['id']}/modules",
        json={"title": {"lv": "M", "en": "M"}, "document_id": str(DOC), "outcomes": "a" * 601},
    )
    assert too_long.status_code == 422


def test_cnt01_a_patch_sets_and_clears_the_outcomes(instructor):
    module = add_module(instructor, make_course(instructor)["id"])
    changed = instructor.patch(f"/v1/modules/{module['id']}", json={"outcomes": "Paskaidro."})
    assert changed.status_code == 200 and changed.json()["outcomes"] == "Paskaidro."
    assert changed.json()["title"] == module["title"]  # nothing else moves
    for empty in (None, "   "):
        instructor.patch(f"/v1/modules/{module['id']}", json={"outcomes": "Paskaidro."})
        cleared = instructor.patch(f"/v1/modules/{module['id']}", json={"outcomes": empty})
        assert cleared.status_code == 200 and cleared.json()["outcomes"] is None
