"""CNT-02, CNT-03, CNT-05, PRN-07, SEC-19: questions, their approval, edit, and withdrawal."""

import pytest

from tests import courses_helpers
from tests.courses_helpers import ID, audit_entries
from tests.questions_helpers import (
    add_module,
    approve,
    free_text_body,
    make_course,
    multi_body,
    question_body,
    write_question,
)

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def module(instructor):
    return add_module(instructor, make_course(instructor)["id"])


def test_cnt03_a_written_question_starts_as_a_draft_with_an_open_proposal(
    instructor, owner, module, core_engine
):
    question = write_question(instructor, module, question_body(module))
    assert (question["status"], question["version"], question["origin"]) == ("draft", 1, "human")
    assert question["created_by"] == ID["instructor1"] and question["approved_by"] is None
    assert {o["id"] for o in question["options"]} == {"a", "b", "c"}
    proposals = owner.get("/v1/proposals", params={"kind": "question"}).json()
    assert [p["id"] for p in proposals] == [question["proposal_id"]]
    assert proposals[0]["target_id"] == question["id"]
    assert proposals[0]["question"]["id"] == question["id"]


def test_cnt03_the_server_assigns_missing_option_ids(instructor, module):
    body = question_body(module)
    for option in body["options"]:
        del option["id"]
    ids = [o["id"] for o in write_question(instructor, module, body)["options"]]
    assert len(set(ids)) == 3 and all(ids)


@pytest.mark.parametrize("field", ["status", "version", "origin", "approved_by", "proposal_id"])
def test_prn07_no_write_schema_can_set_the_status(instructor, module, field):
    value = "approved" if field == "status" else 5 if field == "version" else "ai"
    body = question_body(module, **{field: value})
    assert instructor.post(f"/v1/modules/{module['id']}/questions", json=body).status_code == 422
    question = write_question(instructor, module, question_body(module))
    assert (
        instructor.patch(f"/v1/questions/{question['id']}", json={field: value}).status_code == 422
    )
    assert instructor.get(f"/v1/questions/{question['id']}").json()["status"] == "draft"


@pytest.mark.parametrize(
    "who, status",
    [("learner1", 403), ("admin1", 403), ("owner1", 201), ("instructor1", 201)],
)
def test_prn07_who_may_write_questions(login_as, module, who, status):
    response = login_as(who).post(
        f"/v1/modules/{module['id']}/questions", json=question_body(module)
    )
    assert response.status_code == status


def test_prn07_the_ai_service_does_not_use_the_human_route(client_as, module):
    ai = client_as("service:drafter", "ai_service")
    response = ai.post(f"/v1/modules/{module['id']}/questions", json=question_body(module))
    assert response.status_code == 403
    assert ai.get(f"/v1/modules/{module['id']}/questions").status_code == 403


@pytest.mark.parametrize("who", ["learner1", "admin1"])
def test_cnt03_learners_and_admins_do_not_read_the_question_bank(login_as, instructor, module, who):
    question = write_question(instructor, module, question_body(module))
    client = login_as(who)
    assert client.get(f"/v1/modules/{module['id']}/questions").status_code == 403
    assert client.get(f"/v1/questions/{question['id']}").status_code == 403


def test_cnt03_the_source_must_name_the_modules_document_and_an_existing_page(instructor, module):
    def post(**source):
        body = question_body(module)
        body["source"] = {**body["source"], **source}
        return instructor.post(f"/v1/modules/{module['id']}/questions", json=body).status_code

    assert post(page=3) == 201
    assert post(page=4) == 422  # the document has three slides
    assert post(document_id=str(courses_helpers.OTHER_DOC)) == 422
    assert post(version_id=str(courses_helpers.OLD_VERSION)) == 422


@pytest.mark.parametrize(
    "mutate",
    [
        lambda b: b.update(options=b["options"][:1]),  # one option
        lambda b: [o.update(correct=True) for o in b["options"]],  # single with three correct
        lambda b: [o.update(correct=False) for o in b["options"]],  # single with none correct
        lambda b: b.update(expected_points=[{"lv": "x"}]),  # choice with expected points
        lambda b: b["options"][1].update(id="a"),  # duplicate option id
        lambda b: b.update(text={"lv": "", "en": "x"}),  # empty Latvian text
        lambda b: b.update(type="nonsense"),
    ],
)
def test_cnt03_a_question_that_breaks_its_type_rules_is_refused(instructor, module, mutate):
    body = question_body(module)
    mutate(body)
    assert instructor.post(f"/v1/modules/{module['id']}/questions", json=body).status_code == 422


