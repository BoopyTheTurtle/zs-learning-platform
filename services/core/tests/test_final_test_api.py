"""LRN-09, LRN-13, LRN-14, CNT-03, PRN-07, PRN-09, SEC-19, SEC-25: per-test settings (pass mark
and attempt limit) and the final test: its composition, its gate, its attempts, and its place in
course progress (#109)."""

from types import SimpleNamespace

import pytest

from tests import courses_helpers
from tests.courses_helpers import audit_entries
from tests.questions_helpers import (
    add_module,
    approved_question,
    free_text_body,
    make_course,
    publish,
    question_body,
    write_question,
)
from tests.test_module_tests_api import right, start, submit, view_all

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

UNKNOWN = "6b1f0d9e-0000-4000-8000-000000000000"


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def admin(login_as):
    return login_as("admin1")


@pytest.fixture
def course(instructor, owner):
    """A published course (group Alpha): two modules, three approved single-choice questions
    each. Option `a` is right in every question."""
    made = make_course(instructor)
    modules = [add_module(instructor, made["id"]) for _ in range(2)]
    questions = [[approved_question(instructor, owner, m) for _ in range(3)] for m in modules]
    publish(instructor, owner, made["id"], questions=False)
    return SimpleNamespace(id=made["id"], modules=modules, questions=questions)


def ids(questions):
    return [q["id"] for q in questions]


def pick(course):
    return {"mode": "pick", "question_ids": ids(course.questions[0] + course.questions[1])}


def per_module(course, count=2):
    return {
        "mode": "random_per_module",
        "per_module": [{"module_id": m["id"], "count": count} for m in course.modules],
    }


