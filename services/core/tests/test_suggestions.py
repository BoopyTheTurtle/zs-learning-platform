"""ANA-03, PRN-07: suggestions of what to fix, raised by rule and decided by a person (#248).

The history is the one of `test_question_stats`: q1 has 4 answers and 3 misses (75%), q2 has 4
right answers. Thresholds are settings, so a test lowers the minimum sample to match that history.
"""

# The fixtures are test arguments here, which ruff reads as redefinitions.
# ruff: noqa: F811
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import suggestions_job
from app.config import Settings
from app.main import app
from tests.ai_grading_helpers import case
from tests.conftest import PASSWORD, SECRET, make_token
from tests.courses_helpers import ID, audit_entries, empty_courses  # noqa: F401
from tests.test_ai_grading_api import (  # noqa: F401
    admin,
    ai_on,
    answer_one,
    catalog,
    gateway,
    module,
    pages,
    question,
    reply_on_page,
)
from tests.test_ai_grading_api import instructor as ai_instructor  # noqa: F401
from tests.test_ai_grading_api import owner as ai_owner  # noqa: F401
from tests.test_question_stats import history, instructor, owner  # noqa: F401


class FakeGaps:
    def __init__(self, topics=()):
        self.topics = list(topics)

    def refusals(self, settings):
        return self.topics


def settings_with(**fields) -> Settings:
    return Settings(jwt_secret=SECRET, dev_user_password=PASSWORD, **fields)


def job(engine, gaps=None, **fields):
    return suggestions_job.run_once(engine, settings_with(**fields), gaps or FakeGaps())


@pytest.fixture(autouse=True)
def no_suggestions(core_engine):
    with core_engine.begin() as conn:
        conn.execute(text("DELETE FROM core.learning_suggestions"))
    yield


