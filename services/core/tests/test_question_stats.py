"""ANA-02, ANA-03, LRN-15, SEC-19, PRN-09: what each question's history says (#246).

One seeded history, built through the routes: group Alpha's learner1, learner2, and learner4
take the module test, one practises, and a learner reports a question. The numbers must match
that history per question version, and no response may hold a learner.
"""

import pytest

from app import question_stats
from tests import courses_helpers
from tests.courses_helpers import ID
from tests.dashboard_helpers import SAFETY, TOURNIQUET, build_course, dashboard, take
from tests.questions_helpers import approve

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


def practise_all(learner, module):
    """A practice attempt of the module, every question answered right (option `a`)."""
    attempt = learner.post(f"/v1/modules/{module['id']}/practice-attempts").json()
    for q in attempt["questions"]:
        body = {"question_id": q["id"], "option_ids": ["a"]}
        assert (
            learner.post(f"/v1/test-attempts/{attempt['id']}/answers", json=body).status_code == 201
        )


@pytest.fixture
def history(instructor, owner, login_as):
    """Module of two questions. q1: learner1 and learner2 pick `b`, learner4 skips it, learner1
    practises it right. q2: everyone right. One open report on q1."""
    course = build_course(instructor, owner, [[[TOURNIQUET], [SAFETY]]])
    module = course.modules[0]
    q1, q2 = course.questions[0]
    test_id = module["test_id"]
    take(login_as("learner1"), test_id, wrong=[q1])
    take(login_as("learner2"), test_id, wrong=[q1])
    take(login_as("learner4"), test_id, skip=[q1])
    practise_all(login_as("learner1"), module)
    report = {"target": {"type": "question", "question_id": q1["id"]}, "note": "Unclear."}
    assert login_as("learner2").post("/v1/problem-reports", json=report).status_code == 201
    return course, q1, q2


def by_id(body, question):
    return next(s for s in body if s["question_id"] == question["id"])


def test_ana02_the_numbers_match_the_seeded_history(instructor, history):
    course, q1, q2 = history
    response = instructor.get(f"/v1/courses/{course.id}/question-stats")
    assert response.status_code == 200, response.text
    first, second = by_id(response.json(), q1), by_id(response.json(), q2)

    totals = first["totals"]
    # 3 test answers (2 wrong, 1 skipped = wrong) and 1 right practice answer.
    assert (totals["answers"], totals["misses"], totals["miss_rate_percent"]) == (4, 3, 75)
    assert (totals["open_reports"], totals["awaiting_grade"], totals["ai_grades"]) == (1, 0, 0)
    assert totals["override_rate_percent"] is None and totals["options"] == []
    assert (first["status"], first["current_version"], first["type"]) == ("approved", 1, "single")
    (v1,) = first["versions"]
    assert v1["version"] == 1 and v1["answers"] == 4
    options = {o["option_id"]: o for o in v1["options"]}
    assert [o["option_id"] for o in v1["options"]] == ["a", "b", "c"]
    assert (options["a"]["chosen"], options["a"]["share_percent"], options["a"]["correct"]) == (
        1,
        25,
        True,
    )
    assert (options["b"]["chosen"], options["b"]["share_percent"]) == (2, 50)
    assert (options["c"]["chosen"], options["c"]["share_percent"]) == (0, 0)

    assert (second["totals"]["answers"], second["totals"]["misses"]) == (4, 0)
    assert second["totals"]["miss_rate_percent"] == 0 and second["totals"]["open_reports"] == 0


def test_ana02_practice_counts_here_but_not_on_the_dashboard(instructor, history):
    course, q1, _ = history
    stats = by_id(instructor.get(f"/v1/courses/{course.id}/question-stats").json(), q1)
    missed = {m["question_id"]: m for m in dashboard(instructor).json()["most_missed"]}
    assert missed[q1["id"]]["answers"] == 3  # graded tests only
    assert stats["totals"]["answers"] == 4


def test_ana03_numbers_are_per_question_version(instructor, owner, login_as, history):
    course, q1, _ = history
    edited = instructor.patch(
        f"/v1/questions/{q1['id']}", json={"text": {"lv": "Jauns teksts?", "en": "New text?"}}
    )
    assert edited.status_code == 200, edited.text
    assert approve(owner, edited.json())["version"] == 2
    take(login_as("learner4"), course.modules[0]["test_id"], wrong=[q1])

    stats = by_id(instructor.get(f"/v1/courses/{course.id}/question-stats").json(), q1)
    assert stats["current_version"] == 2
    assert [(v["version"], v["answers"], v["misses"]) for v in stats["versions"]] == [
        (2, 1, 1),
        (1, 4, 3),
    ]
    assert stats["totals"]["answers"] == 5 and stats["totals"]["options"] == []
    assert stats["versions"][0]["open_reports"] == 0 and stats["versions"][1]["open_reports"] == 1
    one = instructor.get(f"/v1/questions/{q1['id']}/stats")
    assert one.status_code == 200 and one.json() == stats


