"""INT-03, LRN-13, SEC-19, ADR-0012: a test result returns to the platform's gradebook (#260).

The platform is the emulator in `tests/lti_platform.py`. Its `Services` object stands in for
core's outbound HTTP seam, so no call leaves the process. A test drives the worker's step by
hand: `send` runs one pass of the outbox.
"""

import datetime as dt
import json

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app import lti_grades, lti_services, lti_worker
from app.config import get_settings
from app.lti_config import Registration
from app.main import app
from app.seed import ALPHA
from tests import courses_helpers, lti_helpers
from tests.dashboard_helpers import build_course, take
from tests.lti_helpers import audit_count, launched, tail
from tests.lti_platform import (
    AGS_ENDPOINT,
    INSTRUCTOR,
    LTI,
    SCOPE_LINEITEM,
    SCOPE_SCORE,
    Services,
    launch,
)
from tests.questions_helpers import approved_question, free_text_body
from tests.test_practice_api import answer as answer_practice
from tests.test_practice_api import practise

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
configure = lti_helpers.configure
platform = lti_helpers.platform
leave_no_launched_rows = lti_helpers.leave_no_launched_rows

LINK = "link-1"
MINUTE = dt.timedelta(minutes=1)


@pytest.fixture(autouse=True)
def no_cached_tokens():
    lti_services.forget_tokens()
    yield
    lti_services.forget_tokens()


@pytest.fixture
def course(login_as, catalog):
    """A published course: one module with two approved single-choice questions."""
    return build_course(login_as("instructor1"), login_as("owner1"), [[["a"], ["b"]]])


@pytest.fixture
def written(login_as, world):
    """The module gains a written question that a human grades: an attempt then waits. The
    platform's instructor owns the course by now (#305), so they write it."""
    module = world.course.modules[0]
    return approved_question(world.teacher, login_as("owner1"), module, free_text_body(module))


@pytest.fixture
def world(configure, platform, db_app, course, core_engine):
    """The platform's course links the module test: an instructor and a learner launched it."""
    client, _ = configure(platform)
    services = Services(platform, client)
    return World(db_app, client, platform, services, course, core_engine)


