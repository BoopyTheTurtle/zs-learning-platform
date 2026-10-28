"""ANA-07, NFR-12, LRN-03, LRN-04, SEC-19: the instructor dashboard and the recommendations.

Content comes from the quiz fixture (lesson 8.1, questions 01 to 08, one topic tag each; 01 and 05
share tag-a). Seeded users: instructor1 leads group Alpha (learner1, learner2, learner4);
instructor2 leads group Bravo (learner3, learner4).
"""

import datetime as dt
import time
import uuid

from fastapi.routing import APIRoute
from sqlalchemy import func, insert, select

from app.quiz_tables import lesson_progress, quiz_answers, quiz_attempts
from app.routes_dashboard import router
from app.seed import ALPHA, BRAVO, DEMO_USERS

# The quiz fixtures: `world` loads the content, `make_world` sets the rules and settings.
# They are used as test arguments, which ruff reads as redefinitions.
# ruff: noqa: F811
from tests.test_quiz_api import make_world, start, submit, world  # noqa: F401

ID = {u.username: u.id for u in DEMO_USERS}
WINDOW_SECONDS = 10  # NFR-12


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


def dashboard(client, group=ALPHA, **query):
    return client.get(f"/v1/groups/{group}/dashboard", params={"lang": "en", **query})


def learner_row(body, username):
    return next(x for x in body["learners"] if x["id"] == ID[username])


# --- the most-missed list ----------------------------------------------------------------------


def test_ana07_the_most_missed_list_ranks_on_seeded_data(world, login_as):
    engine = world.engine
    # Alpha: q-01 wrong 3 of 3; q-03 wrong 3 of 4; q-02 wrong 2 of 2; q-04 wrong 1 of 3.
    seed_attempt(engine, "learner1", {"q-8.1-01": False, "q-8.1-02": False, "q-8.1-03": False})
    seed_attempt(engine, "learner2", {"q-8.1-01": False, "q-8.1-02": False, "q-8.1-04": True})
    seed_attempt(engine, "learner4", {"q-8.1-01": False, "q-8.1-03": True, "q-8.1-04": True})
    seed_attempt(engine, "learner4", {"q-8.1-03": False, "q-8.1-04": False}, number=2)
    seed_attempt(engine, "learner2", {"q-8.1-03": False}, number=2)
    # Bravo only: it must not reach Alpha's list however often it is missed.
    for number in range(1, 6):
        seed_attempt(engine, "learner3", {"q-8.1-05": False}, number=number)

    body = dashboard(login_as("instructor1")).json()

    ranked = [
        (q["question_id"], q["misses"], q["answers"], q["miss_rate_percent"])
        for q in body["most_missed"]
    ]
    # Most misses first; q-01 and q-03 tie on 3 misses, and the higher miss rate wins.
    assert ranked == [
        ("q-8.1-01", 3, 3, 100),
        ("q-8.1-03", 3, 4, 75),
        ("q-8.1-02", 2, 2, 100),
        ("q-8.1-04", 1, 3, 33),
    ]
    top = body["most_missed"][0]
    assert top["lesson_id"] == "8.1" and top["critical"] is True
    assert top["text"].startswith("FIXTURE")


def test_ana07_only_wrong_answers_of_submitted_attempts_count(world, login_as):
    seed_attempt(world.engine, "learner1", {"q-8.1-02": None, "q-8.1-03": True})
    start(login_as("learner2"))  # an open attempt: its answers are not graded yet
    body = dashboard(login_as("instructor1")).json()
    assert [q["question_id"] for q in body["most_missed"]] == ["q-8.1-02"]  # unanswered = wrong
    assert body["summary"]["answers"] == 2 and body["summary"]["misses"] == 1
    assert learner_row(body, "learner2")["answers"] == 0


def test_ana07_the_limit_cuts_the_list_and_is_bounded(world, login_as):
    seed_attempt(world.engine, "learner1", {f"q-8.1-0{n}": False for n in range(1, 5)})
    instructor = login_as("instructor1")
    assert len(dashboard(instructor, limit=2).json()["most_missed"]) == 2
    assert dashboard(instructor, limit=0).status_code == 422
    assert dashboard(instructor, limit=51).status_code == 422
    assert dashboard(instructor, lang="xx").status_code == 422