def test_cnt03_multi_and_free_text_rules(instructor, module):
    def post(body):
        return instructor.post(f"/v1/modules/{module['id']}/questions", json=body).status_code

    none_correct = multi_body(module)
    for option in none_correct["options"]:
        option["correct"] = False
    assert post(multi_body(module)) == 201
    assert post(none_correct) == 422
    assert post(free_text_body(module)) == 201
    no_points = free_text_body(module)
    del no_points["expected_points"]
    assert post(no_points) == 422
    assert post({**free_text_body(module), "options": question_body(module)["options"]}) == 422


def test_cnt02_only_a_content_owner_approves_a_question(instructor, owner, module, core_engine):
    question = write_question(instructor, module, question_body(module))
    proposal = question["proposal_id"]
    assert instructor.post(f"/v1/proposals/{proposal}/approve").status_code == 403

    approved = owner.post(f"/v1/proposals/{proposal}/approve", json={"note": "ok"})
    assert approved.status_code == 200
    assert (approved.json()["status"], approved.json()["decided_by"]) == (
        "approved",
        ID["owner1"],
    )
    stored = owner.get(f"/v1/questions/{question['id']}").json()
    assert (stored["status"], stored["version"], stored["approved_by"]) == (
        "approved",
        1,
        ID["owner1"],
    )
    assert stored["proposal_id"] is None and stored["approved_at"]
    [event] = audit_entries(core_engine, "question.approve", f"question/{question['id']}")
    assert event["actor"] == ID["owner1"]
    assert event["detail"]["version"] == 1 and event["detail"]["approver"] == ID["owner1"]
    assert owner.post(f"/v1/proposals/{proposal}/approve").status_code == 409