def test_ana02_the_list_sorts_and_filters_by_the_numbers(instructor, history):
    course, q1, q2 = history
    url = f"/v1/courses/{course.id}/question-stats"
    ordered = [s["question_id"] for s in instructor.get(url).json()]
    assert ordered == [q1["id"], q2["id"]]  # miss rate, highest first
    reports = instructor.get(url, params={"sort": "open_reports"}).json()
    assert [s["question_id"] for s in reports][0] == q1["id"]
    # Equal answers: the tie goes to the question ID.
    by_answers = instructor.get(url, params={"sort": "answers"}).json()
    assert [s["question_id"] for s in by_answers] == sorted([q1["id"], q2["id"]])
    # No AI grades anywhere: the override rate is null for both, and they stay listed.
    assert len(instructor.get(url, params={"sort": "override_rate"}).json()) == 2
    assert instructor.get(url, params={"min_answers": 5}).json() == []
    assert len(instructor.get(url, params={"limit": 1}).json()) == 1
    assert instructor.get(url, params={"sort": "nonsense"}).status_code == 422
    mine = instructor.get(url, params={"module_id": course.modules[0]["id"]}).json()
    assert len(mine) == 2
    other = instructor.get(url, params={"module_id": "11111111-1111-4111-8111-111111111111"})
    assert other.json() == []


def test_ana02_the_content_owner_reads_any_course(owner, history):
    course, q1, _ = history
    assert owner.get(f"/v1/courses/{course.id}/question-stats").status_code == 200
    assert owner.get(f"/v1/questions/{q1['id']}/stats").status_code == 200


def test_sec19_no_response_holds_a_learner(instructor, owner, history):
    course, q1, _ = history
    for client in (instructor, owner):
        body = client.get(f"/v1/courses/{course.id}/question-stats").text
        body += client.get(f"/v1/questions/{q1['id']}/stats").text
        assert not any(ID[name] in body for name in ("learner1", "learner2", "learner4"))
        assert "Unclear." not in body and "answer_text" not in body


def test_sec19_an_instructor_of_another_course_gets_404(login_as, history):
    course, q1, _ = history
    other = login_as("instructor2")
    assert other.get(f"/v1/courses/{course.id}/question-stats").status_code == 404
    assert other.get(f"/v1/questions/{q1['id']}/stats").status_code == 404
    missing = "11111111-1111-4111-8111-111111111111"
    assert other.get(f"/v1/courses/{missing}/question-stats").status_code == 404
    assert other.get(f"/v1/questions/{missing}/stats").status_code == 404


@pytest.mark.parametrize("who", ["learner1", "admin1"])
def test_prn09_learners_and_administrators_get_403(login_as, history, who):
    course, q1, _ = history
    client = login_as(who)
    assert client.get(f"/v1/courses/{course.id}/question-stats").status_code == 403
    assert client.get(f"/v1/questions/{q1['id']}/stats").status_code == 403


def test_lrn15_an_instructor_reads_reports_of_their_courses_without_the_reporter(
    instructor, login_as, history
):
    course, q1, _ = history
    reports = instructor.get("/v1/problem-reports")
    assert reports.status_code == 200
    (report,) = reports.json()
    assert report["target"]["question_id"] == q1["id"] and report["reporter_role"] == "learner"
    assert ID["learner2"] not in reports.text
    # Another instructor sees nothing of it, and a filter on the course does not widen that.
    other = login_as("instructor2")
    assert other.get("/v1/problem-reports").json() == []
    assert other.get("/v1/problem-reports", params={"course_id": course.id}).json() == []
    # Reading is not closing.
    assert (
        instructor.post(
            f"/v1/problem-reports/{report['id']}/close", json={"owner_note": "x"}
        ).status_code
        == 403
    )


def test_ana02_the_rounding_halves_up():
    assert [question_stats.percent(n, 8) for n in (1, 3)] == [13, 38]
    assert question_stats.percent(0, 0) is None
