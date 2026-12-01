"""LRN-01, LRN-04, LRN-09, CNT-03, SCN-06, SEC-19, PRN-07: practice outside graded tests (#225)."""

import pytest
from sqlalchemy import text

from app.gateway_client import get_gateway
from app.page_text_client import get_page_texts
from app.seed import ALPHA
from tests import courses_helpers
from tests.ai_grading_helpers import CASES, FakeGateway, FakePages
from tests.courses_helpers import ID
from tests.questions_helpers import (
    add_module,
    approved_question,
    free_text_body,
    make_course,
    publish,
    question_body,
    write_question,
)
from tests.test_ai_grading_api import reply_on_page
from tests.test_module_tests_api import module_progress, right, start, submit, view_all

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

WEAK, PLAIN = "Žņaugs", "Drošība"


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def module(instructor, owner):
    """A module of a published course (group Alpha) with no approved question."""
    course = make_course(instructor)
    made = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    for seeded in instructor.get(f"/v1/modules/{made['id']}/questions").json():
        assert owner.post(f"/v1/questions/{seeded['id']}/withdraw").status_code == 200
    return made


@pytest.fixture
def five(instructor, owner, module):
    """Five approved single-choice questions: option `a` is right in each."""
    return [approved_question(instructor, owner, module) for _ in range(5)]


def practise(learner, module, expect=201, **body):
    response = learner.post(f"/v1/modules/{module['id']}/practice-attempts", json=body or None)
    assert response.status_code == expect, response.text
    return response.json()


def practise_course(learner, course_id, expect=201, **body):
    response = learner.post(f"/v1/courses/{course_id}/practice-attempts", json=body or None)
    assert response.status_code == expect, response.text
    return response.json()


