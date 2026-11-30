"""ANA-07, ANA-02, NFR-12, LRN-03, LRN-09, PRN-09, SEC-19: the group dashboard on database courses.

Seeded users: instructor1 leads group Alpha (learner1, learner2, learner4); instructor2 leads
group Bravo (learner3, learner4). Courses, questions, and attempts are built through the routes.
"""

import time

import pytest

from app.config import Settings, get_settings
from app.seed import ALPHA, BRAVO
from tests import courses_helpers
from tests.conftest import PASSWORD, SECRET
from tests.courses_helpers import ID
from tests.dashboard_helpers import (
    AIRWAY,
    SAFETY,
    TOURNIQUET,
    build_course,
    dashboard,
    learner_row,
    module_ref,
    take,
    view_all,
)
from tests.questions_helpers import approve, approved_question, free_text_body

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

WINDOW_SECONDS = 10  # NFR-12


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def course(instructor, owner):
    """A published course of group Alpha. Module 1 asks two tourniquet questions and one on
    safety; module 2 asks one on safety."""
    return build_course(instructor, owner, [[[TOURNIQUET], [TOURNIQUET], [SAFETY]], [[SAFETY]]])


def final_test(instructor, course, questions):
    body = {"composition": {"mode": "pick", "question_ids": [q["id"] for q in questions]}}
    response = instructor.post(f"/v1/courses/{course.id}/final-test", json=body)
    assert response.status_code == 201, response.text
    return response.json()


# --- courses and progress ----------------------------------------------------------------------


def test_ana07_the_dashboard_lists_the_published_courses_assigned_to_the_group(
    instructor, owner, login_as
):
    later = build_course(instructor, owner, [[[SAFETY]]], title={"lv": "Zeme", "en": "A"})
    first = build_course(
        instructor, owner, [[[SAFETY]], [[SAFETY]]], title={"lv": "Aizsardzība", "en": "Z"}
    )
    final_test(instructor, first, first.questions[0])
    build_course(instructor, owner, [[[SAFETY]]], published=False)  # a draft stays out
    build_course(login_as("instructor2"), owner, [[[SAFETY]]], groups=(BRAVO,))  # another group

    body = dashboard(instructor).json()

    assert body["group"] == {"id": ALPHA, "label": "Demo group Alpha"}
    assert body["courses"] == [  # by Latvian title
        {
            "id": first.id,
            "title": {"lv": "Aizsardzība", "en": "Z"},
            "modules_total": 2,
            "has_final_test": True,
        },
        {
            "id": later.id,
            "title": {"lv": "Zeme", "en": "A"},
            "modules_total": 1,
            "has_final_test": False,
        },
    ]


def test_lrn09_each_learner_carries_module_progress_and_test_results_per_course(
    instructor, owner, course, login_as
):
    other = build_course(instructor, owner, [[[AIRWAY]]], title={"lv": "Zeme", "en": "Land"})
    learner = login_as("learner1")
    view_all(learner, course.modules[0])
    assert take(learner, course.modules[0]["test_id"])["passed"] is True
    take(learner, course.modules[1]["test_id"], wrong=course.questions[1])  # failed, not viewed

    body = dashboard(instructor).json()

    assert [c["id"] for c in body["courses"]] == [course.id, other.id]
    one = learner_row(body, "learner1")
    assert (one["modules_completed"], one["modules_total"]) == (1, 3)
    # The learner's `CourseProgress` in each course, in the order of `courses`.
    assert one["courses"] == [
        learner.get(f"/v1/courses/{c}/progress").json() for c in (course.id, other.id)
    ]
    first = one["courses"][0]
    assert [m["status"] for m in first["modules"]] == ["completed", "in_progress"]
    assert first["modules"][1]["test"]["last_score_percent"] == 0
    idle = learner_row(body, "learner2")
    assert (idle["modules_completed"], idle["modules_total"]) == (0, 3)
    assert [c["modules_completed"] for c in idle["courses"]] == [0, 0]


def test_ana07_every_learner_shows_by_pseudonymous_id(instructor, course):
    body = dashboard(instructor).json()
    assert [x["id"] for x in body["learners"]] == sorted(
        ID[u] for u in ("learner1", "learner2", "learner4")
    )
    assert body["summary"]["learners"] == 3
    assert not {"username", "name", "password_hash"} & set(body["learners"][0])


# --- which answers count -----------------------------------------------------------------------