def test_cnt02_rejecting_leaves_the_question_a_draft(instructor, owner, module, core_engine):
    question = write_question(instructor, module, question_body(module))
    assert instructor.post(f"/v1/proposals/{question['proposal_id']}/reject").status_code == 403
    rejected = owner.post(f"/v1/proposals/{question['proposal_id']}/reject", json={"note": "no"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    stored = owner.get(f"/v1/questions/{question['id']}").json()
    assert (stored["status"], stored["proposal_id"]) == ("draft", None)
    assert audit_entries(core_engine, "proposal.reject", f"proposal/{question['proposal_id']}")
    # Editing the rejected draft sends it to the owner again.
    edited = instructor.patch(f"/v1/questions/{question['id']}", json={"critical": True})
    assert edited.json()["proposal_id"] not in (None, question["proposal_id"])


def test_cnt03_the_proposal_queue_lists_questions_by_status(instructor, owner, module):
    first = write_question(instructor, module, question_body(module))
    second = write_question(instructor, module, question_body(module))
    approve(owner, first)
    queue = owner.get("/v1/proposals", params={"kind": "question"}).json()
    assert [p["target_id"] for p in queue] == [second["id"]]
    done = owner.get("/v1/proposals", params={"kind": "question", "status": "approved"}).json()
    assert [p["question"]["status"] for p in done] == ["approved"]
    assert (
        owner.get(f"/v1/modules/{module['id']}/questions", params={"status": "draft"}).json()[0][
            "id"
        ]
        == second["id"]
    )


def test_cnt05_editing_an_approved_question_returns_it_to_draft_at_the_next_version(
    instructor, owner, module
):
    question = approve(owner, write_question(instructor, module, question_body(module)))
    edited = instructor.patch(
        f"/v1/questions/{question['id']}", json={"explanation": {"lv": "Jauns.", "en": ""}}
    )
    assert edited.status_code == 200
    body = edited.json()
    assert (body["status"], body["version"], body["approved_by"]) == ("draft", 2, None)
    assert body["proposal_id"] and body["explanation"]["lv"] == "Jauns."
    assert body["options"] == question["options"]  # untouched fields stay
    # A second edit of the draft keeps the version and the open proposal.
    again = instructor.patch(f"/v1/questions/{question['id']}", json={"critical": True}).json()
    assert (again["version"], again["proposal_id"]) == (2, body["proposal_id"])
    assert approve(owner, again)["version"] == 2


def test_cnt03_an_edit_is_checked_as_a_whole(instructor, owner, module):
    question = approve(owner, write_question(instructor, module, question_body(module)))
    url = f"/v1/questions/{question['id']}"
    assert (
        instructor.patch(url, json={"source": {**question["source"], "page": 9}}).status_code == 422
    )
    assert instructor.patch(url, json={"type": "free_text"}).status_code == 422  # no points
    two_right = [{**o, "correct": o["id"] != "c"} for o in question["options"]]
    assert instructor.patch(url, json={"options": two_right}).status_code == 422  # single
    assert instructor.patch(url, json={"type": "multi", "options": two_right}).status_code == 200
    assert instructor.patch(url, json={"text": None}).status_code == 422
    assert instructor.get(url).json()["type"] == "multi"


def test_cnt03_discarding_a_never_approved_draft(instructor, owner, module):
    question = write_question(instructor, module, question_body(module))
    assert instructor.delete(f"/v1/questions/{question['id']}").status_code == 204
    assert instructor.get(f"/v1/questions/{question['id']}").status_code == 404
    [done] = owner.get("/v1/proposals", params={"status": "rejected"}).json()
    assert (done["id"], done["decision_note"]) == (question["proposal_id"], "discarded")


def test_cnt05_an_approved_question_is_withdrawn_not_deleted(instructor, owner, module):
    question = approve(owner, write_question(instructor, module, question_body(module)))
    assert instructor.delete(f"/v1/questions/{question['id']}").json()["code"] == "question_in_use"
    # Even back in draft, a question that was once approved stays.
    owner.post(f"/v1/questions/{question['id']}/withdraw")
    assert instructor.delete(f"/v1/questions/{question['id']}").status_code == 409


def test_lrn15_withdraw_returns_an_approved_question_to_draft(
    instructor, owner, module, core_engine
):
    question = approve(owner, write_question(instructor, module, question_body(module)))
    url = f"/v1/questions/{question['id']}/withdraw"
    assert instructor.post(url).status_code == 403
    withdrawn = owner.post(url)
    assert withdrawn.status_code == 200
    body = withdrawn.json()
    assert (body["status"], body["version"], body["text"]) == ("draft", 1, question["text"])
    assert body["proposal_id"] and body["approved_by"] is None
    [event] = audit_entries(core_engine, "question.withdraw", f"question/{question['id']}")
    assert event["actor"] == ID["owner1"]
    assert owner.post(url).json()["code"] == "not_approved"


def test_cnt03_a_missing_or_malformed_id_is_not_found(instructor):
    assert instructor.get("/v1/questions/not-a-uuid").status_code == 404
    assert instructor.get("/v1/questions/6b1f0d9e-0000-4000-8000-000000000000").status_code == 404
    assert (
        instructor.get("/v1/modules/6b1f0d9e-0000-4000-8000-000000000000/questions").status_code
        == 404
    )


def test_cnt02_a_course_publishes_only_with_an_approved_question_in_every_module(
    instructor, owner, core_engine
):
    course = make_course(instructor)
    first, second = (add_module(instructor, course["id"]) for _ in range(2))
    propose = {"kind": "course_publication", "course_id": course["id"]}
    refused = instructor.post("/v1/proposals", json=propose)
    assert refused.status_code == 422 and "approved question" in refused.json()["detail"]

    kept = approve(owner, write_question(instructor, first, question_body(first)))
    write_question(instructor, second, question_body(second))  # a draft does not count
    assert instructor.post("/v1/proposals", json=propose).status_code == 422

    approve(owner, write_question(instructor, second, question_body(second)))
    proposal = instructor.post("/v1/proposals", json=propose)
    assert proposal.status_code == 201

    # The owner withdraws a question before deciding: approval re-checks.
    assert owner.post(f"/v1/questions/{kept['id']}/withdraw").status_code == 200
    assert owner.post(f"/v1/proposals/{proposal.json()['id']}/approve").status_code == 422
    assert instructor.get(f"/v1/courses/{course['id']}").json()["status"] == "draft"


def test_cnt03_a_question_carries_a_level_from_one_to_three(instructor, module):
    unset = write_question(instructor, module, question_body(module))
    assert unset["level"] is None  # nobody set it
    applied = write_question(instructor, module, question_body(module, level=3))
    assert applied["level"] == 3
    for bad in (0, 4, "3", True):
        refused = instructor.post(
            f"/v1/modules/{module['id']}/questions", json=question_body(module, level=bad)
        )
        assert refused.status_code == 422, bad


def test_cnt03_a_patch_sets_and_clears_the_level(instructor, module):
    question = write_question(instructor, module, question_body(module, level=1))
    raised = instructor.patch(f"/v1/questions/{question['id']}", json={"level": 2})
    assert raised.status_code == 200 and raised.json()["level"] == 2
    cleared = instructor.patch(f"/v1/questions/{question['id']}", json={"level": None})
    assert cleared.status_code == 200 and cleared.json()["level"] is None
    # Null still clears nothing else.
    assert (
        instructor.patch(f"/v1/questions/{question['id']}", json={"text": None}).status_code == 422
    )
