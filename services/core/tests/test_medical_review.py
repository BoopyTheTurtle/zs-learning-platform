"""ADR-0011, CNT-03, PRN-07: in a safety-critical course an AI-drafted question needs a content
owner's approval and a medical reviewer's before it reaches learners (#244)."""

import pytest
from fastapi.testclient import TestClient

from app.gateway_client import get_gateway
from tests import courses_helpers
from tests import test_module_summary as summary_tests
from tests import test_question_drafting as drafting_tests
from tests.conftest import PASSWORD
from tests.courses_helpers import ID, audit_entries
from tests.questions_helpers import add_module, make_course, question_body, write_question

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
deck_source = drafting_tests.deck_source
gateway = drafting_tests.gateway
draft = drafting_tests.draft

LEARNER_4 = "zs-p6v5j8f3"
ACCESS = f"/v1/admin/users/{LEARNER_4}/access"
LEARNER_ACCESS = {"roles": ["learner"], "clearance": "internal"}


@pytest.fixture(autouse=True)
def ai_on(login_as, catalog):
    """Other test files leave the AI switch off in the shared database."""
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200


@pytest.fixture
def instructor(login_as):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def medic(login_as):
    return login_as("medic1")


@pytest.fixture
def course(instructor):
    return make_course(instructor, safety_critical=True)


@pytest.fixture
def module(instructor, course):
    return add_module(instructor, course["id"])


@pytest.fixture
def proposal(instructor, module, deck_source, gateway):
    """One AI-drafted question of the safety-critical course, waiting for both approvals."""
    response = draft(instructor, module)
    assert response.status_code == 201, response.text
    return response.json()["proposals"][0]


def approve(client, proposal):
    return client.post(f"/v1/proposals/{proposal['id']}/approve")


def medical(client, proposal):
    return client.post(f"/v1/proposals/{proposal['id']}/medical-approval")


def question_of(client, proposal):
    return client.get(f"/v1/questions/{proposal['target_id']}").json()


def course_of(client, course):
    return client.get(f"/v1/courses/{course['id']}").json()


def code(response):
    return (response.status_code, response.json().get("code"))


# --- two approvals ---------------------------------------------------------------------------


def test_adr0011_an_ai_draft_in_a_safety_critical_course_asks_for_a_medical_review(proposal):
    review = proposal["medical_review"]
    assert review == {
        "required": True,
        "state": "pending",
        "approved_by": None,
        "approved_at": None,
        "question_version": None,
    }


def test_adr0011_the_owners_approval_alone_keeps_the_question_a_draft(owner, proposal):
    response = approve(owner, proposal)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["medical_review"]["state"]) == ("draft", "pending")
    assert body["decided_by"] == ID["owner1"] and body["decided_at"] is not None
    assert question_of(owner, proposal)["status"] == "draft"


def test_adr0011_the_medical_approval_after_the_owners_publishes_the_question(
    owner, medic, proposal
):
    approve(owner, proposal)
    response = medical(medic, proposal)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved"
    review = body["medical_review"]
    assert (review["state"], review["approved_by"], review["question_version"]) == (
        "approved",
        ID["medic1"],
        1,
    )
    question = question_of(owner, proposal)
    assert (question["status"], question["approved_by"]) == ("approved", ID["owner1"])


def test_adr0011_the_medical_approval_may_come_first(owner, medic, proposal):
    first = medical(medic, proposal)
    assert first.status_code == 200, first.text
    assert (first.json()["status"], first.json()["medical_review"]["state"]) == (
        "draft",
        "approved",
    )
    assert question_of(owner, proposal)["status"] == "draft"
    second = approve(owner, proposal)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "approved"
    assert question_of(owner, proposal)["status"] == "approved"


def test_cnt03_nothing_reaches_learners_before_both_approvals(owner, medic, module, proposal):
    def approved_ids():
        url = f"/v1/modules/{module['id']}/questions"
        return {q["id"] for q in owner.get(url, params={"status": "approved"}).json()}

    approve(owner, proposal)
    assert proposal["target_id"] not in approved_ids()
    medical(medic, proposal)
    assert proposal["target_id"] in approved_ids()


def test_cnt03_both_approvals_are_audited(owner, medic, proposal, core_engine):
    approve(owner, proposal)
    medical(medic, proposal)
    target = f"question/{proposal['target_id']}"
    (owners,) = audit_entries(core_engine, "question.approve", target)
    assert owners["actor"] == ID["owner1"] and owners["detail"]["version"] == 1
    (medics,) = audit_entries(core_engine, "question.medical_approve", target)
    assert medics["actor"] == ID["medic1"]
    assert medics["detail"]["version"] == 1 and medics["detail"]["reviewer"] == ID["medic1"]
    assert medics["detail"]["question_id"] == proposal["target_id"]


# --- the course's medical_review field -------------------------------------------------------