def test_ana07_a_submitted_attempt_counts_and_an_unanswered_question_counts_as_wrong(
    instructor, course, login_as
):
    first, second, _ = course.questions[0]
    test_id = course.modules[0]["test_id"]
    take(login_as("learner1"), test_id, wrong=[first], skip=[second])
    # An open attempt: nothing of it counts yet.
    assert login_as("learner2").post(f"/v1/tests/{test_id}/attempts").status_code == 201

    body = dashboard(instructor).json()

    one = learner_row(body, "learner1")
    assert (one["answers"], one["misses"]) == (3, 2) and one["last_answer_at"]
    waiting = learner_row(body, "learner2")
    assert (waiting["answers"], waiting["misses"], waiting["last_answer_at"]) == (0, 0, None)
    assert body["summary"] == {
        "learners": 3,
        "answers": 3,
        "misses": 2,
        "last_answer_at": one["last_answer_at"],
    }
    assert {q["question_id"] for q in body["most_missed"]} == {first["id"], second["id"]}


def test_prn08_an_answer_pending_a_human_grade_counts_as_neither_right_nor_wrong(
    instructor, owner, login_as
):
    course = build_course(instructor, owner, [[[SAFETY]]], published=False)
    module = course.modules[0]
    free = approved_question(instructor, owner, module, free_text_body(module, topics=[SAFETY]))
    courses_helpers.publish(instructor, owner, course.id, questions=False)
    result = take(login_as("learner1"), module["test_id"], texts={free["id"]: "Drošība."})
    assert (result["status"], result["pending_answers"]) == ("awaiting_review", 1)

    def counts():
        body = dashboard(instructor).json()
        row = learner_row(body, "learner1")
        assert (body["summary"]["answers"], body["summary"]["misses"]) == (
            row["answers"],
            row["misses"],
        )
        return row["answers"], row["misses"], [q["question_id"] for q in body["most_missed"]]

    assert counts() == (1, 0, [])  # the choice answer only
    assert learner_row(dashboard(instructor).json(), "learner1")["last_answer_at"]

    # It joins `answers` and `misses` when graded, and follows its current grade afterwards.
    answer_id = next(a["answer_id"] for a in result["answers"] if a["question_id"] == free["id"])
    grades = f"/v1/answers/{answer_id}/grades"
    assert instructor.post(grades, json={"verdict": "incorrect"}).status_code == 201
    assert counts() == (2, 1, [free["id"]])
    assert instructor.post(grades, json={"verdict": "correct"}).status_code == 201
    assert counts() == (2, 0, [])


# --- the most-missed list ----------------------------------------------------------------------


def test_ana07_the_most_missed_list_ranks_by_misses_then_miss_rate_then_question_id(
    instructor, course, login_as
):
    a, b, c = course.questions[0]
    d = course.questions[1][0]
    one, two = (m["test_id"] for m in course.modules)
    take(login_as("learner1"), one, wrong=[a, b, c])
    take(login_as("learner2"), one, wrong=[a, b])
    take(login_as("learner4"), one, wrong=[a])
    take(login_as("learner4"), one, wrong=[c])  # a second attempt counts as well
    take(login_as("learner1"), two, wrong=[d])
    take(login_as("learner2"), two, wrong=[d])

    body = dashboard(instructor).json()

    ranked = [
        (q["question_id"], q["misses"], q["answers"], q["miss_rate_percent"])
        for q in body["most_missed"]
    ]
    # `d` ties with `b` and `c` on two misses and wins on the miss rate; `b` and `c` tie on
    # both and go by question ID.
    tied = sorted([b["id"], c["id"]])
    assert ranked == [
        (a["id"], 3, 4, 75),
        (d["id"], 2, 2, 100),
        (tied[0], 2, 4, 50),
        (tied[1], 2, 4, 50),
    ]
    top = body["most_missed"][0]
    assert top["module"] == module_ref(course, 0)
    assert (top["text"], top["critical"]) == ("What comes first?", False)
    assert body["most_missed"][1]["module"] == module_ref(course, 1)
    latvian = dashboard(instructor, lang="lv").json()["most_missed"][0]
    assert latvian["module"] == module_ref(course, 0, "lv")
    assert latvian["text"] == "Kas jādara vispirms?"


def test_ana07_the_limit_cuts_the_list_and_is_bounded(instructor, course, login_as):
    take(login_as("learner1"), course.modules[0]["test_id"], wrong=course.questions[0])
    assert len(dashboard(instructor).json()["most_missed"]) == 3
    assert len(dashboard(instructor, limit=2).json()["most_missed"]) == 2
    assert dashboard(instructor, limit=0).status_code == 422
    assert dashboard(instructor, limit=51).status_code == 422
    assert dashboard(instructor, lang="xx").status_code == 422


def edit_and_approve(instructor, owner, question, **changes):
    edited = instructor.patch(f"/v1/questions/{question['id']}", json=changes)
    assert edited.status_code == 200, edited.text
    return approve(owner, edited.json())


