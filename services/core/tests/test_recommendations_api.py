"""LRN-03, LRN-04, PRN-08, PRN-09, SEC-19: recommendations from module and final test answers.

Seeded users: instructor1 leads group Alpha (learner1, learner2, learner4); instructor2 leads
group Bravo (learner3, learner4). Courses, questions, and attempts are built through the routes.
"""

import pytest
from fastapi.routing import APIRoute

from app.config import Settings, get_settings
from app.routes_dashboard import router
from app.seed import ALPHA, BRAVO
from tests import courses_helpers
from tests.conftest import PASSWORD, SECRET
from tests.courses_helpers import ID
from tests.dashboard_helpers import (
    AIRWAY,
    SAFETY,
    TOURNIQUET,
    build_course,
    module_ref,
    take,
    view_all,
)
from tests.questions_helpers import approved_question, free_text_body
from tests.test_group_dashboard_api import edit_and_approve, final_test

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses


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


def mine(learner, **query):
    """Output 1: the learner's own recommendation."""
    response = learner.get("/v1/me/recommendations", params={"lang": "en", **query})
    assert response.status_code == 200, response.text
    return response.json()


def about(instructor, username, **query):
    """Output 2: the instructor's flags for one learner."""
    path = f"/v1/learners/{ID[username]}/recommendations"
    response = instructor.get(path, params={"lang": "en", **query})
    assert response.status_code == 200, response.text
    return response.json()


def counts(items):
    return [(w["topic"], w["misses"], w["answers"]) for w in items]


# --- weak topics (rule R7) ---------------------------------------------------------------------


def test_lrn03_a_topic_joins_the_weak_list_at_the_configured_number_of_wrong_answers(
    instructor, course, login_as
):
    a, _, c = course.questions[0]
    test_id = course.modules[0]["test_id"]
    learner = login_as("learner1")
    take(learner, test_id, wrong=[a, c])  # one miss on each topic
    once = mine(learner)
    assert once["threshold"] == 2 and once["weak_topics"] == [] and once["review_modules"] == []
    assert about(instructor, "learner1")["flags"] == []

    take(learner, test_id, wrong=[a])  # the second miss on the tourniquet; safety is right
    assert counts(mine(learner)["weak_topics"]) == [(TOURNIQUET, 2, 4)]
    assert counts(about(instructor, "learner1")["flags"]) == [(TOURNIQUET, 2, 4)]


def test_lrn03_the_threshold_is_configuration(instructor, course, login_as, db_app):
    a, b, _ = course.questions[0]
    learner = login_as("learner1")
    take(learner, course.modules[0]["test_id"], wrong=[a, b])
    db_app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, dev_user_password=PASSWORD, weak_topic_misses=3
    )
    assert mine(learner)["weak_topics"] == [] and about(instructor, "learner1")["flags"] == []

    take(learner, course.modules[0]["test_id"], wrong=[a])
    recommendation = mine(learner)
    assert recommendation["threshold"] == about(instructor, "learner1")["threshold"] == 3
    assert counts(recommendation["weak_topics"]) == [(TOURNIQUET, 3, 4)]


def test_lrn03_weak_topics_show_a_title_never_a_raw_tag(instructor, course, login_as):
    a, b, _ = course.questions[0]
    learner = login_as("learner1")
    take(learner, course.modules[0]["test_id"], wrong=[a, b])
    # Issue #76. Core holds no topic register, so the title is the topic as its author wrote it.
    (weak,) = mine(learner)["weak_topics"]
    assert (weak["topic"], weak["title"]) == (TOURNIQUET, "Žņaugs")
    (flag,) = about(instructor, "learner1")["flags"]
    assert (flag["kind"], flag["topic"], flag["title"]) == ("weak_topic", TOURNIQUET, "Žņaugs")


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
    assert mine(learner)["weak_topics"] == []

    take(learner, test_id, wrong=[question])
    assert counts(mine(learner)["weak_topics"]) == [(AIRWAY, 2, 2)]
    assert counts(about(instructor, "learner1")["flags"]) == [(AIRWAY, 2, 2)]