def test_ana07_every_learner_shows_by_pseudonymous_id_with_progress(world, login_as):
    seed_attempt(world.engine, "learner1", {"q-8.1-01": True, "q-8.1-02": False})
    with world.engine.begin() as conn:
        conn.execute(
            insert(lesson_progress).values(
                learner_id=ID["learner1"], lesson_id="8.1", status="passed", attempts=1
            )
        )
    body = dashboard(login_as("instructor1")).json()
    assert body["group"] == {"id": ALPHA, "label": "Demo group Alpha"}
    assert [x["id"] for x in body["learners"]] == sorted(
        ID[u] for u in ("learner1", "learner2", "learner4")
    )
    one = learner_row(body, "learner1")
    assert (one["lessons_passed"], one["answers"], one["misses"]) == (1, 2, 1)
    assert one["lessons_total"] == 2 and one["last_answer_at"]
    assert learner_row(body, "learner2")["last_answer_at"] is None
    assert not {"username", "name", "password_hash"} & set(one)


# --- the update window -------------------------------------------------------------------------


def test_nfr12_a_new_answer_reaches_the_dashboard_within_10_seconds(world, login_as):
    instructor, learner = login_as("instructor1"), login_as("learner1")
    before = dashboard(instructor).json()
    assert before["summary"]["answers"] == 0 and before["most_missed"] == []

    attempt = start(learner).json()
    missed = attempt["questions"][0]["id"]
    sent = time.monotonic()
    assert submit(learner, attempt, wrong=[missed]).status_code == 200

    while True:  # what the page does: ask again until the answer shows
        body = dashboard(instructor).json()
        elapsed = time.monotonic() - sent
        if body["summary"]["answers"] == len(attempt["questions"]) or elapsed > WINDOW_SECONDS:
            break
        time.sleep(0.25)

    assert elapsed < WINDOW_SECONDS
    assert body["summary"]["misses"] == 1
    assert [q["question_id"] for q in body["most_missed"]] == [missed]
    assert learner_row(body, "learner1")["answers"] == len(attempt["questions"])


def test_nfr12_the_dashboard_is_never_cached(world, login_as):
    response = dashboard(login_as("instructor1"))
    assert response.headers["cache-control"] == "no-store"


# --- group scope -------------------------------------------------------------------------------


def test_sec19_an_instructor_sees_only_their_groups_learners_and_answers(world, login_as):
    seed_attempt(world.engine, "learner1", {"q-8.1-01": False})
    seed_attempt(world.engine, "learner3", {"q-8.1-02": False})
    alpha = dashboard(login_as("instructor1"), ALPHA).json()
    bravo = dashboard(login_as("instructor2"), BRAVO).json()
    assert ID["learner3"] not in {x["id"] for x in alpha["learners"]}
    assert [q["question_id"] for q in alpha["most_missed"]] == ["q-8.1-01"]
    assert ID["learner1"] not in {x["id"] for x in bravo["learners"]}
    assert [q["question_id"] for q in bravo["most_missed"]] == ["q-8.1-02"]
    # learner4 sits in both groups, so both instructors may see them.
    assert ID["learner4"] in {x["id"] for x in alpha["learners"]}
    assert ID["learner4"] in {x["id"] for x in bravo["learners"]}


def test_sec19_another_groups_dashboard_answers_like_one_that_does_not_exist(world, login_as):
    seed_attempt(world.engine, "learner1", {"q-8.1-01": False})
    other = dashboard(login_as("instructor2"), ALPHA)
    missing = dashboard(login_as("instructor2"), "grp-nonexistent")
    assert other.status_code == missing.status_code == 404
    assert other.json() == missing.json()


def test_sec19_a_learner_and_other_roles_are_refused(world, login_as):
    assert dashboard(login_as("learner1")).status_code == 403
    assert dashboard(login_as("owner1")).status_code == 403
    assert dashboard(login_as("admin1"), BRAVO).status_code == 403  # PRN-09: access only
    assert dashboard(login_as("admin1"), ALPHA).status_code == 403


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


def test_lrn03_the_dashboard_lists_weak_topics_per_learner(world, login_as):
    two_misses_on_tag_a(world.engine)
    seed_attempt(world.engine, "learner2", {"q-8.1-01": False})
    body = dashboard(login_as("instructor1")).json()
    assert learner_row(body, "learner1")["weak_topics"] == ["tag-a"]
    assert learner_row(body, "learner2")["weak_topics"] == []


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
    dashboard(instructor)
    assert state() == before

    # The module reads data and nothing else: every route in it is a GET.
    routes = [r for r in router.routes if isinstance(r, APIRoute)]
    assert routes and all(r.methods == {"GET"} for r in routes)