def compose(client, course, composition=None, expect=201, **fields):
    body = {"composition": composition or pick(course), **fields}
    response = client.post(f"/v1/courses/{course.id}/final-test", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def patch(client, test_id, expect=200, **fields):
    response = client.patch(f"/v1/tests/{test_id}", json=fields)
    assert response.status_code == expect, response.text
    return response.json()


def take(learner, test, expect=201):
    """Start an attempt at a test given as its JSON."""
    return start(learner, {"test_id": test["id"]}, expect=expect)


def complete_modules(learner, course):
    for module in course.modules:
        view_all(learner, module)
        attempt = start(learner, module)
        assert submit(learner, attempt, right(attempt))["module_progress"]["status"] == "completed"


def progress(learner, course):
    response = learner.get(f"/v1/courses/{course.id}/progress")
    assert response.status_code == 200, response.text
    return response.json()


# --- settings of a module test -------------------------------------------------------------


def test_lrn09_a_module_test_without_stored_settings_keeps_the_default(course, login_as):
    module = course.modules[0]
    learner = login_as("learner1")
    test = learner.get(f"/v1/tests/{module['test_id']}")
    assert test.status_code == 200
    assert test.json() == learner.get(f"/v1/modules/{module['id']}/test").json()
    assert test.json() == {
        "id": module["test_id"],
        "course_id": course.id,
        "kind": "module",
        "module_id": module["id"],
        "pass_mark_percent": 80,
        "max_attempts": None,
        "question_count": 3,
    }


def test_lrn09_an_instructor_sets_the_pass_mark_and_attempt_limit_of_one_module_test(
    instructor, course, login_as
):
    first, second = course.modules
    changed = patch(instructor, first["test_id"], pass_mark_percent=70, max_attempts=3)
    assert (changed["pass_mark_percent"], changed["max_attempts"]) == (70, 3)
    assert instructor.get(f"/v1/tests/{first['test_id']}").json() == changed

    learner = login_as("learner1")
    marks = [m["test"]["pass_mark_percent"] for m in progress(learner, course)["modules"]]
    assert marks == [70, 80]  # the other module keeps the default
    assert learner.get(f"/v1/modules/{second['id']}/test").json()["max_attempts"] is None
    assert patch(instructor, first["test_id"]) == changed  # an empty change changes nothing


def test_lrn09_a_changed_pass_mark_applies_to_attempts_started_afterwards(
    instructor, course, login_as
):
    module = course.modules[0]
    learner = login_as("learner1")
    before = start(learner, module)
    patch(instructor, module["test_id"], pass_mark_percent=60)

    old = submit(learner, before, right(before, wrong=[0]))  # two of three: 67%
    assert (old["score_percent"], old["pass_mark_percent"], old["passed"]) == (67, 80, False)
    after = start(learner, module)
    new = submit(learner, after, right(after, wrong=[0]))
    assert (new["score_percent"], new["pass_mark_percent"], new["passed"]) == (67, 60, True)
    assert new["module_progress"]["test"]["pass_mark_percent"] == 60


def test_lrn09_the_attempt_limit_of_a_module_test_holds_on_the_server(instructor, course, login_as):
    module = course.modules[0]
    patch(instructor, module["test_id"], max_attempts=1)
    learner = login_as("learner1")
    only = start(learner, module)
    assert (only["number"], only["attempts_left"]) == (1, 0)
    assert start(learner, module, expect=200)["id"] == only["id"]  # resuming uses no attempt
    submit(learner, only, right(only, wrong=[0, 1, 2]))

    refused = learner.post(f"/v1/tests/{module['test_id']}/attempts")
    assert (refused.status_code, refused.json()["code"]) == (409, "attempts_exhausted")
    assert start(login_as("learner2"), module)["number"] == 1  # the limit is per learner

    assert patch(instructor, module["test_id"], max_attempts=None)["max_attempts"] is None
    again = start(learner, module)
    assert (again["number"], again["attempts_left"]) == (2, None)


@pytest.mark.parametrize(
    "fields",
    [
        {"composition": {"mode": "pick", "question_ids": [UNKNOWN]}},
        {"composition": None},
        {"pass_mark_percent": 0},
        {"pass_mark_percent": 101},
        {"pass_mark_percent": None},
        {"max_attempts": 0},
        {"kind": "final"},
    ],
)
def test_lrn09_a_module_test_refuses_a_composition_and_values_out_of_range(
    instructor, course, fields
):
    module = course.modules[0]
    patch(instructor, module["test_id"], expect=422, **fields)
    unchanged = instructor.get(f"/v1/tests/{module['test_id']}").json()
    assert (unchanged["pass_mark_percent"], unchanged["max_attempts"]) == (80, None)


@pytest.mark.parametrize("who", ["admin1", "owner1", "learner1"])
def test_prn09_only_an_instructor_changes_a_module_test(course, login_as, who):
    url = f"/v1/tests/{course.modules[0]['test_id']}"
    assert login_as(who).patch(url, json={"pass_mark_percent": 50}).status_code == 403
    assert login_as("instructor1").get(url).json()["pass_mark_percent"] == 80


def test_lrn09_a_module_test_cannot_be_deleted(instructor, admin, course):
    url = f"/v1/tests/{course.modules[0]['test_id']}"
    for client in (instructor, admin):
        refused = client.delete(url)
        assert (refused.status_code, refused.json()["code"]) == (409, "module_test")
    assert instructor.get(url).status_code == 200


# --- composing the final test --------------------------------------------------------------


def test_lrn09_an_instructor_composes_a_final_test_from_picked_questions(instructor, course):
    assert instructor.get(f"/v1/courses/{course.id}").json()["final_test_id"] is None
    test = compose(instructor, course)
    assert test == {
        "id": test["id"],
        "course_id": course.id,
        "kind": "final",
        "module_id": None,
        "pass_mark_percent": 80,
        "max_attempts": 2,
        "composition": pick(course),
        "question_count": 6,
        "unavailable_question_ids": [],
    }
    assert instructor.get(f"/v1/tests/{test['id']}").json() == test
    assert instructor.get(f"/v1/courses/{course.id}").json()["final_test_id"] == test["id"]


def test_lrn09_an_administrator_composes_and_changes_a_final_test(admin, instructor, course):
    test = compose(admin, course, per_module(course), pass_mark_percent=70, max_attempts=None)
    assert (test["pass_mark_percent"], test["max_attempts"]) == (70, None)
    assert test["composition"] == per_module(course) and test["question_count"] == 6
    assert "unavailable_question_ids" not in test

    changed = patch(
        admin, test["id"], pass_mark_percent=75, max_attempts=3, composition=pick(course)
    )
    assert (changed["pass_mark_percent"], changed["max_attempts"]) == (75, 3)
    assert changed["composition"] == pick(course)
    assert instructor.get(f"/v1/tests/{test['id']}").json() == changed


def test_lrn09_a_course_has_at_most_one_final_test(instructor, admin, course):
    first = compose(instructor, course)
    second = admin.post(
        f"/v1/courses/{course.id}/final-test", json={"composition": per_module(course)}
    )
    assert (second.status_code, second.json()["code"]) == (409, "final_test_exists")
    assert instructor.get(f"/v1/tests/{first['id']}").json()["composition"] == pick(course)


def test_cnt03_a_final_test_picks_only_approved_questions_of_its_own_course(
    instructor, owner, course
):
    draft = write_question(instructor, course.modules[0], question_body(course.modules[0]))
    foreign_module = add_module(instructor, make_course(instructor)["id"])
    foreign = approved_question(instructor, owner, foreign_module)
    mine = course.questions[0][0]["id"]
    for bad in (
        {"mode": "pick"},
        {"mode": "pick", "question_ids": []},
        {"mode": "pick", "question_ids": [mine, mine]},
        {"mode": "pick", "question_ids": [mine, draft["id"]]},
        {"mode": "pick", "question_ids": [mine, foreign["id"]]},
        {"mode": "pick", "question_ids": [UNKNOWN]},
        {"mode": "random_per_module"},
        {"mode": "random_per_module", "per_module": []},
        {"mode": "random_per_module", "per_module": [{"module_id": foreign_module["id"]}]},
        {
            "mode": "random_per_module",
            "per_module": [{"module_id": foreign_module["id"], "count": 1}],
        },
        {
            "mode": "random_per_module",
            "per_module": [{"module_id": course.modules[0]["id"], "count": 0}],
        },
        {
            "mode": "random_per_module",
            "per_module": [{"module_id": course.modules[0]["id"], "count": 1}] * 2,
        },
        {"mode": "all"},
    ):
        compose(instructor, course, bad, expect=422)
    url = f"/v1/courses/{course.id}/final-test"
    assert instructor.post(url, json={"pass_mark_percent": 70}).status_code == 422
    for field in ({"pass_mark_percent": 0}, {"max_attempts": 0}, {"kind": "module"}):
        assert instructor.post(url, json={"composition": pick(course), **field}).status_code == 422
    assert instructor.get(f"/v1/courses/{course.id}").json()["final_test_id"] is None

    test = compose(instructor, course)
    patch(instructor, test["id"], expect=422, composition={"mode": "pick", "question_ids": []})
    patch(instructor, test["id"], expect=422, composition=None)
    patch(instructor, test["id"], expect=422, pass_mark_percent=None)
    assert instructor.get(f"/v1/tests/{test['id']}").json() == test


@pytest.mark.parametrize("who", ["owner1", "learner1"])
def test_prn07_only_instructors_and_administrators_write_a_final_test(
    instructor, course, login_as, who
):
    client = login_as(who)
    body = {"composition": pick(course)}
    assert client.post(f"/v1/courses/{course.id}/final-test", json=body).status_code == 403
    test = compose(instructor, course)
    assert client.patch(f"/v1/tests/{test['id']}", json={"max_attempts": 9}).status_code == 403
    assert client.delete(f"/v1/tests/{test['id']}").status_code == 403
    assert instructor.get(f"/v1/tests/{test['id']}").json() == test


def test_prn07_the_ai_service_writes_no_test(instructor, course, client_as):
    ai = client_as("service:drafter", "ai_service")
    body = {"composition": pick(course)}
    assert ai.post(f"/v1/courses/{course.id}/final-test", json=body).status_code == 403
    test = compose(instructor, course)
    module_test = f"/v1/tests/{course.modules[0]['test_id']}"
    for url in (f"/v1/tests/{test['id']}", module_test):
        assert ai.patch(url, json={"pass_mark_percent": 1}).status_code == 403
        assert ai.delete(url).status_code == 403
    assert ai.post(f"/v1/tests/{test['id']}/attempts").status_code == 403
    assert instructor.get(module_test).json()["pass_mark_percent"] == 80


def test_sec19_a_test_has_the_visibility_of_its_course(instructor, owner, course, login_as):
    test = compose(instructor, course)
    draft_course = make_course(instructor)
    hidden = add_module(instructor, draft_course["id"])
    approved_question(instructor, owner, hidden)
    hidden_course = SimpleNamespace(id=draft_course["id"], modules=[hidden])
    draft_final = compose(instructor, hidden_course, per_module(hidden_course, count=1))

    member, outsider = login_as("learner1"), login_as("learner3")  # learner3: group Bravo only
    assert member.get(f"/v1/tests/{test['id']}").status_code == 200
    for url in (f"/v1/tests/{test['id']}", f"/v1/tests/{course.modules[0]['test_id']}"):
        assert outsider.get(url).status_code == 404
    for url in (f"/v1/tests/{draft_final['id']}", f"/v1/tests/{hidden['test_id']}"):
        assert member.get(url).status_code == 404  # a draft course shows a learner nothing
        assert owner.get(url).status_code == 200
    for client in (member, instructor):
        assert client.get(f"/v1/tests/{UNKNOWN}").status_code == 404
        assert client.get("/v1/tests/not-a-uuid").status_code == 404
    assert instructor.patch(f"/v1/tests/{UNKNOWN}", json={}).status_code == 404
    assert instructor.delete(f"/v1/tests/{UNKNOWN}").status_code == 404
    body = {"composition": pick(course)}
    assert instructor.post(f"/v1/courses/{UNKNOWN}/final-test", json=body).status_code == 404
    take(outsider, test, expect=404)


def test_sec25_composing_changing_and_deleting_a_test_is_audited(
    instructor, admin, course, core_engine
):
    test = compose(instructor, course, max_attempts=None)
    patch(admin, test["id"], pass_mark_percent=70, composition=per_module(course))
    assert admin.delete(f"/v1/tests/{test['id']}").status_code == 204
    target = f"test/{test['id']}"

    [created] = audit_entries(core_engine, "test.create", target)
    assert created["actor"] == courses_helpers.ID["instructor1"]
    assert created["detail"] == {
        "kind": "final",
        "course": course.id,
        "pass_mark_percent": 80,
        "max_attempts": None,
        "mode": "pick",
    }
    [changed] = audit_entries(core_engine, "test.update", target)
    assert changed["actor"] == courses_helpers.ID["admin1"]
    assert changed["detail"] == {
        "kind": "final",
        "course": course.id,
        "pass_mark_percent": 70,
        "mode": "random_per_module",
    }
    [deleted] = audit_entries(core_engine, "test.delete", target)
    assert deleted["actor"] == courses_helpers.ID["admin1"]

    module_test = course.modules[0]["test_id"]
    patch(instructor, module_test, max_attempts=2)
    [module_change] = audit_entries(core_engine, "test.update", f"test/{module_test}")
    assert module_change["detail"] == {"kind": "module", "course": course.id, "max_attempts": 2}


# --- taking the final test -----------------------------------------------------------------


def test_lrn09_the_final_test_opens_when_every_module_is_complete(instructor, course, login_as):
    test = compose(instructor, course)
    learner = login_as("learner1")
    locked = progress(learner, course)["final_test"]
    assert locked == {
        "test_id": test["id"],
        "state": "locked",
        "attempts_used": 0,
        "max_attempts": 2,
        "best_score_percent": None,
    }
    refused = learner.post(f"/v1/tests/{test['id']}/attempts")
    assert (refused.status_code, refused.json()["code"]) == (409, "modules_incomplete")

    first = course.modules[0]
    view_all(learner, first)
    submit(learner, a := start(learner, first), right(a))
    assert take(learner, test, expect=409)["code"] == "modules_incomplete"  # one module is left

    complete_modules(learner, SimpleNamespace(modules=course.modules[1:]))
    assert progress(learner, course)["final_test"]["state"] == "open"
    attempt = take(learner, test)
    assert (attempt["kind"], attempt["module_id"], attempt["test_id"]) == (
        "final",
        None,
        test["id"],
    )
    assert (attempt["number"], attempt["attempts_left"]) == (1, 1)
    assert [q["id"] for q in attempt["questions"]] == pick(course)["question_ids"]
    assert "correct" not in str(attempt)


@pytest.mark.parametrize("who", ["instructor1", "owner1", "admin1"])
def test_prn07_only_learners_take_the_final_test(instructor, course, login_as, who):
    test = compose(instructor, course)
    assert login_as(who).post(f"/v1/tests/{test['id']}/attempts").status_code == 403


def test_lrn09_passing_the_final_test_completes_the_course_by_rule(instructor, course, login_as):
    test = compose(instructor, course, pass_mark_percent=70)
    learner = login_as("learner1")
    complete_modules(learner, course)
    waiting = progress(learner, course)
    assert (waiting["modules_completed"], waiting["rule_complete"]) == (2, False)

    failed = submit(learner, a := take(learner, test), right(a, wrong=[0, 1]))  # four of six: 67%
    assert (failed["kind"], failed["test_id"], failed["number"]) == ("final", test["id"], 1)
    assert (failed["score_percent"], failed["pass_mark_percent"], failed["passed"]) == (
        67,
        70,
        False,
    )
    assert "module_progress" not in failed and len(failed["answers"]) == 6
    assert failed["answers"][0]["correct_option_ids"] == ["a"]  # feedback as in a module test
    between = progress(learner, course)
    assert (between["final_test"]["state"], between["rule_complete"]) == ("open", False)

    passed = submit(learner, b := take(learner, test), right(b, wrong=[0]))  # five of six: 83%
    assert (passed["score_percent"], passed["passed"], passed["number"]) == (83, True, 2)
    done = progress(learner, course)
    assert done["final_test"] == {
        "test_id": test["id"],
        "state": "passed",
        "attempts_used": 2,
        "max_attempts": 2,
        "best_score_percent": 83,
    }
    assert done["rule_complete"] is True
    reread = learner.get(f"/v1/test-attempts/{b['id']}").json()
    assert (reread["state"], reread["attempts_left"], reread["result"]["passed"]) == (
        "submitted",
        0,
        True,
    )
    assert login_as("learner2").get(f"/v1/test-attempts/{b['id']}").status_code == 404
    assert progress(login_as("learner2"), course)["final_test"]["attempts_used"] == 0


def test_lrn09_the_attempt_limit_of_the_final_test_holds_on_the_server(
    instructor, course, login_as
):
    test = compose(instructor, course)  # the default: two attempts
    learner = login_as("learner1")
    complete_modules(learner, course)
    for number, left in ((1, 1), (2, 0)):
        attempt = take(learner, test)
        assert (attempt["number"], attempt["attempts_left"]) == (number, left)
        assert take(learner, test, expect=200)["id"] == attempt["id"]  # resumed, not counted
        submit(learner, attempt, right(attempt, wrong=[0, 1, 2]))

    refused = learner.post(f"/v1/tests/{test['id']}/attempts")
    assert (refused.status_code, refused.json()["code"]) == (409, "attempts_exhausted")
    spent = progress(learner, course)
    assert (spent["final_test"]["state"], spent["final_test"]["attempts_used"]) == ("exhausted", 2)
    assert (spent["final_test"]["best_score_percent"], spent["rule_complete"]) == (50, False)

    patch(instructor, test["id"], max_attempts=3)  # the instructor grants one more
    assert progress(learner, course)["final_test"]["state"] == "open"
    assert take(learner, test)["number"] == 3


def test_lrn09_a_random_draw_takes_n_from_each_module_and_differs_between_attempts(
    instructor, owner, course, login_as
):
    big, small = course.modules
    pool = ids(course.questions[0]) + [
        approved_question(instructor, owner, big)["id"] for _ in range(3)
    ]
    draft = write_question(instructor, big, question_body(big))
    withdrawn, kept = ids(course.questions[1])[:2], ids(course.questions[1])[2]
    learner = login_as("learner1")
    complete_modules(learner, course)
    for question_id in withdrawn:  # the small module keeps one approved question
        assert owner.post(f"/v1/questions/{question_id}/withdraw").status_code == 200

    composition = {
        "mode": "random_per_module",
        "per_module": [
            {"module_id": big["id"], "count": 3},
            {"module_id": small["id"], "count": 3},
        ],
    }
    test = compose(instructor, course, composition, max_attempts=None)
    assert test["question_count"] == 7  # six approved in one module, one in the other

    draws = []
    for _ in range(6):
        attempt = take(learner, test)
        assert attempt["attempts_left"] is None
        drawn = [q["id"] for q in attempt["questions"]]
        assert len(drawn) == 4 and len(set(drawn)) == 4
        assert set(drawn[:3]) <= set(pool)  # three of the big module's six
        assert drawn[3] == kept  # a module with fewer approved questions gives all it has
        assert draft["id"] not in drawn and not set(withdrawn) & set(drawn)
        draws.append(frozenset(drawn))
        submit(learner, attempt, right(attempt))
    assert len(set(draws)) > 1  # one of 20 sets each time; six equal draws would be chance 1e-7


def test_cnt03_a_picked_question_that_is_not_approved_now_is_skipped_and_reported(
    instructor, owner, course, login_as
):
    test = compose(instructor, course)
    learner = login_as("learner1")
    complete_modules(learner, course)
    gone = course.questions[0][1]["id"]
    assert owner.post(f"/v1/questions/{gone}/withdraw").status_code == 200

    seen = instructor.get(f"/v1/tests/{test['id']}").json()
    assert (seen["question_count"], seen["unavailable_question_ids"]) == (5, [gone])
    assert seen["composition"] == pick(course)  # the pick itself stays as composed
    attempt = take(learner, test)
    assert [q["id"] for q in attempt["questions"]] == [
        q for q in pick(course)["question_ids"] if q != gone
    ]
    submit(learner, attempt, right(attempt))

    for question_id in pick(course)["question_ids"]:
        owner.post(f"/v1/questions/{question_id}/withdraw")
    assert instructor.get(f"/v1/tests/{test['id']}").json()["question_count"] == 0
    take(login_as("learner2"), test, expect=409)  # learner2 has not finished the modules
    take(learner, test, expect=404)  # nothing approved is left to serve


def test_lrn09_a_changed_final_test_applies_to_attempts_started_afterwards(
    instructor, course, login_as
):
    test = compose(instructor, course, max_attempts=None)
    learner = login_as("learner1")
    complete_modules(learner, course)
    before = take(learner, test)
    only_first = {"mode": "pick", "question_ids": ids(course.questions[0])}
    patch(instructor, test["id"], pass_mark_percent=50, composition=only_first)

    resumed = take(learner, test, expect=200)
    assert [q["id"] for q in resumed["questions"]] == pick(course)["question_ids"]
    old = submit(learner, before, right(before, wrong=[0, 1]))  # four of six: 67%
    assert (old["total"], old["pass_mark_percent"], old["passed"]) == (6, 80, False)

    after = take(learner, test)
    assert [q["id"] for q in after["questions"]] == only_first["question_ids"]
    new = submit(learner, after, right(after, wrong=[0]))  # two of three: 67%
    assert (new["total"], new["pass_mark_percent"], new["passed"]) == (3, 50, True)


def test_lrn14_a_free_text_question_in_the_final_test_follows_its_grader(
    instructor, owner, course, login_as
):
    learner = login_as("learner1")
    complete_modules(learner, course)
    second = course.modules[1]
    free = approved_question(instructor, owner, second, free_text_body(second))  # grader: human
    choice = course.questions[0][0]["id"]
    composition = {"mode": "pick", "question_ids": [free["id"], choice]}
    test = compose(instructor, course, composition, pass_mark_percent=100)

    attempt = take(learner, test)
    result = submit(learner, attempt, {free["id"]: "Vispirms drošība.", choice: ["a"]})
    assert (result["status"], result["score_percent"], result["passed"]) == (
        "awaiting_review",
        None,
        None,
    )
    waiting = next(a for a in result["answers"] if a["question_id"] == free["id"])
    assert waiting["review"] == {"state": "awaiting_human", "reason": "grader_human"}
    assert progress(learner, course)["final_test"]["state"] == "open"  # one attempt is left

    # The answer reaches the instructor's queue under the question's module (PRN-08).
    [item] = instructor.get("/v1/review-queue", params={"module_id": second["id"]}).json()
    assert (item["answer_id"], item["module"]["id"]) == (waiting["answer_id"], second["id"])
    assert item["course"]["id"] == course.id
    other = instructor.get("/v1/review-queue", params={"module_id": course.modules[0]["id"]})
    assert other.json() == []

    graded = instructor.post(
        f"/v1/answers/{waiting['answer_id']}/grades", json={"verdict": "correct"}
    )
    assert graded.status_code == 201, graded.text
    after = learner.get(f"/v1/test-attempts/{attempt['id']}").json()["result"]
    assert (after["status"], after["score_percent"], after["passed"]) == ("final", 100, True)
    done = progress(learner, course)
    assert (done["final_test"]["state"], done["rule_complete"]) == ("passed", True)


# --- deleting the final test ---------------------------------------------------------------


def test_lrn09_a_final_test_nobody_attempted_can_be_deleted(instructor, admin, course, login_as):
    test = compose(instructor, course)
    assert admin.delete(f"/v1/tests/{test['id']}").status_code == 204
    assert instructor.get(f"/v1/tests/{test['id']}").status_code == 404
    assert instructor.get(f"/v1/courses/{course.id}").json()["final_test_id"] is None
    learner = login_as("learner1")
    complete_modules(learner, course)
    without = progress(learner, course)
    assert (without["final_test"], without["rule_complete"]) == (None, True)
    assert compose(instructor, course, per_module(course))["id"] != test["id"]  # and composed anew


def test_lrn09_a_final_test_with_an_attempt_cannot_be_deleted(instructor, course, login_as):
    test = compose(instructor, course)
    learner = login_as("learner1")
    complete_modules(learner, course)
    take(learner, test)  # an open attempt is an attempt
    refused = instructor.delete(f"/v1/tests/{test['id']}")
    assert (refused.status_code, refused.json()["code"]) == (409, "has_attempts")
    assert instructor.get(f"/v1/tests/{test['id']}").status_code == 200
