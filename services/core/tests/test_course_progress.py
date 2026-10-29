"""LRN-09, LRN-13, SEC-19, PRN-09: per-learner progress through a course's modules."""

import pytest
from sqlalchemy import text

from tests import courses_helpers
from tests.courses_helpers import ID, PAGES, add_module, make_course, publish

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
    """A published course of group Alpha with two modules of three slides each."""
    made = make_course(instructor)
    modules = [add_module(instructor, made["id"]) for _ in range(2)]
    publish(instructor, owner, made["id"])
    return {"id": made["id"], "modules": modules}


def view_all(learner, module):
    for page in range(1, PAGES + 1):
        assert learner.put(f"/v1/modules/{module['id']}/viewed-slides/{page}").status_code == 200


def record_result(engine, learner, module, score, passed):
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO core.learning_module_progress"
                " (learner_id, module_id, attempts, best_score_percent, last_score_percent, passed)"
                " VALUES (:l, :m, 1, :s, :s, :p)"
                " ON CONFLICT (learner_id, module_id) DO UPDATE SET"
                " attempts = learning_module_progress.attempts + 1, last_score_percent = :s,"
                " passed = :p OR learning_module_progress.passed"
            ),
            {"l": ID[learner], "m": module["id"], "s": score, "p": passed},
        )


def progress(client, course_id):
    response = client.get(f"/v1/courses/{course_id}/progress")
    assert response.status_code == 200, response.text
    return response.json()


def test_lrn09_a_new_learner_has_started_nothing(course, login_as):
    body = progress(login_as("learner1"), course["id"])
    assert body["learner_id"] == ID["learner1"]
    assert (body["modules_completed"], body["modules_total"], body["rule_complete"]) == (
        0,
        2,
        False,
    )
    first = body["modules"][0]
    assert first["module_id"] == course["modules"][0]["id"] and first["position"] == 1
    assert (first["status"], first["slides_viewed"], first["slide_count"]) == (
        "not_started",
        0,
        PAGES,
    )
    assert first["slides_complete"] is False and first["completed_at"] is None
    assert first["test"] == {
        "test_id": course["modules"][0]["test_id"],
        "pass_mark_percent": 80,
        "attempts": 0,
        "best_score_percent": None,
        "last_score_percent": None,
        "passed": False,
        "awaiting_review": False,
    }
    assert body["final_test"] is None


def test_lrn09_viewing_a_slide_records_it_once(course, login_as):
    learner, module = login_as("learner1"), course["modules"][0]
    first = learner.put(f"/v1/modules/{module['id']}/viewed-slides/2").json()
    again = learner.put(f"/v1/modules/{module['id']}/viewed-slides/2").json()
    assert first == again
    assert (again["slides_viewed"], again["status"], again["slides_complete"]) == (
        1,
        "in_progress",
        False,
    )


def test_lrn09_a_slide_past_the_last_page_is_refused(course, login_as):
    learner, module = login_as("learner1"), course["modules"][0]
    assert learner.put(f"/v1/modules/{module['id']}/viewed-slides/{PAGES + 1}").status_code == 422
    assert learner.put(f"/v1/modules/{module['id']}/viewed-slides/0").status_code == 422


def test_lrn09_all_slides_without_a_passed_test_do_not_complete_the_module(course, login_as):
    learner, module = login_as("learner1"), course["modules"][0]
    view_all(learner, module)
    body = progress(learner, course["id"])["modules"][0]
    assert body["slides_complete"] is True and body["status"] == "in_progress"
    assert body["completed_at"] is None


def test_lrn09_a_passed_test_without_every_slide_does_not_complete_the_module(
    course, login_as, core_engine
):
    learner, module = login_as("learner1"), course["modules"][0]
    record_result(core_engine, "learner1", module, 90, True)
    learner.put(f"/v1/modules/{module['id']}/viewed-slides/1")
    body = progress(learner, course["id"])["modules"][0]
    assert body["status"] == "in_progress" and body["test"]["passed"] is True
    assert body["completed_at"] is None


