"""LRN-01, LRN-05, PRN-07, SEC-19: the practice level, its rule, and who sets it (#226)."""

import pytest
from sqlalchemy import text

from app.config import Settings, get_settings
from app.seed import ALPHA, BRAVO
from tests import courses_helpers
from tests.conftest import PASSWORD, SECRET
from tests.courses_helpers import ID
from tests.questions_helpers import (
    add_module,
    approved_question,
    free_text_body,
    make_course,
    publish,
    question_body,
)
from tests.test_module_tests_api import module_progress, right, start, submit
from tests.test_practice_api import answer, ids, practise

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def module(instructor, owner, core_engine):
    """A module of a published course for both groups, with no approved question. An instructor
    assigns only their own groups, so the row for Bravo goes straight into the table."""
    course = make_course(instructor, groups=(ALPHA,))
    with core_engine.begin() as conn:
        conn.execute(
            text("INSERT INTO core.learning_course_groups (course_id, group_id) VALUES (:c, :g)"),
            {"c": course["id"], "g": BRAVO},
        )
    made = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    for seeded in instructor.get(f"/v1/modules/{made['id']}/questions").json():
        assert owner.post(f"/v1/questions/{seeded['id']}/withdraw").status_code == 200
    return made


@pytest.fixture
def bank(instructor, owner, module):
    """Six approved questions at each level; option `a` is right in each."""
    return {
        level: [
            approved_question(instructor, owner, module, question_body(module, level=level))["id"]
            for _ in range(6)
        ]
        for level in (1, 2, 3)
    }


def events(engine, action, target, module):
    """The audit entries of one action and target in this course, oldest first: the log
    outlives a test."""
    with engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT actor, detail FROM core.audit_log"
                " WHERE action = :a AND target = :t AND detail->>'course_id' = :c ORDER BY seq"
            ),
            {"a": action, "t": target, "c": module["course_id"]},
        )
        return [{"actor": r.actor, "detail": r.detail} for r in rows]


def level_of(client, module, expect=200):
    response = client.get(f"/v1/courses/{module['course_id']}/level")
    assert response.status_code == expect, response.text
    return response.json()


def set_own(client, module, level, expect=200):
    response = client.put(f"/v1/courses/{module['course_id']}/level", json={"level": level})
    assert response.status_code == expect, response.text
    return response.json()


def learner_url(module, username="learner1"):
    return f"/v1/learners/{ID[username]}/courses/{module['course_id']}/level"


def floor_url(module, group=ALPHA):
    return f"/v1/groups/{group}/courses/{module['course_id']}/level-floor"


def answer_at(learner, module, bank, level, choices):
    """One practice session of 18 questions; answer `len(choices)` questions of `level` with the
    options in `choices`, in order, and close the session. Returns the feedbacks."""
    attempt = practise(learner, module, count=18)
    at_level = [q for q in ids(attempt) if q in bank[level]]
    feedback = [answer(learner, attempt, q, [c]) for q, c in zip(at_level, choices, strict=False)]
    if feedback[-1]["state"] == "open":
        submit(learner, attempt, {})
    return feedback


# --- the level and the rule ----------------------------------------------------------------


def test_lrn01_a_learner_starts_at_level_one(module, login_as):
    body = level_of(login_as("learner1"), module)

    assert body == {
        "course_id": module["course_id"],
        "learner_id": ID["learner1"],
        "level": 1,
        "source": "default",
        "own_level": 1,
        "instructor_level": None,
        "instructor_set_by": None,
        "group_floor": None,
        "locked": False,
        "updated_at": None,
    }


def test_lrn05_three_right_answers_in_a_row_at_the_level_raise_it(module, bank, login_as):
    learner = login_as("learner1")

    feedback = answer_at(learner, module, bank, 1, "aaa")

    assert [f["level"] for f in feedback] == [1, 1, 2]
    body = level_of(learner, module)
    assert (body["level"], body["own_level"], body["source"]) == (2, 2, "rule")
    assert body["updated_at"] is not None