def answer(learner, attempt, question_id, chosen, expect=201):
    body = {"question_id": question_id}
    body |= {"text": chosen} if isinstance(chosen, str) else {"option_ids": chosen}
    response = learner.post(f"/v1/test-attempts/{attempt['id']}/answers", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def ids(attempt):
    return [q["id"] for q in attempt["questions"]]


def reasons(attempt):
    return {q["id"]: q["reason"] for q in attempt["questions"]}


# --- the attempt ---------------------------------------------------------------------------


def test_lrn01_a_practice_attempt_is_its_own_kind_and_shows_no_answer(five, module, login_as):
    attempt = practise(login_as("learner1"), module)

    assert (attempt["kind"], attempt["test_id"], attempt["module_id"]) == (
        "practice",
        None,
        module["id"],
    )
    assert attempt["course_id"] == module["course_id"]
    assert (attempt["state"], attempt["number"], attempt["attempts_left"]) == ("open", 1, None)
    assert attempt["practice_answers"] == [] and "result" not in attempt
    assert len(attempt["questions"]) == 5
    for question in attempt["questions"]:
        assert set(question) == {
            "id",
            "version",
            "type",
            "text",
            "options",
            "answer_max_chars",
            "reason",
            "level",
        }
        assert "correct" not in str(question["options"])


def test_lrn01_practice_draws_the_default_count_or_the_count_asked(
    instructor, owner, module, login_as
):
    for _ in range(7):
        approved_question(instructor, owner, module)

    assert len(practise(login_as("learner1"), module)["questions"]) == 5
    assert len(practise(login_as("learner2"), module, count=2)["questions"]) == 2
    assert len(practise(login_as("learner4"), module, count=20)["questions"]) == 7


@pytest.mark.parametrize("count", [0, 21])
def test_lrn01_a_practice_count_outside_one_to_twenty_is_refused(five, module, login_as, count):
    practise(login_as("learner1"), module, expect=422, count=count)


def test_lrn01_a_second_start_resumes_the_open_practice_attempt(five, module, login_as):
    learner = login_as("learner1")
    first = practise(learner, module)

    assert practise(learner, module, expect=200, count=1)["id"] == first["id"]
    # A course-wide practice attempt is another attempt; the module one stays open.
    wide = practise_course(learner, module["course_id"])
    assert wide["id"] != first["id"] and (wide["module_id"], wide["number"]) == (None, 2)
    assert practise_course(learner, module["course_id"], expect=200)["id"] == wide["id"]
    assert practise(learner, module, expect=200)["id"] == first["id"]


def test_cnt03_a_draft_question_never_appears_in_practice(instructor, owner, module, login_as):
    approved = approved_question(instructor, owner, module)
    draft = write_question(instructor, module, question_body(module))

    attempt = practise(login_as("learner1"), module, count=20)
    assert ids(attempt) == [approved["id"]] and draft["id"] not in str(attempt)


def test_cnt03_practice_without_an_approved_question_is_404(module, login_as):
    practise(login_as("learner1"), module, expect=404)
    practise_course(login_as("learner1"), module["course_id"], expect=404)


def test_sec19_practice_is_for_learners_of_the_courses_groups(five, module, login_as, instructor):
    practise(instructor, module, expect=403)  # PRN-07: only a learner practises
    practise(login_as("owner1"), module, expect=403)
    practise(login_as("learner3"), module, expect=404)  # group Bravo does not see the course
    practise_course(login_as("learner3"), module["course_id"], expect=404)


def test_sec19_another_learners_practice_attempt_is_404(five, module, login_as):
    attempt = practise(login_as("learner1"), module)
    other = login_as("learner2")

    assert other.get(f"/v1/test-attempts/{attempt['id']}").status_code == 404
    answer(other, attempt, ids(attempt)[0], ["a"], expect=404)


# --- selection by rule ---------------------------------------------------------------------


@pytest.fixture
def levelled(instructor, owner, module):
    """Six questions: two on the topic WEAK at level 3, and one each at level 1, no level,
    level 2, and level 3 on the topic PLAIN."""

    def make(topic, level):
        body = question_body(module, topics=[topic], level=level)
        return approved_question(instructor, owner, module, body)["id"]

    return {
        "weak": [make(WEAK, 3), make(WEAK, 3)],
        "level1": make(PLAIN, 1),
        "unset": make(PLAIN, None),
        "level2": make(PLAIN, 2),
        "level3": make(PLAIN, 3),
    }


def miss_weak_topic(learner, module, levelled):
    """A module test with both WEAK questions wrong: the topic joins the weak list (R7)."""
    attempt = start(learner, module)
    choices = {q: ["b"] if q in levelled["weak"] else ["a"] for q in ids(attempt)}
    submit(learner, attempt, choices)


def test_lrn01_lrn04_the_draw_takes_weak_topics_then_the_level_then_one_level_up(
    module, levelled, login_as
):
    learner = login_as("learner1")
    miss_weak_topic(learner, module, levelled)

    attempt = practise(learner, module, count=5)

    drawn = ids(attempt)
    assert set(drawn[:2]) == set(levelled["weak"])
    assert set(drawn[2:4]) == {levelled["level1"], levelled["unset"]}
    assert drawn[4] == levelled["level2"]
    assert [q["reason"] for q in attempt["questions"]] == [
        "weak_topic",
        "weak_topic",
        "your_level",
        "your_level",
        "stretch",
    ]
    # A question with no level counts as level 1.
    assert {q["id"]: q["level"] for q in attempt["questions"]} == {
        levelled["weak"][0]: 3,
        levelled["weak"][1]: 3,
        levelled["level1"]: 1,
        levelled["unset"]: 1,
        levelled["level2"]: 2,
    }


def test_lrn01_without_a_weak_topic_the_draw_starts_at_the_learners_level(
    module, levelled, login_as
):
    attempt = practise(login_as("learner1"), module, count=3)

    assert set(ids(attempt)[:2]) == {levelled["level1"], levelled["unset"]}
    assert reasons(attempt)[levelled["level2"]] == "stretch"


def test_lrn01_the_remaining_questions_fill_a_short_draw_lowest_level_first(
    module, levelled, login_as
):
    attempt = practise(login_as("learner1"), module, count=20)

    assert len(ids(attempt)) == 6 and len(set(ids(attempt))) == 6
    assert set(ids(attempt)[3:]) == {*levelled["weak"], levelled["level3"]}
    assert [q["reason"] for q in attempt["questions"]] == [
        "your_level",
        "your_level",
        "stretch",
        "your_level",
        "your_level",
        "your_level",
    ]


def test_lrn01_a_question_answered_right_last_time_is_left_out_while_others_remain(
    module, levelled, login_as
):
    learner = login_as("learner1")
    first = practise(learner, module, count=2)
    assert set(ids(first)) == {levelled["level1"], levelled["unset"]}
    answer(learner, first, levelled["level1"], ["a"])
    answer(learner, first, levelled["unset"], ["b"])

    second = practise(learner, module, count=2)
    assert levelled["level1"] not in ids(second)
    assert ids(second) == [levelled["unset"], levelled["level2"]]
    submit(learner, second, {})

    # Too few others remain: the question comes back, last.
    third = practise(learner, module, count=20)
    assert third["number"] == 3 and len(ids(third)) == 6
    answer(learner, third, levelled["level1"], ["a"])
    submit(learner, third, {})
    fourth = practise(learner, module, count=20)
    assert len(ids(fourth)) == 6 and ids(fourth)[-1] == levelled["level1"]


def test_lrn01_course_practice_draws_from_every_module(instructor, owner, login_as):
    course = make_course(instructor)
    modules = [add_module(instructor, course["id"]) for _ in range(2)]
    made = {
        approved_question(instructor, owner, m, question_body(m, level=1))["id"] for m in modules
    }
    publish(instructor, owner, course["id"], questions=False)

    attempt = practise_course(login_as("learner1"), course["id"])
    assert set(ids(attempt)) == made
    assert (attempt["module_id"], attempt["course_id"]) == (None, course["id"])


# --- one answer at a time ------------------------------------------------------------------


def test_lrn01_an_answer_gets_its_feedback_at_once(five, module, login_as):
    learner = login_as("learner1")
    attempt = practise(learner, module)
    first, second = ids(attempt)[:2]

    feedback = answer(learner, attempt, first, ["b"])

    assert (feedback["state"], feedback["remaining"], feedback["level"]) == ("open", 4, 1)
    given = feedback["answer"]
    assert (given["question_id"], given["correct"]) == (first, False)
    assert given["answer"] == {"option_ids": ["b"]} and given["correct_option_ids"] == ["a"]
    assert given["explanation"] == "Vispirms drošība." and given["source"]["page"] == 2
    assert (given["grade"]["verdict"], given["grade"]["evaluated_by"]) == ("incorrect", "rule")
    assert answer(learner, attempt, second, ["a"])["answer"]["correct"] is True

    read = learner.get(f"/v1/test-attempts/{attempt['id']}").json()
    assert [a["question_id"] for a in read["practice_answers"]] == [first, second]
    assert read["state"] == "open" and "result" not in read


def test_lrn01_a_practice_answer_is_refused_twice_outside_the_attempt_and_misshapen(
    five, module, login_as, core_engine
):
    learner = login_as("learner1")
    attempt = practise(learner, module, count=2)
    first = ids(attempt)[0]
    outside = next(q["id"] for q in five if q["id"] not in ids(attempt))

    answer(learner, attempt, outside, ["a"], expect=422)
    answer(learner, attempt, first, ["a", "b"], expect=422)
    answer(learner, attempt, first, "teksts", expect=422)
    answer(learner, attempt, first, ["a"])
    again = learner.post(
        f"/v1/test-attempts/{attempt['id']}/answers",
        json={"question_id": first, "option_ids": ["b"]},
    )
    assert (again.status_code, again.json()["code"]) == (409, "already_answered")
    with core_engine.begin() as conn:
        stored = conn.execute(text("SELECT count(*) FROM core.learning_answers")).scalar()
    assert stored == 1


def test_lrn01_the_last_answer_closes_the_practice_attempt(five, module, login_as):
    learner = login_as("learner1")
    attempt = practise(learner, module, count=2)
    first, second = ids(attempt)

    assert answer(learner, attempt, first, ["a"])["state"] == "open"
    last = answer(learner, attempt, second, ["b"])
    assert (last["state"], last["remaining"]) == ("submitted", 0)

    closed = learner.post(
        f"/v1/test-attempts/{attempt['id']}/answers",
        json={"question_id": first, "option_ids": ["a"]},
    )
    assert (closed.status_code, closed.json()["code"]) == (409, "already_submitted")
    result = learner.get(f"/v1/test-attempts/{attempt['id']}").json()["result"]
    assert (result["kind"], result["test_id"], result["status"]) == ("practice", None, "final")
    assert (result["total"], result["correct"], result["score_percent"]) == (2, 1, 50)
    assert (result["passed"], result["pass_mark_percent"]) == (None, None)
    assert "module_progress" not in result
    # A new session starts once the last one is closed.
    assert practise(learner, module)["number"] == 2


def test_lrn01_a_graded_test_takes_no_single_answer(five, module, login_as):
    learner = login_as("learner1")
    attempt = start(learner, module)

    refused = learner.post(
        f"/v1/test-attempts/{attempt['id']}/answers",
        json={"question_id": ids(attempt)[0], "option_ids": ["a"]},
    )
    assert (refused.status_code, refused.json()["code"]) == (409, "not_practice")
    assert submit(learner, attempt, right(attempt))["score_percent"] == 100


def test_lrn01_submit_closes_practice_early_and_unanswered_questions_count_nowhere(
    five, module, login_as, core_engine
):
    learner = login_as("learner1")
    attempt = practise(learner, module)
    first, second = ids(attempt)[:2]
    answer(learner, attempt, first, ["a"])

    result = submit(learner, attempt, {second: ["b"]})

    assert (result["kind"], result["total"], result["correct"]) == ("practice", 2, 1)
    assert (result["score_percent"], result["passed"]) == (50, None)
    assert [a["question_id"] for a in result["answers"]] == [first, second]
    with core_engine.begin() as conn:
        stored = conn.execute(text("SELECT count(*) FROM core.learning_answers")).scalar()
    assert stored == 2
    submit(learner, attempt, {}, expect=409)


def test_lrn01_a_practice_attempt_closed_with_no_answer_has_no_score(five, module, login_as):
    learner = login_as("learner1")
    result = submit(learner, practise(learner, module), {})

    assert (result["total"], result["correct"], result["score_percent"]) == (0, 0, None)
    assert (result["status"], result["passed"], result["answers"]) == ("final", None, [])


def test_lrn01_submit_refuses_a_second_answer_to_a_practice_question(five, module, login_as):
    learner = login_as("learner1")
    attempt = practise(learner, module)
    first = ids(attempt)[0]
    answer(learner, attempt, first, ["a"])

    response = learner.post(
        f"/v1/test-attempts/{attempt['id']}/submit",
        json={"answers": [{"question_id": first, "option_ids": ["b"]}]},
    )
    assert (response.status_code, response.json()["code"]) == (409, "already_answered")
    assert learner.get(f"/v1/test-attempts/{attempt['id']}").json()["state"] == "open"


# --- what practice leaves alone ------------------------------------------------------------


def test_lrn09_practice_leaves_score_pass_state_progress_and_the_attempt_limit_unchanged(
    five, module, login_as, instructor
):
    learner = login_as("learner1")
    patched = instructor.patch(f"/v1/tests/{module['test_id']}", json={"max_attempts": 2})
    assert patched.status_code == 200, patched.text
    view_all(learner, module)
    attempt = start(learner, module)
    assert submit(learner, attempt, right(attempt, wrong=ids(attempt)[:2]))["passed"] is False
    before = module_progress(learner, module, module["course_id"])
    assert (before["test"]["attempts"], before["test"]["last_score_percent"]) == (1, 60)

    # Two practice sessions: one all right, one all wrong.
    for chosen in (["a"], ["b"]):
        practice = practise(learner, module)
        for question_id in ids(practice):
            answer(learner, practice, question_id, chosen)

    assert module_progress(learner, module, module["course_id"]) == before
    progress = learner.get(f"/v1/courses/{module['course_id']}/progress").json()
    assert (progress["modules_completed"], progress["rule_complete"]) == (0, False)
    # The limit of two still leaves one graded attempt.
    second = start(learner, module)
    assert (second["number"], second["attempts_left"]) == (2, 0)
    assert submit(learner, second, right(second))["module_progress"]["test"]["attempts"] == 2


def test_lrn04_practice_answers_count_for_weak_topics_and_not_on_the_dashboard(
    module, levelled, login_as, instructor
):
    learner = login_as("learner1")
    attempt = practise(learner, module, count=20)
    for question_id in ids(attempt):
        answer(learner, attempt, question_id, ["b"] if question_id in levelled["weak"] else ["a"])

    weak = learner.get("/v1/me/recommendations").json()["weak_topics"]
    assert [(w["topic"], w["misses"], w["answers"]) for w in weak] == [(WEAK, 2, 2)]
    flags = instructor.get(f"/v1/learners/{ID['learner1']}/recommendations").json()["flags"]
    assert [f["topic"] for f in flags] == [WEAK]

    board = instructor.get(f"/v1/groups/{ALPHA}/dashboard").json()
    row = next(x for x in board["learners"] if x["id"] == ID["learner1"])
    assert (row["answers"], row["misses"], row["last_answer_at"]) == (0, 0, None)
    assert row["weak_topics"] == [WEAK]  # the weak list follows rule R7
    assert board["most_missed"] == [] and board["summary"]["answers"] == 0


def test_lrn04_an_open_practice_attempt_counts_for_no_weak_topic(module, levelled, login_as):
    learner = login_as("learner1")
    attempt = practise(learner, module, count=20)
    for question_id in levelled["weak"]:
        answer(learner, attempt, question_id, ["b"])

    assert learner.get("/v1/me/recommendations").json()["weak_topics"] == []
    submit(learner, attempt, {})
    weak = learner.get("/v1/me/recommendations").json()["weak_topics"]
    assert [w["topic"] for w in weak] == [WEAK]


# --- with and without the AI ---------------------------------------------------------------


def test_scn06_practice_works_with_the_ai_switched_off(five, module, login_as):
    switched = login_as("admin1").put("/v1/admin/ai", json={"enabled": False})
    assert switched.status_code == 200, switched.text
    learner = login_as("learner1")

    attempt = practise(learner, module, count=1)
    feedback = answer(learner, attempt, ids(attempt)[0], ["a"])
    assert (feedback["answer"]["correct"], feedback["state"]) == (True, "submitted")


def test_lrn01_a_free_text_practice_answer_waits_for_its_human_grader(
    instructor, owner, module, login_as
):
    question = approved_question(instructor, owner, module, free_text_body(module))
    learner = login_as("learner1")
    attempt = practise(learner, module)

    feedback = answer(learner, attempt, question["id"], "Pārbaudu drošību.")

    given = feedback["answer"]
    assert (given["correct"], given["grade"], feedback["state"]) == (None, None, "submitted")
    assert given["review"] == {"state": "awaiting_human", "reason": "grader_human"}
    result = learner.get(f"/v1/test-attempts/{attempt['id']}").json()["result"]
    assert (result["status"], result["score_percent"], result["passed"]) == (
        "awaiting_review",
        None,
        None,
    )

    queue = instructor.get("/v1/review-queue").json()
    assert [item["answer_id"] for item in queue] == [given["answer_id"]]
    graded = instructor.post(
        f"/v1/answers/{given['answer_id']}/grades", json={"verdict": "correct"}
    )
    assert graded.status_code == 201, graded.text
    result = learner.get(f"/v1/test-attempts/{attempt['id']}").json()["result"]
    assert (result["status"], result["score_percent"], result["passed"]) == ("final", 100, None)
    progress = module_progress(learner, module, module["course_id"])
    assert (progress["test"]["attempts"], progress["test"]["passed"]) == (0, False)


def test_lrn01_a_written_practice_answer_keeps_the_configured_length_limit(
    instructor, owner, module, login_as
):
    question = approved_question(instructor, owner, module, free_text_body(module))
    learner = login_as("learner1")
    attempt = practise(learner, module)
    assert attempt["questions"][0]["answer_max_chars"] == 6000

    answer(learner, attempt, question["id"], "a" * 6001, expect=422)
    assert answer(learner, attempt, question["id"], "a" * 6000)["state"] == "submitted"


def test_lrn01_the_ai_grades_a_free_text_practice_answer_as_in_a_test(
    instructor, owner, module, login_as, db_app
):
    gateway, pages = FakeGateway(reply_on_page("correct")), FakePages()
    db_app.dependency_overrides[get_gateway] = lambda: gateway
    db_app.dependency_overrides[get_page_texts] = lambda: pages
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200
    body = free_text_body(module, grader="ai", text={"lv": CASES["question"]})
    body["expected_points"] = [{"lv": p} for p in CASES["expected_points"]]
    question = approved_question(instructor, owner, module, body)
    learner = login_as("learner1")
    attempt = practise(learner, module)

    feedback = answer(learner, attempt, question["id"], "Aplej ar ūdeni un apber ar smiltīm.")

    grade = feedback["answer"]["grade"]
    assert (grade["evaluated_by"], grade["label"], grade["verdict"]) == (
        "ai",
        "ai_evaluated",
        "correct",
    )
    assert feedback["answer"]["correct"] is True and len(gateway.calls) == 1