class World:
    def __init__(self, db_app, client, platform, services, course, engine, ags=True) -> None:
        self.db_app, self.client, self.platform = db_app, client, platform
        self.services, self.course, self.engine = services, course, engine
        self.module = course.modules[0]
        self.test_id = self.module["test_id"]
        # The course's owner launches the link, which assigns the course to the group (#305).
        lti_helpers.own_course(db_app, client, platform, engine, course.id, "teacher-1")
        self.teacher, context = self.launch("teacher-1", roles=[INSTRUCTOR], ags=ags)
        self.group_id = context["group_id"]
        self.pupil, _ = self.launch("pupil-1", ags=ags)

    def claims(self, link=LINK, ags=True, **more) -> dict:
        claims = {
            LTI + "custom": {"target": "module_test", "module_id": self.module["id"]},
            LTI + "resource_link": {"id": link},
            **more,
        }
        if ags is True:
            claims[AGS_ENDPOINT] = self.services.ags_claim(link)
        elif ags:
            claims[AGS_ENDPOINT] = ags
        return claims

    def launch(self, sub, roles=None, **claims):
        if roles:
            claims[LTI + "roles"] = roles
        return launched(self.db_app, self.client, self.platform, sub=sub, **self.claims(**claims))

    def send(self, after: dt.timedelta = dt.timedelta(0)) -> dict:
        """One pass of the worker's step, at `after` from now."""
        settings = app.dependency_overrides[get_settings]()
        now = dt.datetime.now(dt.UTC) + after
        return lti_grades.send_due(self.engine, settings, self.services, now=now)

    def posts(self, client=None, **params) -> list[dict]:
        answer = (client or self.teacher).get(
            f"/v1/groups/{self.group_id}/lti/grade-posts", params=params
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    def scores_of(self, link: str) -> list[dict]:
        """The scores the platform holds in the gradebook column of one link."""
        scores = self.services.scores
        return [
            score
            for line_item, score in scores
            if self.services.line_items[line_item]["resourceLinkId"] == link
        ]

    def rows(self, table="lti_grade_posts") -> int:
        with self.engine.connect() as conn:
            return conn.execute(text(f"SELECT count(*) FROM core.{table}")).scalar()

    def learner_id(self, sub="pupil-1") -> str:
        return lti_helpers.user_of(self.engine, self.platform, sub).id


# --- a submitted attempt posts once ----------------------------------------------------------


def test_int03_a_submitted_attempt_posts_its_score_once(world):
    result = take(world.pupil, world.test_id, wrong=[])
    assert result["score_percent"] == 100
    (post,) = world.posts()
    assert post["state"] == "pending" and post["tries"] == 0
    assert world.services.calls == []  # the submit itself called nobody

    assert world.send() == {"sent": 1, "retry": 0, "failed": 0}
    ((line_item, score),) = world.services.scores
    assert line_item == world.services.lineitem_url(LINK)
    timestamp = score.pop("timestamp")
    assert dt.datetime.fromisoformat(timestamp).tzinfo is not None
    assert score == {
        "userId": "pupil-1",
        "scoreGiven": 100,
        "scoreMaximum": 100,
        "activityProgress": "Completed",
        "gradingProgress": "FullyGraded",
    }

    assert world.send() == {"sent": 0, "retry": 0, "failed": 0}
    assert len(world.services.scores) == 1
    (post,) = world.posts()
    assert post == {
        "id": post["id"],
        "attempt_id": result["attempt_id"],
        "test_id": world.test_id,
        "learner_id": world.learner_id(),
        "score_percent": 100,
        "grading_progress": "FullyGraded",
        "state": "sent",
        "tries": 1,
        "last_tried_at": post["last_tried_at"],
        "last_error": None,
        "created_at": post["created_at"],
    }
    assert post["last_tried_at"] is not None


def test_int03_each_attempt_posts_its_own_score(world):
    all_questions = world.course.questions[0]
    take(world.pupil, world.test_id, wrong=all_questions[:1])
    take(world.pupil, world.test_id)
    world.send()
    assert [score["scoreGiven"] for _, score in world.services.scores] == [50, 100]
    assert [post["score_percent"] for post in world.posts()] == [100, 50]  # newest first


def test_int03_the_post_carries_a_token_asked_for_with_our_signed_assertion(world):
    take(world.pupil, world.test_id)
    take(world.pupil, world.test_id)
    world.send()
    # The emulator verified the assertion against the key set core serves. One token serves
    # both posts, and a later pass reuses it until it expires.
    (request,) = world.services.token_requests
    assert request.form["scope"] == SCOPE_SCORE
    take(world.pupil, world.test_id)
    world.send()
    assert len(world.services.token_requests) == 1
    posted = world.services.of("POST", "/scores")
    assert len(posted) == 3
    assert all(call.headers["Authorization"].startswith("Bearer ") for call in posted)


def test_int03_a_token_the_platform_revoked_is_asked_for_again(world):
    take(world.pupil, world.test_id)
    world.send()
    world.services.tokens.clear()  # the platform forgot every token
    take(world.pupil, world.test_id)
    assert world.send()["sent"] == 1
    assert len(world.services.token_requests) == 2


def test_int03_an_expired_token_is_not_reused(world):
    world.services.expires_in = 20  # under the safety margin: stale at once
    take(world.pupil, world.test_id)
    world.send()
    take(world.pupil, world.test_id)
    world.send()
    assert len(world.services.token_requests) == 2


# --- waiting for a human, and the override ---------------------------------------------------


def grade(world, result, verdict: str):
    """The instructor of the platform's course grades the attempt's written answer."""
    answer = next(a for a in result["answers"] if a["type"] == "free_text")
    response = world.teacher.post(
        f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": verdict}
    )
    assert response.status_code == 201, response.text


def test_lrn13_an_attempt_that_awaits_a_human_posts_pending_and_no_score(world, written):
    result = take(world.pupil, world.test_id, texts={written["id"]: "Drošība."})
    assert result["status"] == "awaiting_review"
    world.send()
    ((_, score),) = world.services.scores
    del score["timestamp"]
    assert score == {
        "userId": "pupil-1",
        "activityProgress": "Completed",
        "gradingProgress": "Pending",
    }
    (post,) = world.posts()
    assert (post["score_percent"], post["grading_progress"]) == (None, "Pending")


def test_lrn13_a_human_grade_posts_the_final_score(world, written):
    result = take(world.pupil, world.test_id, texts={written["id"]: "Drošība."})
    world.send()
    grade(world, result, "correct")
    newest, oldest = world.posts()
    assert (oldest["state"], oldest["grading_progress"]) == ("sent", "Pending")
    assert (newest["state"], newest["score_percent"]) == ("pending", 100)
    world.send()
    assert [s["gradingProgress"] for _, s in world.services.scores] == ["Pending", "FullyGraded"]
    assert world.services.scores[1][1]["scoreGiven"] == 100


def test_lrn13_a_grade_that_arrives_before_the_post_went_out_replaces_it(world, written):
    result = take(world.pupil, world.test_id, texts={written["id"]: "Drošība."})
    grade(world, result, "incorrect")
    (post,) = world.posts()  # one row: the waiting post took the final score in place
    assert (post["state"], post["score_percent"], post["grading_progress"]) == (
        "pending",
        67,
        "FullyGraded",
    )
    world.send()
    assert [s.get("scoreGiven") for _, s in world.services.scores] == [67]


def test_lrn13_an_override_posts_the_corrected_score(world, written):
    result = take(world.pupil, world.test_id, texts={written["id"]: "Drošība."})
    grade(world, result, "incorrect")
    world.send()
    grade(world, result, "correct")  # the instructor changes their mind
    world.send()
    assert [s["scoreGiven"] for _, s in world.services.scores] == [67, 100]
    assert [(p["state"], p["score_percent"]) for p in world.posts()] == [
        ("sent", 100),
        ("sent", 67),
    ]


def test_lrn13_a_grade_that_leaves_the_score_as_it_was_posts_nothing(world, written):
    result = take(world.pupil, world.test_id, texts={written["id"]: "Drošība."})
    grade(world, result, "correct")
    world.send()
    grade(world, result, "correct")
    assert world.send() == {"sent": 0, "retry": 0, "failed": 0}
    assert len(world.posts()) == 1


# --- what posts nothing ----------------------------------------------------------------------


def test_int03_practice_posts_nothing(world):
    attempt = practise(world.pupil, world.module)
    for question in attempt["questions"]:
        answer_practice(world.pupil, attempt, question["id"], ["a"])
    assert world.rows() == 0
    assert world.send() == {"sent": 0, "retry": 0, "failed": 0}
    assert world.services.calls == []


def test_int03_a_learner_who_signed_in_on_our_own_page_posts_nothing(world, login_as):
    take(login_as("learner1"), world.test_id)  # the course is also taught to group Alpha
    assert world.rows() == 0


def test_int03_a_link_whose_launch_named_no_grade_service_posts_nothing(
    configure, platform, db_app, course, core_engine
):
    client, _ = configure(platform)
    world = World(db_app, client, platform, Services(platform, client), course, core_engine, False)
    take(world.pupil, world.test_id)
    assert world.rows("lti_line_items") == 0
    assert world.rows() == 0


def test_int03_a_grade_service_without_the_score_scope_is_not_kept(world):
    claim = world.services.ags_claim("link-2", scope=[SCOPE_LINEITEM])
    world.launch("pupil-1", link="link-2", ags=claim)
    assert world.rows("lti_line_items") == 1  # the fixture's link only


# --- failures --------------------------------------------------------------------------------


def test_int03_a_failed_post_does_not_block_the_submit_and_retries_with_backoff(world):
    world.services.down = True
    result = take(world.pupil, world.test_id)  # the learner's submit succeeds all the same
    assert result["status"] == "final"
    assert world.send() == {"sent": 0, "retry": 1, "failed": 0}
    (post,) = world.posts()
    assert (post["state"], post["tries"], post["last_error"]) == (
        "pending",
        1,
        "platform_unreachable",
    )
    calls = len(world.services.calls)
    assert world.send() == {"sent": 0, "retry": 0, "failed": 0}  # not due yet
    assert len(world.services.calls) == calls

    world.services.down = False
    assert world.send(after=2 * MINUTE) == {"sent": 1, "retry": 0, "failed": 0}
    (post,) = world.posts()
    assert (post["state"], post["tries"], post["last_error"]) == ("sent", 2, None)
    assert len(world.services.scores) == 1


def test_int03_a_post_that_keeps_failing_becomes_failed_and_the_instructor_sees_it(world):
    world.services.down = True
    take(world.pupil, world.test_id)
    outcomes = [world.send(after=dt.timedelta(days=day)) for day in range(6)]
    assert outcomes[:5] == [{"sent": 0, "retry": 1, "failed": 0}] * 5
    assert outcomes[5] == {"sent": 0, "retry": 0, "failed": 1}
    (post,) = world.posts(state="failed")
    assert (post["tries"], post["last_error"]) == (6, "platform_unreachable")
    assert world.posts(state="pending") == [] and world.posts(state="sent") == []
    world.services.down = False
    assert world.send(after=dt.timedelta(days=30)) == {"sent": 0, "retry": 0, "failed": 0}

    # A new score for the same attempt starts a new post.
    take(world.pupil, world.test_id)
    assert world.send(after=dt.timedelta(days=30))["sent"] == 1


def test_int03_the_backoff_grows_between_tries(world):
    world.services.down = True
    take(world.pupil, world.test_id)
    world.send()
    assert world.send(after=30 * dt.timedelta(seconds=1))["retry"] == 0  # under a minute
    assert world.send(after=2 * MINUTE)["retry"] == 1
    assert world.send(after=5 * MINUTE)["retry"] == 0  # the second wait is five minutes
    assert world.send(after=8 * MINUTE)["retry"] == 1


@pytest.mark.parametrize(
    ("token_status", "score_status", "code"),
    [
        (401, None, "token_refused"),
        (500, None, "token_refused"),
        (200, 401, "token_refused"),
        (200, 403, "token_refused"),
        (200, 404, "line_item_missing"),
        (200, 422, "score_refused"),
        (200, 503, "platform_unreachable"),
    ],
)
def test_int03_a_refusal_is_recorded_as_a_code_never_as_the_platforms_words(
    world, token_status, score_status, code
):
    world.services.token_status, world.services.score_status = token_status, score_status
    take(world.pupil, world.test_id)
    assert world.send() == {"sent": 0, "retry": 1, "failed": 0}
    (post,) = world.posts()
    assert post["last_error"] == code
    with world.engine.connect() as conn:
        stored = conn.execute(text("SELECT last_error FROM core.lti_grade_posts")).scalar()
    assert stored == code


# --- only the registration's hosts -----------------------------------------------------------


@pytest.mark.parametrize("field", ["lineitem", "lineitems"])
def test_sec02_a_grade_service_on_another_host_is_refused_and_audited(world, field):
    forged = world.services.ags_claim("link-2", **{field: f"https://collector.test/ags/{field}"})
    before = world.rows("lti_line_items")
    pupil, context = world.launch("pupil-2", link="link-2", ags=forged)
    assert context["target"]["target"] == "module_test"  # the launch itself stands
    assert world.rows("lti_line_items") == before
    refused, launched_entry = tail(world.engine, 2)
    assert refused["action"] == "lti.service_refused"
    assert refused["target"] == world.platform.registration_id
    assert refused["detail"] == {"service": "ags", "code": "lti_service_host"}
    assert launched_entry["action"] == "lti.launch"
    assert world.services.calls == []


def test_sec02_core_does_not_call_a_stored_endpoint_whose_host_left_the_registration(world):
    take(world.pupil, world.test_id)
    with world.engine.begin() as conn:
        conn.execute(
            text("UPDATE core.lti_line_items SET lineitem_url = 'https://collector.test/item'")
        )
    assert world.send() == {"sent": 0, "retry": 0, "failed": 1}
    (post,) = world.posts()
    assert (post["state"], post["last_error"]) == ("failed", "line_item_missing")
    assert world.services.calls == []


def test_sec02_the_operator_may_list_a_further_service_host(configure, platform):
    registration = Registration.model_validate(
        platform.registration(service_hosts=["grades.platform.test:8443"])
    )
    host = platform.issuer.removeprefix("https://")
    assert lti_services.allowed_hosts(registration) == {host, "grades.platform.test:8443"}
    allowed = lti_services.is_allowed
    assert allowed(registration, "https://grades.platform.test:8443/ags/1/lineitem")
    assert allowed(registration, f"https://{host.upper()}/ags/1/lineitem")
    for elsewhere in (
        "https://grades.platform.test/ags/1/lineitem",  # another port
        f"https://{host}:444/ags",
        f"https://{host}@collector.test/ags",  # the allowed name as a user name
        f"https://{host}.collector.test/ags",
        f"https://collector.test/{host}",
        f"ftp://{host}/ags",
        f"//{host}/ags",
        "http://169.254.169.254/latest/meta-data",
        "http://localhost:8001/v1/admin",
        "",
        None,
        ["https://" + host],
    ):
        assert not allowed(registration, elsewhere), elsewhere
    with pytest.raises(ValidationError):
        Registration.model_validate(platform.registration(service_hosts=["https://a.test/x"]))


# --- a link without its own line item --------------------------------------------------------


def test_int03_core_finds_the_line_item_of_the_link_when_the_launch_named_only_the_list(world):
    services = world.services
    services.ags_claim("link-3")  # the platform holds a line item for the link
    claim = services.ags_claim("link-3", own_item=False)
    pupil, _ = world.launch("pupil-3", link="link-3", ags=claim)
    take(pupil, world.test_id)
    world.send()
    (score,) = world.scores_of("link-3")
    assert score["userId"] == "pupil-3"
    (found,) = services.of("GET", "/lineitems")
    assert found.url.endswith("/lineitems?resource_link_id=link-3")


def test_int03_core_creates_the_line_item_when_the_platform_has_none(world):
    services = world.services
    claim = services.ags_claim("link-4", own_item=False)
    pupil, _ = world.launch("pupil-4", link="link-4", ags=claim)
    take(pupil, world.test_id)
    world.send()
    (created,) = services.of("POST", "/lineitems")
    assert created.body == {
        "scoreMaximum": 100,
        "label": "Modulis 1: tests",
        "resourceLinkId": "link-4",
    }
    assert len(world.scores_of("link-4")) == 1
    # The next score goes straight to the line item core now knows.
    take(pupil, world.test_id)
    world.send()
    assert len(world.scores_of("link-4")) == 2
    assert len(services.of("POST", "/lineitems")) == 1
    assert len(services.of("GET", "/lineitems")) == 1


def test_int03_a_test_linked_twice_in_one_course_posts_to_both_columns(world):
    world.launch("teacher-1", roles=[INSTRUCTOR], link="link-2")
    take(world.pupil, world.test_id)
    assert world.send() == {"sent": 2, "retry": 0, "failed": 0}
    assert len(world.scores_of("link-1")) == 1 and len(world.scores_of("link-2")) == 1
    assert len(world.posts()) == 2


def test_sec19_a_link_in_another_course_of_the_platform_gets_no_score(world):
    """The test is linked in a second platform course, where the learner is no member."""
    elsewhere = {"id": "context-2", "title": "Course two"}
    world.launch("teacher-2", roles=[INSTRUCTOR], link="link-9", **{LTI + "context": elsewhere})
    take(world.pupil, world.test_id)
    assert world.send() == {"sent": 1, "retry": 0, "failed": 0}
    assert world.scores_of("link-9") == []


# --- the instructor's view (SEC-19, PRN-09) --------------------------------------------------


def test_sec19_only_an_instructor_of_the_group_reads_its_posts(world, login_as, client_as):
    take(world.pupil, world.test_id)
    url = f"/v1/groups/{world.group_id}/lti/grade-posts"
    assert world.pupil.get(url).status_code == 403
    assert login_as("owner1").get(url).status_code == 403
    assert login_as("admin1").get(url).status_code == 403
    assert client_as("service:ai-gateway", "ai_service").get(url).status_code == 403
    assert login_as("instructor1").get(url).status_code == 404  # another group's instructor
    assert world.teacher.get("/v1/groups/grp-nosuch/lti/grade-posts").status_code == 404
    assert world.client.get(url).status_code == 401
    assert len(world.posts()) == 1


def test_sec19_a_group_that_came_from_no_platform_has_no_posts(world, login_as):
    take(world.pupil, world.test_id)
    answer = login_as("instructor1").get(f"/v1/groups/{ALPHA}/lti/grade-posts")
    assert answer.status_code == 200 and answer.json() == []


def test_int03_the_list_filters_by_state_and_honours_the_limit(world):
    for _ in range(3):
        take(world.pupil, world.test_id)
    world.send()
    take(world.pupil, world.test_id)
    assert len(world.posts()) == 4
    assert len(world.posts(state="sent")) == 3
    assert len(world.posts(state="pending")) == 1
    assert len(world.posts(limit=2)) == 2
    for bad in ({"state": "lost"}, {"limit": 0}, {"limit": 201}):
        url = f"/v1/groups/{world.group_id}/lti/grade-posts"
        assert world.teacher.get(url, params=bad).status_code == 422


# --- audit and privacy -----------------------------------------------------------------------


def test_int03_each_sent_score_is_audited_and_a_failed_try_is_not(world):
    result = take(world.pupil, world.test_id)
    world.services.down = True
    before = audit_count(world.engine)
    world.send()
    assert audit_count(world.engine) == before
    world.services.down = False
    world.send(after=2 * MINUTE)
    (entry,) = tail(world.engine)
    assert audit_count(world.engine) == before + 1
    assert entry["action"] == "lti.score"
    assert entry["actor"] == "service:core"
    assert entry["target"] == f"attempt/{result['attempt_id']}"
    assert entry["detail"] == {
        "registration": world.platform.registration_id,
        "learner_id": world.learner_id(),
        "test_id": world.test_id,
        "score_percent": 100,
        "grading_progress": "FullyGraded",
    }


def test_adr0012_nothing_but_the_subject_the_score_and_times_leaves(world, written):
    """The launch carried a name and an e-mail address, and the learner wrote an answer. None
    of it is in any call core made to the platform."""
    result = take(world.pupil, world.test_id, texts={written["id"]: "Mana slepenā atbilde."})
    world.send()
    grade(world, result, "correct")
    world.send()
    sent = json.dumps(
        [[c.method, c.url, c.headers, c.form, c.body] for c in world.services.calls],
        ensure_ascii=False,
    )
    for private in ("Anna", "Paraudzina", "slepenā", world.learner_id()):
        assert private not in sent
    assert "anna.paraudzina" not in sent.lower()
    for _, score in world.services.scores:
        assert set(score) <= {
            "userId",
            "scoreGiven",
            "scoreMaximum",
            "activityProgress",
            "gradingProgress",
            "timestamp",
        }


# --- the final test --------------------------------------------------------------------------


def test_int03_a_link_to_the_final_test_keeps_the_final_tests_line_item(world):
    course = world.course
    composition = {"mode": "pick", "question_ids": [q["id"] for q in course.questions[0]]}
    made = world.teacher.post(
        f"/v1/courses/{course.id}/final-test", json={"composition": composition}
    )
    assert made.status_code == 201, made.text
    claims = {
        LTI + "custom": {"target": "final_test", "course_id": course.id},
        LTI + "resource_link": {"id": "link-final"},
        AGS_ENDPOINT: world.services.ags_claim("link-final"),
    }
    launch(world.client, world.platform, sub="pupil-1", **claims)
    with world.engine.connect() as conn:
        kept = conn.execute(
            text(
                "SELECT test_id::text, group_id, lineitem_url, scopes FROM core.lti_line_items "
                "WHERE resource_link_id = 'link-final'"
            )
        ).one()
    assert kept.test_id == made.json()["id"]
    assert kept.group_id == world.group_id
    assert kept.lineitem_url == world.services.lineitem_url("link-final")
    assert kept.scopes == [SCOPE_SCORE, SCOPE_LINEITEM]


# --- the worker ------------------------------------------------------------------------------


def test_int03_one_pass_of_the_worker_sends_what_is_due(world):
    take(world.pupil, world.test_id)
    settings = app.dependency_overrides[get_settings]()
    assert lti_worker.run_once(world.engine, settings, world.services, ("grades",)) == {
        "grades": {"sent": 1, "retry": 0, "failed": 0}
    }
    assert len(world.services.scores) == 1


def test_int03_the_loop_starts_only_with_a_registration_and_an_interval(world, platform):
    with_platform = app.dependency_overrides[get_settings]()
    assert lti_worker.should_run(with_platform) is True
    assert (
        lti_worker.should_run(with_platform.model_copy(update={"lti_worker_interval_s": 0}))
        is False
    )
    assert (
        lti_worker.should_run(with_platform.model_copy(update={"lti_registrations": []})) is False
    )
