"""INT-05, ADR-0012: learning events go out as xAPI statements (#263).

The record store is `Store`, which stands in for core's outbound HTTP seam, so no call leaves the
process. A test drives the worker's step by hand: `send` runs one pass of the outbox.
"""

import datetime as dt
import json

import pytest
from sqlalchemy import text

from app import lti_worker, xapi
from app.config import Settings, get_settings
from app.lti_services import PlatformUnreachable, Reply
from app.main import app
from tests import courses_helpers
from tests.conftest import PASSWORD, SECRET
from tests.courses_helpers import ID
from tests.dashboard_helpers import build_course, take, view_all
from tests.questions_helpers import approved_question, free_text_body
from tests.test_practice_api import answer as answer_practice
from tests.test_practice_api import practise

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

ENDPOINT = "https://lrs.example.org/xapi"
SALT = "a-private-salt-of-length"
VERBS = {
    "viewed": "http://id.tincanapi.com/verb/viewed",
    "completed": "http://adlnet.gov/expapi/verbs/completed",
    "scored": "http://adlnet.gov/expapi/verbs/scored",
    "overrode": "urn:zs:xapi:verb:overrode-grade",
}


class Store:
    """The record store: keeps what it is sent, and can be made to fail."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict, dict]] = []
        self.status = 204
        self.down = False

    def __call__(self, method, url, headers, form, body) -> Reply:
        if self.down:
            raise PlatformUnreachable("ConnectError")
        self.calls.append((method, url, headers, body))
        return Reply(self.status)

    @property
    def statements(self) -> list[dict]:
        return [body for *_, body in self.calls]


def settings_of(**more) -> Settings:
    return Settings(jwt_secret=SECRET, dev_user_password=PASSWORD, **more)


@pytest.fixture
def store(monkeypatch):
    """A record store is configured. The outbox queues, the worker's step sends."""
    settings = settings_of(
        xapi_endpoint=ENDPOINT, xapi_key="key", xapi_secret="secret", xapi_actor_salt=SALT
    )
    app.dependency_overrides[get_settings] = lambda: settings
    monkeypatch.setattr(xapi, "get_settings", lambda: settings)
    return Store()


@pytest.fixture
def course(login_as, catalog):
    return build_course(login_as("instructor1"), login_as("owner1"), [[["a"], ["b"]]])


@pytest.fixture(autouse=True)
def empty_outbox(core_engine):
    yield
    with core_engine.begin() as conn:
        conn.execute(text("DELETE FROM xapi_outbox"))


class Outbox:
    def __init__(self, engine, store) -> None:
        self.engine, self.store = engine, store

    def rows(self, state=None) -> list:
        query = (
            "SELECT kind, statement, state, tries, last_error FROM xapi_outbox ORDER BY created_at"
        )
        if state:
            query = query.replace("ORDER", f"WHERE state = '{state}' ORDER")
        with self.engine.connect() as conn:
            return conn.execute(text(query)).all()

    def kinds(self) -> list[str]:
        return [row.kind for row in self.rows()]

    def send(self, after: dt.timedelta = dt.timedelta(0)) -> dict:
        settings = app.dependency_overrides[get_settings]()
        now = dt.datetime.now(dt.UTC) + after
        return xapi.send_due(self.engine, settings, self.store, now=now)


@pytest.fixture
def outbox(core_engine, store):
    return Outbox(core_engine, store)


def grade(teacher, result, verdict):
    answer = next(a for a in result["answers"] if a["type"] == "free_text")
    response = teacher.post(f"/v1/answers/{answer['answer_id']}/grades", json={"verdict": verdict})
    assert response.status_code == 201, response.text


# --- off by default --------------------------------------------------------------------------


def test_int05_with_no_record_store_nothing_is_queued_or_sent(
    login_as, course, core_engine, monkeypatch
):
    monkeypatch.setattr(xapi, "get_settings", lambda: settings_of())
    learner = login_as("learner1")
    view_all(learner, course.modules[0])
    take(learner, course.modules[0]["test_id"])
    assert Outbox(core_engine, Store()).rows() == []
    store = Store()
    done = xapi.send_due(core_engine, settings_of(), store)
    assert done == {"sent": 0, "retry": 0, "failed": 0}
    assert store.calls == []


def test_int05_a_store_needs_a_private_salt():
    with pytest.raises(ValueError, match="XAPI_ACTOR_SALT"):
        settings_of(xapi_endpoint=ENDPOINT)
    with pytest.raises(ValueError, match="XAPI_ENDPOINT"):
        settings_of(xapi_endpoint="lrs.example.org", xapi_actor_salt=SALT)


# --- one statement per event -----------------------------------------------------------------


def test_int05_a_module_viewed_is_one_statement_for_the_first_slide_only(login_as, course, outbox):
    learner, module = login_as("learner1"), course.modules[0]
    view_all(learner, module)
    view_all(learner, module)
    ((row,),) = [(r,) for r in outbox.rows()]
    assert row.kind == "module_viewed"
    statement = row.statement
    assert statement["verb"]["id"] == VERBS["viewed"]
    assert statement["object"]["id"] == f"urn:zs:module:{module['id']}"


def test_int05_a_submitted_attempt_is_one_statement_with_its_result(login_as, course, outbox):
    learner, module = login_as("learner1"), course.modules[0]
    take(learner, module["test_id"], wrong=[])
    ((row,),) = [(r,) for r in outbox.rows()]
    statement = row.statement
    assert statement["verb"]["id"] == VERBS["completed"]
    assert statement["object"]["id"].startswith("urn:zs:attempt:")
    assert statement["context"]["contextActivities"]["parent"][0]["id"] == (
        f"urn:zs:test:{module['test_id']}"
    )
    assert statement["result"]["score"]["scaled"] == 1.0
    assert statement["result"]["success"] is True