def test_lrn05_three_misses_in_a_row_at_the_level_lower_it(module, bank, login_as):
    learner = login_as("learner1")
    set_own(learner, module, 3)

    feedback = answer_at(learner, module, bank, 3, "bbb")

    assert [f["level"] for f in feedback] == [3, 3, 2]
    assert level_of(learner, module)["source"] == "rule"


def test_lrn05_a_broken_run_and_another_levels_questions_move_nothing(module, bank, login_as):
    learner = login_as("learner1")

    assert [f["level"] for f in answer_at(learner, module, bank, 1, "aabaa")] == [1] * 5
    # Right answers above the learner's level belong to no run.
    assert [f["level"] for f in answer_at(learner, module, bank, 2, "aaa")] == [1] * 3
    assert level_of(learner, module)["source"] == "default"


def test_lrn05_a_run_continues_across_practice_sessions(module, bank, login_as):
    learner = login_as("learner1")
    assert [f["level"] for f in answer_at(learner, module, bank, 1, "aa")] == [1, 1]

    assert [f["level"] for f in answer_at(learner, module, bank, 1, "a")] == [2]


def test_lrn05_the_level_never_leaves_one_to_three(module, bank, login_as):
    learner = login_as("learner1")
    assert [f["level"] for f in answer_at(learner, module, bank, 1, "bbbbbb")] == [1] * 6

    set_own(learner, module, 3)
    assert [f["level"] for f in answer_at(learner, module, bank, 3, "aaaaaa")] == [3] * 6


def test_lrn05_the_run_lengths_are_settings(module, bank, login_as, db_app):
    db_app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET,
        dev_user_password=PASSWORD,
        practice_level_up_run=2,
        practice_level_down_run=1,
    )
    learner = login_as("learner1")

    assert [f["level"] for f in answer_at(learner, module, bank, 1, "aa")] == [1, 2]
    assert [f["level"] for f in answer_at(learner, module, bank, 2, "b")] == [1]


def test_lrn05_an_answer_that_awaits_a_grade_belongs_to_no_run_and_breaks_none(
    instructor, owner, module, bank, login_as
):
    waiting = approved_question(instructor, owner, module, free_text_body(module, level=1))["id"]
    learner = login_as("learner1")
    attempt = practise(learner, module, count=20)
    at_level = [q for q in ids(attempt) if q in bank[1]]

    assert answer(learner, attempt, at_level[0], ["a"])["level"] == 1
    assert answer(learner, attempt, waiting, "Pārbaudu drošību.")["level"] == 1
    assert answer(learner, attempt, at_level[1], ["a"])["level"] == 1
    assert answer(learner, attempt, at_level[2], ["a"])["level"] == 2


def test_lrn01_practice_draws_at_the_learners_level(module, bank, login_as):
    learner = login_as("learner1")
    set_own(learner, module, 2)

    attempt = practise(learner, module, count=9)

    assert set(ids(attempt)[:6]) == set(bank[2]) and set(ids(attempt)[6:]) <= set(bank[3])
    assert [q["reason"] for q in attempt["questions"]] == ["your_level"] * 6 + ["stretch"] * 3


# --- the learner sets it -------------------------------------------------------------------


def test_lrn05_a_learner_sets_their_own_level_without_an_audit_event(module, login_as, core_engine):
    learner = login_as("learner1")

    body = set_own(learner, module, 3)

    assert (body["level"], body["own_level"], body["source"]) == (3, 3, "learner")
    assert level_of(learner, module) == body
    assert level_of(login_as("learner2"), module)["level"] == 1  # each learner has their own
    assert events(core_engine, "level.set", ID["learner1"], module) == []


@pytest.mark.parametrize("level", [0, 4, None, "2"])
def test_lrn05_a_level_outside_one_to_three_is_refused(module, login_as, level):
    set_own(login_as("learner1"), module, level, expect=422)


