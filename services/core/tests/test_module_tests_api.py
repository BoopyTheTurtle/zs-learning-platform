"""LRN-06, LRN-09, LRN-11, LRN-12, CNT-03, CNT-05, SEC-19, SCN-06: module tests, attempts, and
scoring."""

import pytest

from tests import courses_helpers
from tests.courses_helpers import ID, PAGES
from tests.questions_helpers import (
    add_module,
    approve,
    approved_question,
    free_text_body,
    make_course,
    multi_body,
    publish,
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


def start(learner, module, expect=201):
    response = learner.post(f"/v1/tests/{module['test_id']}/attempts")
    assert response.status_code == expect, response.text
    return response.json()


def submit(learner, attempt, choices, expect=200):
    """`choices` maps a question id to the option ids chosen, or to a text for free text."""
    answers = [
        {"question_id": q, "text": c} if isinstance(c, str) else {"question_id": q, "option_ids": c}
        for q, c in choices.items()
    ]
    response = learner.post(f"/v1/test-attempts/{attempt['id']}/submit", json={"answers": answers})
    assert response.status_code == expect, response.text
    return response.json()


def right(attempt, wrong=()):
    """All answers right except the first `len(wrong)` questions, which pick option `b`."""
    ids = [q["id"] for q in attempt["questions"]]
    return {q: ["b"] if q in ids[: len(wrong)] else ["a"] for q in ids}


def view_all(learner, module):
    for page in range(1, PAGES + 1):
        assert learner.put(f"/v1/modules/{module['id']}/viewed-slides/{page}").status_code == 200


def module_progress(learner, module, course_id):
    body = learner.get(f"/v1/courses/{course_id}/progress").json()
    return next(m for m in body["modules"] if m["module_id"] == module["id"])


# --- the test and its questions ------------------------------------------------------------


def test_cnt03_a_draft_question_never_reaches_a_learner(instructor, owner, module, login_as):
    approved = approved_question(instructor, owner, module)
    draft = write_question(instructor, module, question_body(module))
    assert (
        login_as("learner1").get(f"/v1/modules/{module['id']}/test").json()["question_count"] == 1
    )

    attempt = start(login_as("learner1"), module)
    assert [q["id"] for q in attempt["questions"]] == [approved["id"]]
    assert draft["id"] not in str(attempt)


def test_lrn12_the_module_test_has_the_pass_mark_and_no_attempt_limit(module, login_as):
    test = login_as("learner1").get(f"/v1/modules/{module['id']}/test").json()
    assert test["id"] == module["test_id"] and test["kind"] == "module"
    assert (test["module_id"], test["pass_mark_percent"], test["max_attempts"]) == (
        module["id"],
        80,
        None,
    )
    assert test["question_count"] == 0


def test_cnt03_a_test_without_approved_questions_cannot_start(module, login_as):
    start(login_as("learner1"), module, expect=404)


def test_lrn06_questions_carry_no_answer_before_submit(five, module, login_as):
    learner = login_as("learner1")
    attempt = start(learner, module)
    assert (attempt["state"], attempt["number"], attempt["attempts_left"]) == ("open", 1, None)
    assert "result" not in attempt and len(attempt["questions"]) == 5
    for question in attempt["questions"]:
        assert set(question) == {"id", "version", "type", "text", "options", "answer_max_chars"}
        assert all(set(o) == {"id", "text"} for o in question["options"])
    assert "Pārbaudīt" in attempt["questions"][0]["options"][0]["text"]
    english = learner.get(f"/v1/test-attempts/{attempt['id']}", params={"lang": "en"}).json()
    assert english["questions"][0]["options"][0]["text"] == "Check safety"
    assert "correct" not in str(learner.get(f"/v1/test-attempts/{attempt['id']}").json())


def test_lrn12_starting_again_resumes_the_open_attempt(five, module, login_as):
    learner = login_as("learner1")
    first = start(learner, module)
    assert start(learner, module, expect=200)["id"] == first["id"]
    assert start(login_as("learner2"), module)["id"] != first["id"]


@pytest.mark.parametrize("who", ["instructor1", "owner1", "admin1"])
def test_prn07_only_learners_take_a_test(five, module, login_as, who):
    assert login_as(who).post(f"/v1/tests/{module['test_id']}/attempts").status_code == 403


def test_prn07_the_ai_service_does_not_take_a_test(five, module, client_as):
    ai = client_as("service:drafter", "ai_service")
    assert ai.post(f"/v1/tests/{module['test_id']}/attempts").status_code == 403


# --- scoring -------------------------------------------------------------------------------


def test_lrn06_a_wrong_answer_shows_the_correct_one_and_the_source_page_at_once(
    instructor, owner, module, login_as
):
    question = approved_question(instructor, owner, module)
    learner = login_as("learner1")
    attempt = start(learner, module)
    result = submit(learner, attempt, {question["id"]: ["c"]})

    [answer] = result["answers"]
    assert answer["correct"] is False and answer["answer"] == {"option_ids": ["c"]}
    assert answer["correct_option_ids"] == ["a"]
    assert answer["explanation"] == "Vispirms drošība."
    assert answer["source"] == question["source"] and answer["source"]["page"] == 2
    assert answer["question_version"] == 1
    assert answer["grade"]["evaluated_by"] == "rule" and answer["grade"]["verdict"] == "incorrect"
    assert answer["grade_history"] == [answer["grade"]]
    assert answer["review"] == {"state": "none", "reason": None}
    assert (result["status"], result["score_percent"], result["passed"]) == ("final", 0, False)
    english = learner.get(f"/v1/test-attempts/{attempt['id']}", params={"lang": "en"}).json()
    assert english["result"]["answers"][0]["explanation"] == "Safety comes first."


def test_lrn11_multi_select_is_all_or_nothing(instructor, owner, module, login_as):
    question = approved_question(instructor, owner, module, multi_body(module))
    learner = login_as("learner1")
    outcomes = {}
    for label, chosen in {
        "exact": ["b", "a"],
        "missing one": ["a"],
        "one extra": ["a", "b", "c"],
        "all wrong": ["c"],
    }.items():
        result = submit(learner, start(learner, module), {question["id"]: chosen})
        outcomes[label] = (result["answers"][0]["correct"], result["score_percent"])
    assert outcomes == {
        "exact": (True, 100),
        "missing one": (False, 0),
        "one extra": (False, 0),
        "all wrong": (False, 0),
    }
    assert result["answers"][0]["correct_option_ids"] == ["a", "b"]


def test_lrn09_the_score_is_a_whole_percent_and_passes_at_the_mark(five, module, login_as):
    learner = login_as("learner1")
    four = submit(learner, a := start(learner, module), right(a, wrong=[0]))
    assert (four["correct"], four["total"], four["score_percent"]) == (4, 5, 80)
    assert (four["passed"], four["pass_mark_percent"]) == (True, 80)
    three = submit(learner, b := start(learner, module), right(b, wrong=[0, 1]))
    assert (three["score_percent"], three["passed"]) == (60, False)


def test_lrn09_a_question_left_out_counts_as_wrong(five, module, login_as):
    learner = login_as("learner1")
    attempt = start(learner, module)
    ids = [q["id"] for q in attempt["questions"]]
    result = submit(learner, attempt, {q: ["a"] for q in ids[:4]})
    assert (result["correct"], result["total"], result["score_percent"]) == (4, 5, 80)
    left_out = next(a for a in result["answers"] if a["question_id"] == ids[4])
    assert left_out["correct"] is False and left_out["correct_option_ids"] == ["a"]


def test_lrn09_the_critical_flag_is_reported_but_does_not_decide(
    instructor, owner, module, login_as
):
    [approved_question(instructor, owner, module) for _ in range(4)]
    approved_question(instructor, owner, module, question_body(module, critical=True))
    learner = login_as("learner1")
    attempt = start(learner, module)
    answers = {q["id"]: ["a"] for q in attempt["questions"]}
    answers[attempt["questions"][-1]["id"]] = ["b"]
    result = submit(learner, attempt, answers)
    assert (result["critical_missed"], result["score_percent"], result["passed"]) == (1, 80, True)


def test_lrn12_retries_are_unlimited_and_draw_the_same_approved_set(five, module, login_as):
    learner = login_as("learner1")
    numbers, sets = [], []
    for _ in range(4):
        attempt = start(learner, module)
        numbers.append(attempt["number"])
        sets.append({q["id"] for q in attempt["questions"]})
        submit(learner, attempt, right(attempt, wrong=[0, 1, 2]))
    assert numbers == [1, 2, 3, 4] and all(s == sets[0] for s in sets)


# --- progress ------------------------------------------------------------------------------


def test_lrn09_a_pass_with_every_slide_viewed_completes_the_module(five, module, login_as):
    learner = login_as("learner1")
    view_all(learner, module)
    attempt = start(learner, module)
    result = submit(learner, attempt, right(attempt, wrong=[0]))

    progress = result["module_progress"]
    assert progress["status"] == "completed" and progress["completed_at"]
    assert progress["test"] | {"test_id": module["test_id"]} == {
        "test_id": module["test_id"],
        "pass_mark_percent": 80,
        "attempts": 1,
        "best_score_percent": 80,
        "last_score_percent": 80,
        "passed": True,
        "awaiting_review": False,
    }


def test_lrn09_the_module_test_alone_does_not_complete_a_module_with_unseen_slides(
    five, module, login_as, instructor
):
    learner = login_as("learner1")
    attempt = start(learner, module)
    result = submit(learner, attempt, right(attempt))
    assert result["module_progress"]["test"]["passed"] is True
    assert result["module_progress"]["status"] == "in_progress"
    view_all(learner, module)  # the last slide completes it
    course_id = instructor.get(f"/v1/modules/{module['id']}").json()["course_id"]
    assert module_progress(learner, module, course_id)["status"] == "completed"


def test_lrn12_a_completed_module_stays_complete_after_a_failed_retry(
    five, module, login_as, instructor
):
    learner = login_as("learner1")
    view_all(learner, module)
    first = start(learner, module)
    submit(learner, first, right(first))
    retry = start(learner, module)
    result = submit(learner, retry, right(retry, wrong=[0, 1, 2, 3, 4]))

    progress = result["module_progress"]
    assert result["passed"] is False and progress["status"] == "completed"
    assert progress["test"] | {"test_id": ""} == {
        "test_id": "",
        "pass_mark_percent": 80,
        "attempts": 2,
        "best_score_percent": 100,
        "last_score_percent": 0,
        "passed": True,
        "awaiting_review": False,
    }


def test_lrn09_a_failed_attempt_leaves_the_module_unfinished(five, module, login_as):
    learner = login_as("learner1")
    view_all(learner, module)
    attempt = start(learner, module)
    progress = submit(learner, attempt, right(attempt, wrong=[0, 1]))["module_progress"]
    assert (progress["status"], progress["test"]["passed"]) == ("in_progress", False)
    retry = start(learner, module)
    assert submit(learner, retry, right(retry))["module_progress"]["status"] == "completed"


# --- free text ------------------------------------------------------------------------------


def test_lrn14_a_free_text_answer_is_stored_and_waits_for_a_grade(
    five, instructor, owner, module, login_as
):
    free = approved_question(instructor, owner, module, free_text_body(module))
    ai_graded = approved_question(instructor, owner, module, free_text_body(module, grader="ai"))
    learner = login_as("learner1")
    view_all(learner, module)
    attempt = start(learner, module)
    assert {q["type"] for q in attempt["questions"]} == {"single", "free_text"}
    assert all(q["options"] == [] for q in attempt["questions"] if q["type"] == "free_text")
    answers = {q["id"]: ["a"] for q in attempt["questions"] if q["type"] == "single"}
    answers[free["id"]] = "Vispirms jāpārbauda drošība."
    answers[ai_graded["id"]] = "  "  # a blank answer is a left-out answer
    result = submit(learner, attempt, answers)

    assert result["status"] == "awaiting_review"
    assert (result["score_percent"], result["passed"], result["pending_answers"]) == (None, None, 1)
    waiting = next(a for a in result["answers"] if a["question_id"] == free["id"])
    assert waiting["answer"] == {"text": "Vispirms jāpārbauda drošība."}
    assert (waiting["correct"], waiting["grade"], waiting["grade_history"]) == (None, None, [])
    assert waiting["review"] == {"state": "awaiting_human", "reason": "grader_human"}
    assert waiting["explanation"] and waiting["source"]["page"] == 2
    assert "correct_option_ids" not in waiting
    blank = next(a for a in result["answers"] if a["question_id"] == ai_graded["id"])
    assert blank["correct"] is False and blank["grade"]["evaluated_by"] == "rule"

    progress = result["module_progress"]
    assert (progress["status"], progress["test"]["awaiting_review"]) == ("in_progress", True)
    assert (progress["test"]["passed"], progress["test"]["attempts"]) == (False, 1)
    assert progress["test"]["best_score_percent"] is None


def test_lrn14_an_ai_graded_question_waits_because_nothing_grades_it_yet(
    instructor, owner, module, login_as
):
    ai_graded = approved_question(instructor, owner, module, free_text_body(module, grader="ai"))
    learner = login_as("learner1")
    attempt = start(learner, module)
    result = submit(learner, attempt, {ai_graded["id"]: "Drošība."})
    assert result["answers"][0]["review"] == {"state": "awaiting_human", "reason": "ai_off"}


# --- refused submissions --------------------------------------------------------------------


def test_lrn11_a_refused_submission_stores_nothing_and_the_attempt_stays_open(
    five, module, login_as
):
    learner = login_as("learner1")
    attempt = start(learner, module)
    ids = [q["id"] for q in attempt["questions"]]
    stranger = "6b1f0d9e-0000-4000-8000-000000000000"
    for bad in (
        {stranger: ["a"]},  # outside the attempt
        {ids[0]: ["a"], ids[1]: ["zzz"]},  # an option the question lacks
        {ids[0]: ["a", "b"]},  # two options for a single-choice question
        {ids[0]: []},  # none
        {ids[0]: "text for a choice"},  # the wrong shape
    ):
        submit(learner, attempt, bad, expect=422)
    twice = {"answers": [{"question_id": ids[0], "option_ids": ["a"]}] * 2}
    assert learner.post(f"/v1/test-attempts/{attempt['id']}/submit", json=twice).status_code == 422

    reopened = learner.get(f"/v1/test-attempts/{attempt['id']}").json()
    assert reopened["state"] == "open" and "result" not in reopened
    assert submit(learner, attempt, {ids[0]: ["a"]})["correct"] == 1


def test_lrn11_a_second_submit_is_refused(five, module, login_as):
    learner = login_as("learner1")
    attempt = start(learner, module)
    submit(learner, attempt, right(attempt))
    again = learner.post(f"/v1/test-attempts/{attempt['id']}/submit", json={"answers": []})
    assert (again.status_code, again.json()["code"]) == (409, "already_submitted")
    assert learner.get(f"/v1/test-attempts/{attempt['id']}").json()["result"]["total"] == 5
    assert start(learner, module)["number"] == 2  # a submitted attempt is closed


# --- versions (CNT-05) ----------------------------------------------------------------------


def test_cnt05_an_answer_keeps_the_version_it_answered(
    instructor, owner, module, login_as, core_engine
):
    question = approved_question(instructor, owner, module)
    learner = login_as("learner1")
    attempt = start(learner, module)

    # While the attempt is open, the owner edits the question and approves version 2, whose
    # right option is `b`.
    options = [{**o, "correct": o["id"] == "b"} for o in question["options"]]
    edited = instructor.patch(f"/v1/questions/{question['id']}", json={"options": options}).json()
    assert (edited["status"], edited["version"]) == ("draft", 2)
    assert learner.get(f"/v1/test-attempts/{attempt['id']}").json()["questions"][0]["version"] == 1
    start(login_as("learner2"), module, expect=404)  # no approved question while it is a draft

    result = submit(learner, attempt, {question["id"]: ["a"]})
    assert result["answers"][0]["correct"] is True
    assert result["answers"][0]["question_version"] == 1
    assert result["answers"][0]["correct_option_ids"] == ["a"]

    assert approve(owner, edited)["version"] == 2
    second = start(learner, module)
    assert second["questions"][0]["version"] == 2
    now = submit(learner, second, {question["id"]: ["a"]})
    assert (now["answers"][0]["correct"], now["answers"][0]["question_version"]) == (False, 2)
    # The first attempt reads as it was graded.
    first = learner.get(f"/v1/test-attempts/{attempt['id']}").json()["result"]
    assert first["answers"][0]["question_version"] == 1 and first["answers"][0]["correct"] is True


def test_cnt05_a_withdrawn_question_leaves_the_next_test(instructor, owner, module, login_as):
    question = approved_question(instructor, owner, module)
    owner.post(f"/v1/questions/{question['id']}/withdraw")
    assert (
        login_as("learner1").get(f"/v1/modules/{module['id']}/test").json()["question_count"] == 0
    )
    start(login_as("learner1"), module, expect=404)


# --- who sees what (SEC-19, PRN-09) ---------------------------------------------------------


def test_sec19_a_learner_sees_only_their_own_attempts(five, module, login_as):
    learner, other = login_as("learner1"), login_as("learner2")
    attempt = start(learner, module)
    url = f"/v1/test-attempts/{attempt['id']}"
    assert other.get(url).status_code == 404
    assert other.post(f"{url}/submit", json={"answers": []}).status_code == 404
    assert other.get("/v1/test-attempts/not-a-uuid").status_code == 404
    assert learner.get(url).status_code == 200


@pytest.mark.parametrize("who", ["instructor1", "instructor2", "owner1", "admin1"])
def test_sec19_staff_do_not_read_attempts_through_the_learner_route(five, module, login_as, who):
    attempt = start(login_as("learner1"), module)
    assert login_as(who).get(f"/v1/test-attempts/{attempt['id']}").status_code == 403


def test_sec19_a_learner_outside_the_courses_groups_cannot_take_the_test(five, module, login_as):
    start(login_as("learner3"), module, expect=404)  # learner3 sits in group Bravo only


def test_cnt03_a_draft_course_offers_no_test_to_learners(instructor, owner, login_as):
    course = make_course(instructor)
    draft_module = add_module(instructor, course["id"])
    approved_question(instructor, owner, draft_module)
    start(login_as("learner1"), draft_module, expect=404)


def test_sec19_an_instructor_reads_only_their_groups_results(five, module, login_as):
    learner = login_as("learner1")
    attempt = start(learner, module)
    submit(learner, attempt, right(attempt, wrong=[0]))
    course_id = login_as("instructor1").get(f"/v1/modules/{module['id']}").json()["course_id"]
    url = f"/v1/learners/{ID['learner1']}/courses/{course_id}/progress"

    seen = login_as("instructor1").get(url)
    assert seen.status_code == 200
    assert seen.json()["modules"][0]["test"]["last_score_percent"] == 80
    assert login_as("instructor2").get(url).status_code == 404  # group Bravo
    assert login_as("admin1").get(url).status_code == 403


def test_cnt03_the_test_of_an_unknown_module_is_not_found(login_as):
    unknown = "6b1f0d9e-0000-4000-8000-000000000000"
    assert login_as("learner1").get(f"/v1/modules/{unknown}/test").status_code == 404
    assert login_as("learner1").post(f"/v1/tests/{unknown}/attempts").status_code == 404


# --- the AI off switch (SCN-06) ------------------------------------------------------------


def test_scn06_with_ai_off_a_learner_still_completes_a_module_test(five, module, login_as):
    admin = login_as("admin1")
    learner = login_as("learner1")
    before = learner.get("/v1/ai/status").json()["enabled"]
    assert admin.put("/v1/admin/ai", json={"enabled": False}).json() == {"enabled": False}
    try:
        assert learner.get("/v1/ai/status").json() == {"enabled": False}
        view_all(learner, module)
        result = submit(learner, attempt := start(learner, module), right(attempt))
        assert result["passed"] is True
        assert module_progress(learner, module, module["course_id"])["status"] == "completed"
    finally:
        admin.put("/v1/admin/ai", json={"enabled": before})