def test_adr0011_the_course_records_the_review_once_every_ai_question_holds_one(
    instructor, owner, medic, course, proposal
):
    assert course_of(instructor, course)["medical_review"] == "not_performed"
    approve(owner, proposal)
    assert course_of(instructor, course)["medical_review"] == "not_performed"
    medical(medic, proposal)
    assert course_of(instructor, course)["medical_review"] == "approved"


def test_adr0011_a_course_without_an_approved_ai_question_reads_not_performed(
    instructor, owner, course, module
):
    courses_helpers.approve_a_question(instructor, owner, module)
    assert course_of(instructor, course)["medical_review"] == "not_performed"


# --- today's rule elsewhere ------------------------------------------------------------------


def test_cnt03_a_hand_written_question_follows_todays_rule(instructor, owner, medic, module):
    question = write_question(instructor, module, question_body(module))
    queued = owner.get("/v1/proposals", params={"module_id": module["id"]}).json()
    (mine,) = [p for p in queued if p["id"] == question["proposal_id"]]
    assert mine["medical_review"]["required"] is False
    assert mine["medical_review"]["state"] == "not_required"
    refused = medical(medic, mine)
    assert code(refused) == (409, "medical_review_not_required")
    approved = approve(owner, mine)
    assert approved.status_code == 200 and approved.json()["status"] == "approved"


def test_adr0011_an_ai_draft_in_a_course_that_is_not_safety_critical_needs_one_approval(
    instructor, owner, medic, deck_source, gateway
):
    module = add_module(instructor, make_course(instructor)["id"])
    proposal = draft(instructor, module).json()["proposals"][0]
    assert proposal["medical_review"]["required"] is False
    assert code(medical(medic, proposal)) == (409, "medical_review_not_required")
    assert approve(owner, proposal).json()["status"] == "approved"


def test_adr0011_a_summary_needs_no_medical_review_because_it_is_quotes_only(
    db_app, instructor, medic, module, deck_source
):
    """A safety-critical summary carries the source's own words and no model sentence (#243)."""
    gateway = drafting_tests.FakeGateway(
        summary_tests.answer([{"page": 1, "quote": drafting_tests.SENTENCES[1][0]}])
    )
    db_app.dependency_overrides[get_gateway] = lambda: gateway
    body = instructor.post(f"/v1/modules/{module['id']}/summary-drafts")
    assert body.status_code == 201, body.text
    proposal = body.json()["proposal"]
    assert proposal["medical_review"]["required"] is False
    assert code(medical(medic, proposal)) == (409, "medical_review_not_required")


# --- two different people, each once ---------------------------------------------------------


def test_prn07_one_person_cannot_give_both_approvals(client_as, owner, medic, proposal):
    both = client_as(ID["owner1"], "content_owner", "medical_reviewer")
    assert approve(both, proposal).status_code == 200
    assert code(medical(both, proposal)) == (409, "same_approver")
    other = client_as(ID["medic1"], "content_owner", "medical_reviewer")
    assert medical(other, proposal).status_code == 200
    assert code(approve(other, proposal)) == (409, "not_draft")


def test_prn07_the_medical_reviewer_cannot_also_approve_as_owner(client_as, medic, proposal):
    assert medical(medic, proposal).status_code == 200
    both = client_as(ID["medic1"], "content_owner", "medical_reviewer")
    assert code(approve(both, proposal)) == (409, "same_approver")


def test_prn07_a_second_owner_approval_answers_already_approved(owner, proposal):
    assert approve(owner, proposal).status_code == 200
    assert code(approve(owner, proposal)) == (409, "already_approved")


def test_prn07_a_second_medical_approval_answers_already_approved(medic, proposal):
    assert medical(medic, proposal).status_code == 200
    assert code(medical(medic, proposal)) == (409, "already_approved")


@pytest.mark.parametrize("who", ["owner1", "instructor1", "admin1", "learner1"])
def test_prn07_only_a_medical_reviewer_gives_the_medical_approval(login_as, proposal, who):
    assert medical(login_as(who), proposal).status_code == 403


def test_prn07_the_ai_service_cannot_give_the_medical_approval(client_as, proposal):
    ai = client_as("service:drafter", "ai_service")
    assert medical(ai, proposal).status_code == 403


def test_prn07_a_medical_reviewer_cannot_approve_as_a_content_owner(medic, proposal):
    assert approve(medic, proposal).status_code == 403


def test_prn07_a_proposal_that_does_not_exist_answers_404(medic):
    missing = {"id": "00000000-0000-0000-0000-000000000000"}
    assert medical(medic, missing).status_code == 404


# --- an edit clears both ---------------------------------------------------------------------


