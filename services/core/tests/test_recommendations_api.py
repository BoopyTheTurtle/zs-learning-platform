"""LRN-03, LRN-04, PRN-09, SEC-19: the recommendations, still on the lesson model until #181.

The group dashboard moved to the database courses (#180): its tests are in
`test_group_dashboard_api.py`.

Content comes from the quiz fixture (lesson 8.1, questions 01 to 08, one topic tag each; 01 and 05
share tag-a). Seeded users: instructor1 leads group Alpha (learner1, learner2, learner4);
instructor2 leads group Bravo (learner3, learner4).
"""

import datetime as dt
import uuid

from fastapi.routing import APIRoute
from sqlalchemy import func, insert, select

from app.quiz_tables import lesson_progress, quiz_answers, quiz_attempts
from app.routes_dashboard import router
from app.seed import ALPHA, DEMO_USERS

# The quiz fixtures: `world` loads the content, `make_world` sets the rules and settings.
# They are used as test arguments, which ruff reads as redefinitions.
# ruff: noqa: F811
from tests.test_quiz_api import make_world, world  # noqa: F401

ID = {u.username: u.id for u in DEMO_USERS}


def seed_attempt(engine, learner: str, outcome: dict[str, bool | None], *, number: int = 1):
    """One submitted attempt at lesson 8.1. `outcome` maps question ID to right, wrong, or None.

    None is a question left unanswered, which the grader counts as wrong.
    """
    attempt_id = uuid.uuid4()
    now = dt.datetime.now(dt.UTC)
    wrong = sum(1 for right in outcome.values() if not right)
    with engine.begin() as conn:
        conn.execute(
            insert(quiz_attempts).values(
                id=attempt_id,
                learner_id=ID[learner],
                lesson_id="8.1",
                lesson_version=1,
                kind="first",
                number=number,
                submitted_at=now,
                correct_count=len(outcome) - wrong,
                total_count=len(outcome),
                critical_missed=0,
                passed=wrong == 0,
                rules={},
            )
        )
        conn.execute(
            insert(quiz_answers),
            [
                {
                    "attempt_id": attempt_id,
                    "question_id": question,
                    "position": position,
                    "learner_id": ID[learner],
                    "lesson_id": "8.1",
                    "lesson_version": 1,
                    "question_version": 1,
                    "is_correct": bool(right),
                    "answered_at": None if right is None else now,
                }
                for position, (question, right) in enumerate(outcome.items(), start=1)
            ],
        )


# --- group scope -------------------------------------------------------------------------------


def test_sec19_an_instructor_cannot_read_a_foreign_learners_recommendation(world, login_as):
    seed_attempt(world.engine, "learner3", {"q-8.1-01": False})
    instructor = login_as("instructor1")  # leads Alpha; learner3 sits in Bravo only
    assert instructor.get(f"/v1/learners/{ID['learner3']}/recommendations").status_code == 404
    assert instructor.get(f"/v1/learners/{ID['learner1']}/recommendations").status_code == 200


# --- weak topics (R7) and the recommendations --------------------------------------------------


def two_misses_on_tag_a(engine, learner="learner1"):
    seed_attempt(engine, learner, {"q-8.1-01": False})  # tag-a
    seed_attempt(engine, learner, {"q-8.1-05": False}, number=2)  # tag-a again


def test_lrn03_a_topic_missed_twice_joins_the_weak_list(world, login_as):
    seed_attempt(world.engine, "learner1", {"q-8.1-01": False, "q-8.1-02": False})
    once = login_as("learner1").get("/v1/me/recommendations?lang=en").json()
    assert once["weak_topics"] == []  # one miss on tag-a and one on tag-b

    seed_attempt(world.engine, "learner1", {"q-8.1-05": False}, number=2)
    twice = login_as("learner1").get("/v1/me/recommendations?lang=en").json()
    assert [(w["topic"], w["misses"], w["answers"]) for w in twice["weak_topics"]] == [
        ("tag-a", 2, 2)
    ]
    assert [x["id"] for x in twice["review_lessons"]] == ["8.1"]


def test_lrn03_a_right_answer_does_not_count_and_the_threshold_is_configuration(
    make_world, login_as
):
    world = make_world(weak_topic_misses=3)
    two_misses_on_tag_a(world.engine)
    seed_attempt(world.engine, "learner2", {"q-8.1-01": False, "q-8.1-05": True})
    assert login_as("learner1").get("/v1/me/recommendations").json()["weak_topics"] == []
    seed_attempt(world.engine, "learner1", {"q-8.1-01": False}, number=3)
    recommendation = login_as("learner1").get("/v1/me/recommendations").json()
    assert recommendation["threshold"] == 3
    assert [w["topic"] for w in recommendation["weak_topics"]] == ["tag-a"]


def test_lrn04_learner_and_instructor_get_separate_outputs(world, login_as):
    two_misses_on_tag_a(world.engine)
    mine = login_as("learner1").get("/v1/me/recommendations?lang=en").json()
    theirs = (
        login_as("instructor1").get(f"/v1/learners/{ID['learner1']}/recommendations?lang=en").json()
    )
    assert (mine["audience"], mine["effect"]) == ("learner", "suggestion_only")
    assert (theirs["audience"], theirs["effect"]) == ("instructor", "flag_for_review")
    assert "review_lessons" in mine and "flags" not in mine
    assert "flags" in theirs and "review_lessons" not in theirs
    assert [f["topic"] for f in theirs["flags"]] == ["tag-a"]
    assert theirs["flags"][0]["critical_misses"] == 1  # q-01 is critical
    assert mine["automatic_sequence_change"] == theirs["automatic_sequence_change"] == "off"


def test_lrn04_each_audience_reaches_only_its_own_output(world, login_as):
    learner, instructor = login_as("learner1"), login_as("instructor1")
    assert learner.get(f"/v1/learners/{ID['learner1']}/recommendations").status_code == 403
    assert instructor.get("/v1/me/recommendations").status_code == 403
    admin = login_as("admin1")  # PRN-09: the administrator reads neither output
    assert admin.get(f"/v1/learners/{ID['learner1']}/recommendations").status_code == 403
    assert admin.get("/v1/me/recommendations").status_code == 403
    # Another learner's ID looks like an ID that does not exist.
    other = login_as("learner2").get(f"/v1/learners/{ID['learner1']}/recommendations")
    assert other.status_code == 404


def test_lrn04_no_output_changes_a_learning_path(world, login_as):
    two_misses_on_tag_a(world.engine)
    learner, instructor = login_as("learner1"), login_as("instructor1")

    def state():
        with world.engine.connect() as conn:
            rows = conn.execute(select(func.count()).select_from(lesson_progress)).scalar_one()
        return rows, learner.get("/v1/me/progress").json()

    before = state()
    learner.get("/v1/me/recommendations")
    instructor.get(f"/v1/learners/{ID['learner1']}/recommendations")
    instructor.get(f"/v1/groups/{ALPHA}/dashboard")
    assert state() == before

    # The module reads data and nothing else: every route in it is a GET.
    routes = [r for r in router.routes if isinstance(r, APIRoute)]
    assert routes and all(r.methods == {"GET"} for r in routes)