def test_lrn05_setting_the_level_starts_a_new_run(module, bank, login_as):
    learner = login_as("learner1")
    answer_at(learner, module, bank, 1, "aa")
    set_own(learner, module, 1)

    assert [f["level"] for f in answer_at(learner, module, bank, 1, "aa")] == [1, 1]


def test_sec19_the_level_is_for_learners_who_see_the_course(instructor, owner, login_as, catalog):
    course = make_course(instructor, groups=(ALPHA,))
    module = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])

    level_of(login_as("learner3"), module, expect=404)  # group Bravo
    set_own(login_as("learner3"), module, 2, expect=404)
    level_of(instructor, module, expect=403)
    set_own(login_as("admin1"), module, 2, expect=403)


# --- the instructor sets it ----------------------------------------------------------------


def test_prn07_an_instructors_value_wins_until_cleared_and_each_change_is_audited(
    module, bank, login_as, instructor, core_engine
):
    learner = login_as("learner1")
    set_own(learner, module, 2)

    put = instructor.put(learner_url(module), json={"level": 3})

    assert put.status_code == 200, put.text
    body = put.json()
    assert (body["level"], body["own_level"], body["source"]) == (3, 2, "instructor")
    assert (body["instructor_level"], body["instructor_set_by"], body["locked"]) == (
        3,
        ID["instructor1"],
        True,
    )
    assert level_of(learner, module) == body == instructor.get(learner_url(module)).json()
    # The learner cannot change it, and the rule does not move it.
    refused = learner.put(f"/v1/courses/{module['course_id']}/level", json={"level": 1})
    assert (refused.status_code, refused.json()["code"]) == (409, "level_locked")
    assert [f["level"] for f in answer_at(learner, module, bank, 3, "bbb")] == [3] * 3

    assert instructor.put(learner_url(module), json={"level": 1}).json()["level"] == 1
    cleared = instructor.delete(learner_url(module))
    assert cleared.status_code == 204
    assert instructor.delete(learner_url(module)).status_code == 204  # nothing to clear
    body = level_of(learner, module)
    assert (body["level"], body["source"], body["locked"]) == (2, "learner", False)
    assert body["instructor_level"] is None and body["instructor_set_by"] is None

    target = ID["learner1"]
    course = module["course_id"]
    assert events(core_engine, "level.set", target, module) == [
        {"actor": ID["instructor1"], "detail": {"course_id": course, "from": None, "to": 3}},
        {"actor": ID["instructor1"], "detail": {"course_id": course, "from": 3, "to": 1}},
    ]
    assert events(core_engine, "level.clear", target, module) == [
        {"actor": ID["instructor1"], "detail": {"course_id": course, "from": 1}}
    ]


def test_sec19_an_instructor_of_another_group_gets_404(module, login_as, core_engine):
    other = login_as("instructor2")  # instructs Bravo; learner1 is in Alpha

    assert other.get(learner_url(module)).status_code == 404
    assert other.put(learner_url(module), json={"level": 3}).status_code == 404
    assert other.delete(learner_url(module)).status_code == 404
    assert other.get(floor_url(module)).status_code == 404
    assert other.put(floor_url(module), json={"level": 2}).status_code == 404
    assert other.delete(floor_url(module)).status_code == 404
    assert level_of(login_as("learner1"), module)["level"] == 1
    assert events(core_engine, "level.set", ID["learner1"], module) == []


def test_sec19_a_course_outside_the_shared_group_is_404(instructor, owner, login_as, catalog):
    other = login_as("instructor2")
    course = make_course(other, groups=(BRAVO,))
    module = add_module(other, course["id"])
    publish(other, owner, course["id"])

    # instructor1 shares Alpha with learner4, and the course belongs to Bravo only.
    assert instructor.get(learner_url(module, "learner4")).status_code == 404
    assert instructor.put(learner_url(module, "learner4"), json={"level": 2}).status_code == 404
    assert instructor.get(floor_url(module, ALPHA)).status_code == 404