def test_adr0011_an_edit_clears_both_approvals(instructor, owner, medic, proposal):
    approve(owner, proposal)
    edited = instructor.patch(
        f"/v1/questions/{proposal['target_id']}", json={"explanation": {"lv": "Jauns."}}
    )
    assert edited.status_code == 200, edited.text
    queued = owner.get("/v1/proposals", params={"kind": "question"}).json()
    (now,) = [p for p in queued if p["id"] == proposal["id"]]
    assert now["decided_by"] is None and now["medical_review"]["state"] == "pending"
    # The owner's earlier approval no longer counts: the reviewer's alone publishes nothing.
    after = medical(medic, now)
    assert after.status_code == 200 and after.json()["status"] == "draft"
    assert question_of(owner, proposal)["status"] == "draft"


def test_adr0011_an_edit_after_the_medical_approval_clears_it(instructor, owner, medic, proposal):
    medical(medic, proposal)
    instructor.patch(
        f"/v1/questions/{proposal['target_id']}", json={"explanation": {"lv": "Jauns."}}
    )
    body = approve(owner, proposal).json()
    assert (body["status"], body["medical_review"]["state"]) == ("draft", "pending")


# --- rejection -------------------------------------------------------------------------------


def test_adr0011_a_medical_reviewer_rejects_and_the_approvals_go(
    owner, medic, proposal, core_engine
):
    approve(owner, proposal)
    rejected = medic.post(f"/v1/proposals/{proposal['id']}/reject", json={"note": "Nepareizi."})
    assert rejected.status_code == 200, rejected.text
    body = rejected.json()
    assert body["status"] == "rejected" and body["decided_by"] == ID["medic1"]
    assert body["medical_review"]["approved_by"] is None
    assert question_of(owner, proposal)["status"] == "draft"
    assert code(medical(medic, proposal)) == (409, "not_draft")
    (event,) = audit_entries(core_engine, "proposal.reject", f"proposal/{proposal['id']}")
    assert event["actor"] == ID["medic1"]


def test_prn07_a_medical_reviewer_cannot_reject_what_needs_no_medical_review(
    instructor, medic, module
):
    question = write_question(instructor, module, question_body(module))
    rejected = medic.post(f"/v1/proposals/{question['proposal_id']}/reject")
    assert rejected.status_code == 403


# --- the reviewer's queue --------------------------------------------------------------------


def test_prn07_a_medical_reviewer_lists_only_what_needs_a_medical_review(
    instructor, owner, medic, module, proposal
):
    write_question(instructor, module, question_body(module))
    mine = medic.get("/v1/proposals").json()
    assert mine and all(p["medical_review"]["required"] for p in mine)
    assert proposal["id"] in {p["id"] for p in mine}
    medical(medic, proposal)
    pending = medic.get("/v1/proposals", params={"medical_review": "pending"}).json()
    assert proposal["id"] not in {p["id"] for p in pending}
    given = owner.get("/v1/proposals", params={"medical_review": "approved"}).json()
    assert [p["id"] for p in given] == [proposal["id"]]


def test_prn07_a_medical_reviewer_reads_no_course_and_no_learner_data(medic, course):
    assert medic.get(f"/v1/courses/{course['id']}").status_code in (403, 404)
    assert medic.get("/v1/me/recommendations").status_code == 403


# --- a question approved before the rule -----------------------------------------------------


def test_adr0011_a_question_approved_alone_before_the_rule_takes_the_medical_approval(
    instructor, owner, medic, deck_source, gateway
):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    proposal = draft(instructor, module).json()["proposals"][0]
    assert approve(owner, proposal).json()["status"] == "approved"
    turned = instructor.patch(f"/v1/courses/{course['id']}", json={"safety_critical": True})
    assert turned.status_code == 200
    assert course_of(instructor, course)["medical_review"] == "not_performed"
    response = medical(medic, proposal)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"
    assert response.json()["medical_review"]["state"] == "approved"
    assert question_of(owner, proposal)["status"] == "approved"
    assert course_of(instructor, course)["medical_review"] == "approved"


# --- the mark is a role an administrator grants ----------------------------------------------


@pytest.fixture
def admin(login_as):
    client = login_as("admin1")
    yield client
    client.put(ACCESS, json=LEARNER_ACCESS)


def test_prn07_granting_the_mark_is_an_audited_role_change(db_app, admin, core_engine):
    old = TestClient(db_app).post(
        "/v1/auth/login", json={"username": "learner4", "password": PASSWORD}
    )
    token = old.json()["access_token"]
    granted = admin.put(ACCESS, json={"roles": ["medical_reviewer"], "clearance": "internal"})
    assert granted.status_code == 200, granted.text
    assert granted.json()["roles"] == ["medical_reviewer"]
    stale = TestClient(db_app).get("/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert stale.status_code == 401 and stale.json()["code"] == "token_stale"
    events = audit_entries(core_engine, "user.access", LEARNER_4)
    assert events[-1]["detail"]["new_roles"] == ["medical_reviewer"]
    revoked = admin.put(ACCESS, json=LEARNER_ACCESS)
    assert revoked.status_code == 200
    events = audit_entries(core_engine, "user.access", LEARNER_4)
    assert events[-1]["detail"]["old_roles"] == ["medical_reviewer"]