def test_prn08_an_unanswered_question_counts_as_wrong_and_a_pending_answer_as_neither(
    instructor, owner, login_as
):
    course = build_course(instructor, owner, [[[SAFETY]]], published=False)
    module, choice = course.modules[0], course.questions[0][0]
    free = approved_question(instructor, owner, module, free_text_body(module, topics=[SAFETY]))
    courses_helpers.publish(instructor, owner, course.id, questions=False)
    learner = login_as("learner1")
    result = take(learner, module["test_id"], skip=[choice], texts={free["id"]: "Drošība."})
    assert result["pending_answers"] == 1
    assert mine(learner)["weak_topics"] == []  # one miss; the free text waits for a human

    # The answer counts once graded, and by its current grade afterwards.
    answer_id = next(a["answer_id"] for a in result["answers"] if a["question_id"] == free["id"])
    grades = f"/v1/answers/{answer_id}/grades"
    assert instructor.post(grades, json={"verdict": "incorrect"}).status_code == 201
    assert counts(mine(learner)["weak_topics"]) == [(SAFETY, 2, 2)]
    assert counts(about(instructor, "learner1")["flags"]) == [(SAFETY, 2, 2)]
    assert instructor.post(grades, json={"verdict": "correct"}).status_code == 201
    assert mine(learner)["weak_topics"] == [] and about(instructor, "learner1")["flags"] == []


# --- the modules a recommendation names --------------------------------------------------------


def test_lrn03_each_weak_topic_names_modules_the_learner_may_open(
    instructor, owner, course, login_as
):
    other = build_course(instructor, owner, [[[SAFETY]]], title={"lv": "Zeme", "en": "Land"})
    one, two = (m["test_id"] for m in course.modules)
    learner = login_as("learner1")
    take(learner, one, wrong=course.questions[0])  # module 1: tourniquet 2, safety 1
    take(learner, two, wrong=course.questions[1])  # module 2: safety 1
    take(learner, two, wrong=course.questions[1])  # module 2: safety 2
    take(learner, other.modules[0]["test_id"], wrong=other.questions[0])  # the other: safety 1

    body = mine(learner)

    safety, tourniquet = body["weak_topics"]  # most misses first
    assert counts([safety, tourniquet]) == [(SAFETY, 4, 4), (TOURNIQUET, 2, 2)]
    # Most misses on the topic first; module 1 and the other course's module tie on one miss
    # and go by course ID.
    tied = sorted([module_ref(course, 0), module_ref(other, 0)], key=lambda m: m["course_id"])
    assert safety["modules"] == [module_ref(course, 1), *tied]
    assert safety["recommended_module"] == module_ref(course, 1)
    assert tourniquet["modules"] == [module_ref(course, 0)]
    assert tourniquet["recommended_module"] == module_ref(course, 0)
    # Each module once, by its misses on weak topics: module 1 has 3, module 2 has 2.
    assert body["review_modules"] == [
        module_ref(course, 0),
        module_ref(course, 1),
        module_ref(other, 0),
    ]
    for module in body["review_modules"]:
        assert learner.get(f"/v1/modules/{module['id']}").status_code == 200

    flags = about(instructor, "learner1")["flags"]
    assert [(f["modules"], f["recommended_module"]) for f in flags] == [
        (w["modules"], w["recommended_module"]) for w in (safety, tourniquet)
    ]
    latvian = mine(learner, lang="lv")["weak_topics"][0]["recommended_module"]
    assert latvian == module_ref(course, 1, "lv")


def test_lrn03_modules_of_one_course_tie_by_position(instructor, owner, login_as):
    course = build_course(instructor, owner, [[[SAFETY]], [[SAFETY]], [[SAFETY]]])
    learner = login_as("learner1")
    for index in (2, 0, 1):
        take(learner, course.modules[index]["test_id"], wrong=course.questions[index])
    (weak,) = mine(learner)["weak_topics"]
    assert weak["modules"] == [module_ref(course, i) for i in range(3)]
    assert mine(learner)["review_modules"] == weak["modules"]