def test_sec19_learners_and_administrators_get_403_on_the_instructor_routes(module, login_as):
    for client in (login_as("learner1"), login_as("admin1")):
        assert client.get(learner_url(module)).status_code == 403
        assert client.put(learner_url(module), json={"level": 2}).status_code == 403
        assert client.delete(learner_url(module)).status_code == 403
        assert client.get(floor_url(module)).status_code == 403
        assert client.put(floor_url(module), json={"level": 2}).status_code == 403
        assert client.delete(floor_url(module)).status_code == 403


# --- the group floor -----------------------------------------------------------------------


def test_prn07_a_group_floor_lifts_the_level_and_is_audited(
    module, bank, login_as, instructor, core_engine
):
    learner = login_as("learner1")
    assert instructor.get(floor_url(module)).json() == {
        "group_id": ALPHA,
        "course_id": module["course_id"],
        "level": None,
        "set_by": None,
        "set_at": None,
    }

    put = instructor.put(floor_url(module), json={"level": 2})

    assert put.status_code == 200, put.text
    floor = put.json()
    assert (floor["level"], floor["set_by"]) == (2, ID["instructor1"]) and floor["set_at"]
    body = level_of(learner, module)
    assert (body["level"], body["own_level"], body["group_floor"], body["source"]) == (
        2,
        1,
        2,
        "group_floor",
    )
    assert level_of(login_as("learner3"), module)["group_floor"] is None  # Bravo has no floor
    # A learner cannot go under the floor, and neither does the rule.
    refused = learner.put(f"/v1/courses/{module['course_id']}/level", json={"level": 1})
    assert (refused.status_code, refused.json()["code"]) == (409, "below_floor")
    assert [f["level"] for f in answer_at(learner, module, bank, 2, "bbb")] == [2] * 3
    assert set_own(learner, module, 3)["source"] == "learner"

    # An instructor's value still wins over the floor.
    assert instructor.put(learner_url(module), json={"level": 1}).json()["level"] == 1
    assert instructor.delete(learner_url(module)).status_code == 204

    assert instructor.delete(floor_url(module)).status_code == 204
    assert instructor.delete(floor_url(module)).status_code == 204
    assert instructor.get(floor_url(module)).json()["level"] is None
    course = module["course_id"]
    assert events(core_engine, "level.floor", ALPHA, module) == [
        {"actor": ID["instructor1"], "detail": {"course_id": course, "from": None, "to": 2}},
        {"actor": ID["instructor1"], "detail": {"course_id": course, "from": 2, "to": None}},
    ]


def test_prn07_the_highest_floor_among_a_learners_groups_applies(module, login_as, instructor):
    assert instructor.put(floor_url(module, ALPHA), json={"level": 2}).status_code == 200
    bravo = login_as("instructor2").put(floor_url(module, BRAVO), json={"level": 3})
    assert bravo.status_code == 200, bravo.text

    assert level_of(login_as("learner4"), module)["group_floor"] == 3  # in both groups
    assert level_of(login_as("learner1"), module)["group_floor"] == 2
    # The level is one value, whoever reads it.
    assert instructor.get(learner_url(module, "learner4")).json()["level"] == 3


# --- what the level leaves alone -----------------------------------------------------------


def test_prn07_no_level_changes_a_graded_test_or_progress(module, bank, login_as, instructor):
    learner = login_as("learner1")
    before = start(learner, module)
    submit(learner, before, right(before))
    progress = module_progress(learner, module, module["course_id"])

    set_own(learner, module, 3)
    assert instructor.put(floor_url(module), json={"level": 2}).status_code == 200
    assert instructor.put(learner_url(module), json={"level": 3}).status_code == 200

    after = start(learner, module)
    assert sorted(ids(after)) == sorted(ids(before)) and len(ids(after)) == 18
    assert all(
        set(q) == {"id", "version", "type", "text", "options", "answer_max_chars"}
        for q in after["questions"]
    )
    assert module_progress(learner, module, module["course_id"]) == progress