def test_lrn09_every_slide_and_a_passed_test_complete_the_module_for_good(
    course, login_as, core_engine
):
    learner, module = login_as("learner1"), course["modules"][0]
    record_result(core_engine, "learner1", module, 85, True)
    view_all(learner, module)
    done = progress(learner, course["id"])
    assert done["modules"][0]["status"] == "completed" and done["modules"][0]["completed_at"]
    assert (done["modules_completed"], done["rule_complete"]) == (1, False)
    record_result(core_engine, "learner1", module, 20, False)  # a later retry that fails
    again = progress(learner, course["id"])["modules"][0]
    assert again["status"] == "completed" and again["test"]["attempts"] == 2


def test_lrn13_the_rules_report_a_finished_course_and_certify_nothing(
    course, login_as, core_engine
):
    learner = login_as("learner1")
    for module in course["modules"]:
        record_result(core_engine, "learner1", module, 100, True)
        view_all(learner, module)
    body = progress(learner, course["id"])
    assert (body["modules_completed"], body["rule_complete"]) == (2, True)
    assert not {"competent", "certified", "competence"} & set(body)


def test_lrn09_progress_is_per_learner(course, login_as):
    module = course["modules"][0]
    view_all(login_as("learner1"), module)
    other = progress(login_as("learner2"), course["id"])["modules"][0]
    assert other["slides_viewed"] == 0


def test_sec19_a_learner_cannot_view_slides_or_progress_of_a_course_off_their_groups(
    course, login_as
):
    outsider, module = login_as("learner3"), course["modules"][0]
    assert outsider.put(f"/v1/modules/{module['id']}/viewed-slides/1").status_code == 404
    assert outsider.get(f"/v1/courses/{course['id']}/progress").status_code == 404


def test_cnt03_a_draft_course_has_no_progress_for_a_learner(instructor, login_as):
    draft = make_course(instructor)
    module = add_module(instructor, draft["id"])
    learner = login_as("learner1")
    assert learner.get(f"/v1/courses/{draft['id']}/progress").status_code == 404
    assert learner.put(f"/v1/modules/{module['id']}/viewed-slides/1").status_code == 404


@pytest.mark.parametrize("who", ["instructor1", "owner1", "admin1"])
def test_prn09_only_learners_record_and_read_their_own_progress(course, login_as, who):
    other = login_as(who)
    module = course["modules"][0]
    assert other.put(f"/v1/modules/{module['id']}/viewed-slides/1").status_code == 403
    assert other.get(f"/v1/courses/{course['id']}/progress").status_code == 403


def test_sec19_an_instructor_reads_progress_of_a_learner_in_their_group(course, login_as):
    view_all(login_as("learner1"), course["modules"][0])
    response = login_as("instructor1").get(
        f"/v1/learners/{ID['learner1']}/courses/{course['id']}/progress"
    )
    assert response.status_code == 200
    assert response.json() == progress(login_as("learner1"), course["id"])


def test_sec19_an_instructor_of_another_group_gets_404(course, login_as):
    view_all(login_as("learner1"), course["modules"][0])
    other = login_as("instructor2")  # leads Bravo
    assert (
        other.get(f"/v1/learners/{ID['learner1']}/courses/{course['id']}/progress").status_code
        == 404
    )


def test_sec19_the_course_must_reach_the_learner_through_a_group_the_instructor_leads(
    course, login_as
):
    # learner4 sits in Alpha and Bravo; instructor2 leads Bravo, which the course does not name.
    response = login_as("instructor2").get(
        f"/v1/learners/{ID['learner4']}/courses/{course['id']}/progress"
    )
    assert response.status_code == 404


def test_sec19_a_learner_cannot_use_the_instructor_route_even_for_their_own_id(course, login_as):
    learner = login_as("learner1")
    response = learner.get(f"/v1/learners/{ID['learner1']}/courses/{course['id']}/progress")
    assert response.status_code == 403


def test_prn09_an_administrator_reads_no_learner_progress(course, login_as):
    admin = login_as("admin1")
    response = admin.get(f"/v1/learners/{ID['learner1']}/courses/{course['id']}/progress")
    assert response.status_code == 403