def test_ana07_a_most_missed_question_shows_the_version_answered_most_recently(
    instructor, owner, course, login_as
):
    question = course.questions[1][0]
    test_id = course.modules[1]["test_id"]
    take(login_as("learner1"), test_id, wrong=[question])
    edit_and_approve(instructor, owner, question, text={"lv": "Jaunais teksts"}, critical=True)
    take(login_as("learner2"), test_id, wrong=[question])

    (top,) = dashboard(instructor).json()["most_missed"]

    assert (top["question_id"], top["misses"], top["answers"]) == (question["id"], 2, 2)
    # The newer version has no English text, so the Latvian text stands in.
    assert (top["text"], top["critical"]) == ("Jaunais teksts", True)


def test_ana07_a_final_test_answer_counts_for_the_module_its_question_belongs_to(
    instructor, course, login_as
):
    learner = login_as("learner1")
    for module in course.modules:
        view_all(learner, module)
        take(learner, module["test_id"])
    asked = course.questions[1][0]
    final = final_test(instructor, course, [asked])
    take(learner, final["id"], wrong=[asked])

    body = dashboard(instructor).json()

    (top,) = body["most_missed"]
    assert (top["question_id"], top["misses"], top["answers"]) == (asked["id"], 1, 2)
    assert top["module"] == module_ref(course, 1)  # a final test has no module of its own
    row = learner_row(body, "learner1")
    assert (row["answers"], row["misses"]) == (5, 1)
    assert row["courses"][0]["final_test"]["attempts_used"] == 1


# --- weak topics (rule R7) ---------------------------------------------------------------------


def test_lrn03_the_dashboard_lists_weak_topics_per_learner_and_for_the_group(
    instructor, course, login_as
):
    a, b, _ = course.questions[0]
    d = course.questions[1][0]
    one, two = (m["test_id"] for m in course.modules)
    learner1 = login_as("learner1")
    take(learner1, one, wrong=course.questions[0])  # tourniquet 2 of 2, safety 1 of 1
    take(learner1, one, wrong=[a, b])  # tourniquet 4 of 4, safety 1 of 2
    take(learner1, two, wrong=[d])  # safety 2 of 3
    take(login_as("learner2"), one, wrong=[a, b])  # tourniquet 2 of 2, safety 0 of 1
    take(login_as("learner4"), one, wrong=[a])  # tourniquet 1 of 2: below the threshold

    body = dashboard(instructor).json()

    # Titles, most misses first. Core holds no topic register, so a title is the topic.
    assert learner_row(body, "learner1")["weak_topics"] == [TOURNIQUET, SAFETY]
    assert learner_row(body, "learner2")["weak_topics"] == [TOURNIQUET]
    assert learner_row(body, "learner4")["weak_topics"] == []
    # Most learners first. Misses and answers count every learner of the group.
    assert body["weak_topics"] == [
        {"topic": TOURNIQUET, "title": TOURNIQUET, "learners": 2, "misses": 7, "answers": 8},
        {"topic": SAFETY, "title": SAFETY, "learners": 1, "misses": 2, "answers": 5},
    ]


def test_lrn03_the_weak_topic_threshold_is_configuration(instructor, course, login_as, db_app):
    a, b, _ = course.questions[0]
    take(login_as("learner1"), course.modules[0]["test_id"], wrong=[a, b])
    assert learner_row(dashboard(instructor).json(), "learner1")["weak_topics"] == [TOURNIQUET]

    db_app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, dev_user_password=PASSWORD, weak_topic_misses=3
    )
    body = dashboard(instructor).json()
    assert learner_row(body, "learner1")["weak_topics"] == [] and body["weak_topics"] == []


def test_lrn03_a_topic_comes_from_the_question_version_the_learner_answered(
    instructor, owner, course, login_as
):
    question = course.questions[1][0]  # on safety
    test_id = course.modules[1]["test_id"]
    learner = login_as("learner1")
    take(learner, test_id, wrong=[question])
    edit_and_approve(instructor, owner, question, topics=[AIRWAY])
    take(learner, test_id, wrong=[question])
    # One miss on each topic: the first answer keeps the topic it was asked under.
    assert dashboard(instructor).json()["weak_topics"] == []

    take(learner, test_id, wrong=[question])
    assert learner_row(dashboard(instructor).json(), "learner1")["weak_topics"] == [AIRWAY]


# --- the update window -------------------------------------------------------------------------


def test_nfr12_a_new_answer_reaches_the_dashboard_within_10_seconds(instructor, course, login_as):
    before = dashboard(instructor).json()
    assert before["summary"]["answers"] == 0 and before["most_missed"] == []
    missed = course.questions[1][0]

    sent = time.monotonic()
    take(login_as("learner1"), course.modules[1]["test_id"], wrong=[missed])
    while True:  # what the page does: ask again until the answer shows
        body = dashboard(instructor).json()
        elapsed = time.monotonic() - sent
        if body["summary"]["answers"] == 1 or elapsed > WINDOW_SECONDS:
            break
        time.sleep(0.25)

    assert elapsed < WINDOW_SECONDS
    assert [q["question_id"] for q in body["most_missed"]] == [missed["id"]]
    assert learner_row(body, "learner1")["misses"] == 1