def test_lrn03_a_final_test_answer_counts_for_the_module_its_question_belongs_to(
    instructor, course, login_as
):
    learner = login_as("learner1")
    for module in course.modules:
        view_all(learner, module)
        take(learner, module["test_id"])
    asked = course.questions[1][0]  # module 2, on safety
    final = final_test(instructor, course, [asked])
    take(learner, final["id"], wrong=[asked])
    take(learner, final["id"], wrong=[asked])

    (weak,) = mine(learner)["weak_topics"]
    assert counts([weak]) == [(SAFETY, 2, 4)]
    assert weak["modules"] == [module_ref(course, 1)]  # a final test has no module of its own


# --- whose answers, in which courses -----------------------------------------------------------


def test_sec19_a_course_counts_only_while_it_is_published_and_assigned_to_a_group_of_the_learner(
    instructor, owner, course, login_as
):
    a, b, _ = course.questions[0]
    learner = login_as("learner1")
    take(learner, course.modules[0]["test_id"], wrong=[a, b])

    def weak():
        own, flagged = mine(learner), about(instructor, "learner1")
        assert counts(own["weak_topics"]) == counts(flagged["flags"])
        assert bool(own["weak_topics"]) == bool(own["review_modules"])
        return [w["topic"] for w in own["weak_topics"]]

    assert weak() == [TOURNIQUET]
    groups = f"/v1/courses/{course.id}"
    assert instructor.patch(groups, json={"group_ids": []}).status_code == 200
    assert weak() == []  # the learner may not open the course, so nothing names its modules
    assert instructor.patch(groups, json={"group_ids": [ALPHA]}).status_code == 200
    assert weak() == [TOURNIQUET]
    assert owner.post(f"/v1/courses/{course.id}/unpublish").status_code == 200
    assert weak() == []


def test_sec19_an_instructor_sees_only_the_courses_of_the_groups_they_share_with_the_learner(
    instructor, owner, course, login_as
):
    instructor2 = login_as("instructor2")
    bravo = build_course(instructor2, owner, [[[AIRWAY], [AIRWAY]]], groups=(BRAVO,))
    both = login_as("learner4")  # sits in Alpha and in Bravo
    a, b, _ = course.questions[0]
    take(both, course.modules[0]["test_id"], wrong=[a, b])
    take(both, bravo.modules[0]["test_id"], wrong=bravo.questions[0])

    assert {w["topic"] for w in mine(both)["weak_topics"]} == {TOURNIQUET, AIRWAY}
    alpha = about(instructor, "learner4")
    assert counts(alpha["flags"]) == [(TOURNIQUET, 2, 2)]
    assert alpha["flags"][0]["modules"] == [module_ref(course, 0)]
    other = about(instructor2, "learner4")
    assert counts(other["flags"]) == [(AIRWAY, 2, 2)]
    assert other["flags"][0]["modules"] == [module_ref(bravo, 0)]


def test_sec19_an_instructor_cannot_read_a_foreign_learners_recommendation(
    instructor, owner, login_as
):
    bravo = build_course(login_as("instructor2"), owner, [[[AIRWAY], [AIRWAY]]], groups=(BRAVO,))
    take(login_as("learner3"), bravo.modules[0]["test_id"], wrong=bravo.questions[0])
    # instructor1 leads Alpha; learner3 sits in Bravo only.
    foreign = instructor.get(f"/v1/learners/{ID['learner3']}/recommendations")
    missing = instructor.get("/v1/learners/zs-nonexistent/recommendations")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert instructor.get(f"/v1/learners/{ID['learner1']}/recommendations").status_code == 200