def listed(owner, **params):
    response = owner.get("/v1/suggestions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_ana03_a_high_miss_rate_is_raised_at_the_threshold(core_engine, owner, history):
    course, q1, _ = history
    raised = job(core_engine, suggestion_min_answers=4, suggestion_miss_rate_percent=75)
    assert raised["high_miss_rate"] == 1
    (suggestion,) = listed(owner, kind="high_miss_rate")
    assert suggestion["status"] == "open" and suggestion["decided_by"] is None
    assert suggestion["target"] == {
        "type": "question",
        "question_id": q1["id"],
        "question_version": 1,
        "module_id": course.modules[0]["id"],
        "course_id": course.id,
    }
    assert suggestion["evidence"] == {
        "answers": 4,
        "misses": 3,
        "miss_rate_percent": 75,
        "threshold_percent": 75,
        "min_answers": 4,
    }


def test_ana03_nothing_is_raised_below_the_minimum_sample_or_the_threshold(
    core_engine, owner, history
):
    assert job(core_engine, suggestion_min_answers=5)["high_miss_rate"] == 0
    assert job(core_engine, suggestion_min_answers=4, suggestion_miss_rate_percent=76) == {
        "high_miss_rate": 0,
        "ai_overridden": 0,
        "dead_distractor": 0,
        "unanswered_topic": 0,
    }
    assert listed(owner) == []


def test_ana03_a_second_pass_raises_nothing_again(core_engine, owner, history):
    assert job(core_engine, suggestion_min_answers=4)["high_miss_rate"] == 1
    assert job(core_engine, suggestion_min_answers=4)["high_miss_rate"] == 0
    assert len(listed(owner, kind="high_miss_rate")) == 1


def test_ana03_a_distractor_nobody_picks_is_raised_once_per_question(core_engine, owner, history):
    _, q1, q2 = history
    raised = job(core_engine, suggestion_dead_min_answers=4)
    assert raised["dead_distractor"] == 2  # q1 option c; q2 option b
    by_question = {s["target"]["question_id"]: s for s in listed(owner, kind="dead_distractor")}
    assert by_question[q1["id"]]["evidence"] == {
        "option_id": "c",
        "chosen": 0,
        "answers": 4,
        "share_percent": 0,
        "threshold_percent": 2,
        "min_answers": 4,
    }
    assert by_question[q2["id"]]["evidence"]["option_id"] == "b"
    assert job(core_engine, suggestion_dead_min_answers=5)["dead_distractor"] == 0


def test_ana03_ai_overrides_raise_a_suggestion_above_the_threshold(
    core_engine, login_as, ai_instructor, ai_owner, module, question, gateway, pages, ai_on
):
    gateway.text = reply_on_page("wrong")
    first, _ = answer_one(login_as("learner1"), module, question, case("wrong")["answer"])
    assert ai_instructor.post(
        f"/v1/answers/{first['answer_id']}/grades", json={"verdict": "correct"}
    ).status_code in (200, 201)
    for name in ("learner2", "learner4"):
        answer_one(login_as(name), module, question, case("wrong")["answer"])
    # 3 AI grades, 1 override: 33%.
    assert job(core_engine, suggestion_min_ai_grades=4)["ai_overridden"] == 0
    assert (
        job(core_engine, suggestion_min_ai_grades=3, suggestion_override_rate_percent=34)[
            "ai_overridden"
        ]
        == 0
    )
    raised = job(core_engine, suggestion_min_ai_grades=3, suggestion_override_rate_percent=30)
    assert raised["ai_overridden"] == 1
    (suggestion,) = listed(ai_owner, kind="ai_overridden")
    assert suggestion["evidence"] == {
        "ai_grades": 3,
        "ai_overrides": 1,
        "override_rate_percent": 33,
        "threshold_percent": 30,
        "min_ai_grades": 3,
    }
    assert suggestion["target"]["question_id"] == question["id"]


TOPIC = {
    "topic": "zņaugs uzlikt",
    "stems": ["zņaugs", "uzlikt"],
    "refusals": 6,
    "by_reason": [{"reason": "no_source", "count": 4}, {"reason": "off_topic", "count": 2}],
    "not_helpful": 1,
    "documents": [{"document_id": "6f0e3422-defd-4d08-8f2e-111111111111", "page": 3, "count": 6}],
}


def test_ana03_an_unanswered_topic_comes_from_knowledges_counts(core_engine, owner):
    quiet = {**TOPIC, "topic": "mazs", "by_reason": [{"reason": "no_source", "count": 4}]}
    raised = job(core_engine, FakeGaps([TOPIC, quiet]), suggestion_topic_min_refusals=5)
    assert raised["unanswered_topic"] == 1
    (suggestion,) = listed(owner, kind="unanswered_topic")
    assert suggestion["target"] == {
        "type": "topic",
        "topic": "zņaugs uzlikt",
        "document_id": TOPIC["documents"][0]["document_id"],
    }
    assert suggestion["evidence"] == {
        "refusals": 6,
        "not_helpful": 1,
        "by_reason": {"no_source": 4, "off_topic": 2},
        "window_days": 30,
        "min_refusals": 5,
    }


def test_ana03_without_knowledge_the_job_still_raises_question_suggestions(core_engine, history):
    settings = settings_with(knowledge_url="http://127.0.0.1:9", suggestion_min_answers=4)
    done = suggestions_job.run_once(core_engine, settings, suggestions_job.HttpGaps())
    assert done["high_miss_rate"] == 1 and done["unanswered_topic"] == 0


def test_ana03_the_list_filters_by_status_kind_and_course(core_engine, owner, history):
    course, *_ = history
    job(core_engine, FakeGaps([TOPIC]), suggestion_min_answers=4, suggestion_dead_min_answers=4)
    assert {s["kind"] for s in listed(owner)} == {
        "high_miss_rate",
        "dead_distractor",
        "unanswered_topic",
    }
    assert {s["kind"] for s in listed(owner, course_id=course.id)} == {
        "high_miss_rate",
        "dead_distractor",
    }
    assert len(listed(owner, kind="unanswered_topic")) == 1
    assert listed(owner, status="accepted") == []
    assert len(listed(owner, limit=1)) == 1
    assert owner.get("/v1/suggestions", params={"kind": "other"}).status_code == 422


def raised_one(core_engine, owner):
    job(core_engine, suggestion_min_answers=4)
    (suggestion,) = listed(owner, kind="high_miss_rate")
    return suggestion


def question_row(core_engine, question_id):
    with core_engine.begin() as conn:
        return conn.execute(
            text("SELECT status, version, text FROM core.learning_questions WHERE id = :q"),
            {"q": question_id},
        ).one()


def test_prn07_accepting_is_audited_and_changes_no_content(core_engine, owner, history):
    _, q1, _ = history
    before = question_row(core_engine, q1["id"])
    suggestion = raised_one(core_engine, owner)
    response = owner.post(f"/v1/suggestions/{suggestion['id']}/accept")
    assert response.status_code == 200, response.text
    accepted = response.json()
    assert accepted["status"] == "accepted" and accepted["decided_by"]
    assert accepted["decided_at"] and accepted["dismiss_reason"] is None
    assert accepted["target"]["question_id"] == q1["id"]
    assert question_row(core_engine, q1["id"]) == before
    (entry,) = audit_entries(core_engine, "suggestion.accept", f"suggestion:{suggestion['id']}")
    assert entry["actor"] == accepted["decided_by"]
    assert entry["detail"] == {
        "kind": "high_miss_rate",
        "target_type": "question",
        "question_id": q1["id"],
        "question_version": 1,
    }
    again = owner.post(f"/v1/suggestions/{suggestion['id']}/accept")
    assert again.status_code == 409 and again.json()["code"] == "not_open"
    assert listed(owner) == [] and len(listed(owner, status="accepted")) == 1


def test_prn07_dismissing_is_audited_with_its_reason_and_never_its_note(
    core_engine, owner, history
):
    _, q1, _ = history
    before = question_row(core_engine, q1["id"])
    suggestion = raised_one(core_engine, owner)
    body = {"reason": "intended", "note": "Hard on purpose."}
    response = owner.post(f"/v1/suggestions/{suggestion['id']}/dismiss", json=body)
    assert response.status_code == 200, response.text
    dismissed = response.json()
    assert (dismissed["status"], dismissed["dismiss_reason"]) == ("dismissed", "intended")
    assert dismissed["note"] == "Hard on purpose."
    assert question_row(core_engine, q1["id"]) == before
    (entry,) = audit_entries(core_engine, "suggestion.dismiss", f"suggestion:{suggestion['id']}")
    assert entry["detail"]["reason"] == "intended"
    assert "Hard on purpose" not in str(entry)
    again = owner.post(f"/v1/suggestions/{suggestion['id']}/dismiss", json=body)
    assert again.status_code == 409 and again.json()["code"] == "not_open"
    # A dismissed suggestion is not raised again for the same target.
    assert job(core_engine, suggestion_min_answers=4)["high_miss_rate"] == 0
    assert listed(owner) == []


def test_prn07_a_dismissal_needs_a_known_reason(core_engine, owner, history):
    suggestion = raised_one(core_engine, owner)
    url = f"/v1/suggestions/{suggestion['id']}/dismiss"
    assert owner.post(url, json={"reason": "boring"}).status_code == 422
    assert owner.post(url, json={}).status_code == 422
    assert owner.post(url, json={"reason": "other", "extra": 1}).status_code == 422
    assert owner.post(url, json={"reason": "other", "note": "x" * 501}).status_code == 422
    assert listed(owner)[0]["status"] == "open"


def test_prn07_an_unknown_suggestion_is_404(owner):
    missing = "00000000-0000-4000-8000-000000000000"
    assert owner.post(f"/v1/suggestions/{missing}/accept").status_code == 404
    dismissed = owner.post(f"/v1/suggestions/{missing}/dismiss", json={"reason": "other"})
    assert dismissed.status_code == 404


def test_prn07_only_content_owners_read_or_decide(
    core_engine, owner, instructor, login_as, history
):
    suggestion = raised_one(core_engine, owner)
    ai = TestClient(
        app, headers={"Authorization": f"Bearer {make_token('service:ai', 'ai_service')}"}
    )
    clients = [instructor, login_as("learner1"), login_as("admin1"), ai]
    for client in clients:
        assert client.get("/v1/suggestions").status_code == 403
        assert client.post(f"/v1/suggestions/{suggestion['id']}/accept").status_code == 403
        url = f"/v1/suggestions/{suggestion['id']}/dismiss"
        assert client.post(url, json={"reason": "other"}).status_code == 403
    assert listed(owner)[0]["status"] == "open"


def test_ana03_no_learner_appears_in_a_suggestion(core_engine, owner, history):
    job(core_engine, FakeGaps([TOPIC]), suggestion_min_answers=4, suggestion_dead_min_answers=4)
    body = str(listed(owner))
    assert not any(ID[n] in body for n in ("learner1", "learner2", "learner4"))