def test_nfr12_the_dashboard_is_never_cached(instructor, course):
    assert dashboard(instructor).headers["cache-control"] == "no-store"


# --- group scope -------------------------------------------------------------------------------


def test_sec19_only_attempts_in_the_groups_courses_count(instructor, owner, course, login_as):
    instructor2 = login_as("instructor2")
    bravo = build_course(instructor2, owner, [[[AIRWAY], [AIRWAY]]], groups=(BRAVO,))
    for name in ("learner3", "learner4"):  # learner4 sits in both groups
        take(login_as(name), bravo.modules[0]["test_id"], wrong=bravo.questions[0])

    alpha = dashboard(instructor).json()
    assert [c["id"] for c in alpha["courses"]] == [course.id]
    assert (alpha["summary"]["answers"], alpha["summary"]["last_answer_at"]) == (0, None)
    assert alpha["most_missed"] == [] and alpha["weak_topics"] == []
    assert ID["learner3"] not in {x["id"] for x in alpha["learners"]}
    shared = learner_row(alpha, "learner4")
    assert (shared["answers"], shared["last_answer_at"], shared["weak_topics"]) == (0, None, [])
    assert [c["course_id"] for c in shared["courses"]] == [course.id]

    other = dashboard(instructor2, BRAVO).json()
    assert [c["id"] for c in other["courses"]] == [bravo.id]
    assert (other["summary"]["answers"], other["summary"]["misses"]) == (4, 4)
    assert ID["learner1"] not in {x["id"] for x in other["learners"]}
    assert learner_row(other, "learner4")["weak_topics"] == [AIRWAY]
    assert [w["learners"] for w in other["weak_topics"]] == [2]


def test_sec19_a_course_counts_only_while_it_is_published_and_assigned_to_the_group(
    instructor, owner, course, login_as
):
    take(login_as("learner1"), course.modules[0]["test_id"], wrong=course.questions[0])
    assert dashboard(instructor).json()["summary"]["answers"] == 3

    def empty():
        body = dashboard(instructor).json()
        row = learner_row(body, "learner1")
        return (
            body["courses"] == []
            and (body["summary"]["answers"], body["summary"]["last_answer_at"]) == (0, None)
            and body["most_missed"] == []
            and body["weak_topics"] == []
            and (row["answers"], row["modules_total"], row["courses"]) == (0, 0, [])
            and row["weak_topics"] == []
        )

    groups = f"/v1/courses/{course.id}"
    assert instructor.patch(groups, json={"group_ids": []}).status_code == 200
    assert empty()
    assert instructor.patch(groups, json={"group_ids": [ALPHA]}).status_code == 200
    assert not empty()
    assert owner.post(f"/v1/courses/{course.id}/unpublish").status_code == 200
    assert empty()


def test_sec19_an_instructor_outside_the_group_gets_404_as_for_a_group_that_does_not_exist(
    instructor, course, login_as
):
    take(login_as("learner1"), course.modules[0]["test_id"], wrong=course.questions[0])
    other = dashboard(login_as("instructor2"), ALPHA)
    missing = dashboard(login_as("instructor2"), "grp-nonexistent")
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()


def test_prn09_an_administrator_gets_403_on_every_group(course, login_as):
    admin = login_as("admin1")  # access management only: no learner data
    assert dashboard(admin, ALPHA).status_code == 403
    assert dashboard(admin, BRAVO).status_code == 403
    assert dashboard(admin, "grp-nonexistent").status_code == 403


def test_sec19_a_learner_and_a_content_owner_are_refused(course, login_as):
    assert dashboard(login_as("learner1")).status_code == 403
    assert dashboard(login_as("owner1")).status_code == 403


# --- the retired lesson model (#171) -----------------------------------------------------------


def test_ana07_the_dashboard_holds_no_lesson_level_field(instructor, course, login_as):
    learner = login_as("learner1")
    view_all(learner, course.modules[1])
    take(learner, course.modules[1]["test_id"])
    take(learner, course.modules[0]["test_id"], wrong=course.questions[0][:1])
    body = dashboard(instructor).json()
    row = learner_row(body, "learner1")
    assert (row["modules_completed"], row["modules_total"]) == (1, 2)
    assert not {"lessons_passed", "lessons_total"} & set(row)
    missed = body["most_missed"][0]
    assert missed["module"]["id"] == course.modules[0]["id"]
    assert "lesson_id" not in missed