def test_sec19_a_learner_sees_only_their_own_recommendation(instructor, course, login_as):
    a, b, _ = course.questions[0]
    take(login_as("learner1"), course.modules[0]["test_id"], wrong=[a, b])
    own, other = mine(login_as("learner1")), mine(login_as("learner2"))
    assert (own["learner_id"], other["learner_id"]) == (ID["learner1"], ID["learner2"])
    assert counts(own["weak_topics"]) == [(TOURNIQUET, 2, 2)]
    assert other["weak_topics"] == [] and other["review_modules"] == []
    # The route takes no learner ID, and another learner's ID looks like one that does not exist.
    peek = login_as("learner2").get(f"/v1/learners/{ID['learner1']}/recommendations")
    assert peek.status_code == 404


# --- two outputs, and neither changes anything (LRN-04) ----------------------------------------


def test_lrn04_learner_and_instructor_get_separate_outputs(instructor, owner, course, login_as):
    a, b, _ = course.questions[0]
    edit_and_approve(instructor, owner, a, critical=True)
    learner = login_as("learner1")
    take(learner, course.modules[0]["test_id"], wrong=[a, b])
    own, theirs = mine(learner), about(instructor, "learner1")
    assert (own["audience"], own["effect"]) == ("learner", "suggestion_only")
    assert (theirs["audience"], theirs["effect"]) == ("instructor", "flag_for_review")
    assert "review_modules" in own and "flags" not in own
    assert "flags" in theirs and "review_modules" not in theirs and "weak_topics" not in theirs
    assert theirs["flags"][0]["critical_misses"] == 1  # only the first question is critical
    assert "critical_misses" not in own["weak_topics"][0]
    assert own["automatic_sequence_change"] == theirs["automatic_sequence_change"] == "off"
    assert own["generated_at"] and theirs["generated_at"]


def test_prn09_each_audience_reaches_only_its_own_output(course, login_as):
    learner, instructor = login_as("learner1"), login_as("instructor1")
    assert learner.get(f"/v1/learners/{ID['learner1']}/recommendations").status_code == 403
    assert instructor.get("/v1/me/recommendations").status_code == 403
    admin = login_as("admin1")  # PRN-09: the administrator reads neither output
    assert admin.get(f"/v1/learners/{ID['learner1']}/recommendations").status_code == 403
    assert admin.get("/v1/me/recommendations").status_code == 403
    assert login_as("owner1").get("/v1/me/recommendations").status_code == 403


def test_lrn04_no_output_changes_a_learning_path(instructor, course, login_as):
    learner = login_as("learner1")
    a, b, _ = course.questions[0]
    take(learner, course.modules[0]["test_id"], wrong=[a, b])

    def state():
        return (
            learner.get(f"/v1/courses/{course.id}/progress").json(),
            learner.get("/v1/catalog/courses").json(),
            instructor.get(f"/v1/courses/{course.id}").json(),
        )

    before = state()
    assert mine(learner)["weak_topics"] and about(instructor, "learner1")["flags"]
    assert instructor.get(f"/v1/groups/{ALPHA}/dashboard").status_code == 200
    assert state() == before

    # The module reads data and nothing else: every route in it is a GET.
    routes = [r for r in router.routes if isinstance(r, APIRoute)]
    assert routes and all(r.methods == {"GET"} for r in routes)


def test_lrn04_the_recommendations_are_never_cached(instructor, course, login_as):
    own = login_as("learner1").get("/v1/me/recommendations")
    theirs = instructor.get(f"/v1/learners/{ID['learner1']}/recommendations")
    assert own.headers["cache-control"] == theirs.headers["cache-control"] == "no-store"
    assert login_as("learner1").get("/v1/me/recommendations?lang=xx").status_code == 422


# --- the retired lesson model (#171) -----------------------------------------------------------


def test_lrn03_the_recommendations_hold_no_lesson_level_field(instructor, course, login_as):
    a, b, _ = course.questions[0]
    learner = login_as("learner1")
    take(learner, course.modules[0]["test_id"], wrong=[a, b])
    own = mine(learner)
    assert own["review_modules"] == [module_ref(course, 0)]
    assert "review_lessons" not in own
    assert "lessons" not in own["weak_topics"][0]
    flag = about(instructor, "learner1")["flags"][0]
    assert flag["modules"] == [module_ref(course, 0)] and "lessons" not in flag