def test_int05_an_attempt_that_awaits_a_human_states_no_score(login_as, course, outbox):
    teacher, owner, module = login_as("instructor1"), login_as("owner1"), course.modules[0]
    written = approved_question(teacher, owner, module, free_text_body(module))
    take(login_as("learner1"), module["test_id"], texts={written["id"]: "Drošība."})
    (row,) = outbox.rows()
    assert row.statement["result"] == {"completion": True}


def test_int05_a_human_grade_is_given_then_overridden(login_as, course, outbox):
    teacher, owner, module = login_as("instructor1"), login_as("owner1"), course.modules[0]
    written = approved_question(teacher, owner, module, free_text_body(module))
    result = take(login_as("learner1"), module["test_id"], texts={written["id"]: "Drošība."})
    grade(teacher, result, "incorrect")
    grade(teacher, result, "correct")
    assert outbox.kinds() == ["attempt_submitted", "grade_given", "grade_overridden"]
    given, overridden = (row.statement for row in outbox.rows()[1:])
    assert given["verb"]["id"] == VERBS["scored"]
    assert overridden["verb"]["id"] == VERBS["overrode"]
    assert given["result"]["score"]["scaled"] < overridden["result"]["score"]["scaled"] == 1.0
    assert overridden["result"]["extensions"] == {xapi.EVALUATED_BY: "human"}
    assert overridden["object"]["id"].startswith("urn:zs:answer:")


# --- the actor ------------------------------------------------------------------------------


def test_int05_adr0012_the_actor_is_a_pseudonym_without_name_or_id(login_as, course, outbox):
    module = course.modules[0]
    view_all(login_as("learner1"), module)
    take(login_as("learner1"), module["test_id"])
    take(login_as("learner2"), module["test_id"])
    rows = outbox.rows()
    actors = [row.statement["actor"] for row in rows]
    assert {a["account"]["homePage"] for a in actors} == {"urn:zs:learner"}
    names = [a["account"]["name"] for a in actors]
    assert names[0] == names[1] != names[2]  # one learner, one name
    dump = json.dumps([row.statement for row in rows])
    for username in ("learner1", "learner2"):
        assert username not in dump and ID[username] not in dump
    assert "mbox" not in dump and '"name": "learner' not in dump
    assert (
        names[0] == xapi.actor(settings_of(xapi_actor_salt=SALT), ID["learner1"])["account"]["name"]
    )


# --- practice and tutor stay in --------------------------------------------------------------


def test_int05_adr0012_practice_attempts_send_nothing(login_as, course, outbox):
    learner, module = login_as("learner1"), course.modules[0]
    attempt = practise(learner, module)
    for question in attempt["questions"]:
        answer_practice(learner, attempt, question["id"], ["a"])
    assert outbox.rows() == []


# --- the outbox and its retries --------------------------------------------------------------


def test_int05_a_statement_is_sent_once_with_the_stores_credentials(login_as, course, outbox):
    take(login_as("learner1"), course.modules[0]["test_id"])
    assert outbox.send() == {"sent": 1, "retry": 0, "failed": 0}
    ((method, url, headers, body),) = outbox.store.calls
    assert method == "PUT" and url == f"{ENDPOINT}/statements?statementId={body['id']}"
    assert headers["X-Experience-API-Version"] == "1.0.3"
    assert headers["Authorization"].startswith("Basic ")
    assert outbox.send() == {"sent": 0, "retry": 0, "failed": 0}  # nothing twice
    assert [r.state for r in outbox.rows()] == ["sent"]


def test_int05_a_failed_send_retries_from_the_outbox_with_a_growing_wait(login_as, course, outbox):
    take(login_as("learner1"), course.modules[0]["test_id"])
    outbox.store.down = True
    assert outbox.send() == {"sent": 0, "retry": 1, "failed": 0}
    assert outbox.send() == {"sent": 0, "retry": 0, "failed": 0}  # not due yet
    (row,) = outbox.rows()
    assert (row.state, row.tries, row.last_error) == ("pending", 1, "store_unreachable")
    outbox.store.down = False
    assert outbox.send(after=dt.timedelta(minutes=2)) == {"sent": 1, "retry": 0, "failed": 0}
    (row,) = outbox.rows()
    assert (row.state, row.tries, row.last_error) == ("sent", 2, None)
    assert len(outbox.store.statements) == 1


def test_int05_a_store_that_refuses_ends_in_failed_after_the_tries(login_as, course, outbox):
    take(login_as("learner1"), course.modules[0]["test_id"])
    outbox.store.status = 401
    settings = app.dependency_overrides[get_settings]()
    results = [outbox.send(after=dt.timedelta(days=day)) for day in range(settings.xapi_max_tries)]
    assert results[-1] == {"sent": 0, "retry": 0, "failed": 1}
    (row,) = outbox.rows()
    assert (row.state, row.last_error) == ("failed", "store_refused_credentials")
    assert outbox.send(after=dt.timedelta(days=30)) == {"sent": 0, "retry": 0, "failed": 0}


def test_int05_the_worker_runs_the_xapi_kind(login_as, course, outbox, core_engine):
    take(login_as("learner1"), course.modules[0]["test_id"])
    settings = app.dependency_overrides[get_settings]()
    assert lti_worker.should_run(settings)
    done = lti_worker.run_once(core_engine, settings, outbox.store, ("xapi",))
    assert done == {"xapi": {"sent": 1, "retry": 0, "failed": 0}}
    assert not lti_worker.should_run(settings_of())  # no platform, no store: no loop
