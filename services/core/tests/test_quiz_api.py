"""LRN-06, LRN-09, LRN-11, CNT-05: the lesson test loop through the API, on a real Postgres.

Content comes from `tests/fixtures/quiz_content` (invented, clearly fake). Lesson 8.1 has eight
servable questions; 8.1-01 and 8.1-04 are critical; 8.2 follows it in the same module.
"""

import json
import random
import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.config import get_settings as settings_dependency
from app.content_loader import load_content
from app.routes_quiz import get_rng
from tests import content_db
from tests.conftest import PASSWORD, SECRET

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "quiz_content"
RIGHT = {
    "q-8.1-01": {"option": "right"},
    "q-8.1-02": {"value": True},
    "q-8.1-03": {"order": ["first", "second", "third"]},
    "q-8.1-04": {"zone": "left"},
    "q-8.1-05": {"option": "agree"},
    "q-8.1-06": {"value": False},
    "q-8.1-07": {"option": "b"},
    "q-8.1-08": {"value": True},
    "q-8.2-01": {"option": "ok"},
}
CRITICAL = {"q-8.1-01", "q-8.1-04"}
FORBIDDEN_KEYS = {"answer", "explanation", "correct", "is_correct", "critical", "source"}


@pytest.fixture
def make_world(core_engine, db_app, tmp_path):
    """Load the quiz fixture content and set the quiz rules. Returns the world."""
    content_db.wipe(core_engine)
    root = tmp_path / "content"
    shutil.copytree(FIXTURES, root)
    load_content(core_engine, root, on_approved=lambda e: None)

    def build(seed: int = 1, **rules) -> SimpleNamespace:
        db_app.dependency_overrides[settings_dependency] = lambda: Settings(
            jwt_secret=SECRET, dev_user_password=PASSWORD, content_dir=str(root), **rules
        )
        db_app.dependency_overrides[get_rng] = lambda: random.Random(seed)
        return SimpleNamespace(engine=core_engine, root=root)

    return build


@pytest.fixture
def world(make_world):
    return make_world(quiz_test_size=4)


def start(client, lesson="8.1", lang="en"):
    return client.post(f"/v1/lessons/{lesson}/attempts?lang={lang}")


def wrong_answer(question):
    """An answer the server must grade as wrong, built from the public question only."""
    options = [o["id"] for o in question["options"]]
    kind = question["type"]
    if kind == "single_choice":
        return {"option": next(o for o in options if o != RIGHT[question["id"]]["option"])}
    if kind == "true_false":
        return {"value": not RIGHT[question["id"]]["value"]}
    if kind == "order":
        return {"order": list(reversed(RIGHT[question["id"]]["order"]))}
    return {"zone": next(o for o in options if o != RIGHT[question["id"]]["zone"])}


def answers_for(attempt, wrong=()):
    return {
        q["id"]: wrong_answer(q) if q["id"] in wrong else RIGHT[q["id"]]
        for q in attempt["questions"]
    }


def submit(client, attempt, wrong=(), lang="en", answers=None):
    body = {"answers": answers if answers is not None else answers_for(attempt, wrong)}
    return client.post(f"/v1/attempts/{attempt['id']}/submit?lang={lang}", json=body)


def walk_keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from walk_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from walk_keys(inner)


def rows(engine, sql, **params):
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text(sql), params).mappings()]


# --- what a learner may see before submitting ------------------------------------------------


def test_lrn06_questions_never_carry_the_answer_or_the_explanation(world, login_as):
    attempt = start(login_as("learner1")).json()
    raw = json.dumps(attempt)
    assert not FORBIDDEN_KEYS & set(walk_keys(attempt))
    assert "explanation" not in raw.lower()
    assert "FIXTURE explanation" not in raw
    assert all(q["text"].startswith("FIXTURE") for q in attempt["questions"])


def test_lrn06_the_read_route_hides_them_too_while_the_attempt_is_open(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    again = learner.get(f"/v1/attempts/{attempt['id']}?lang=en").json()
    assert again["state"] == "open" and "result" not in again
    assert not FORBIDDEN_KEYS & set(walk_keys(again))


def test_order_items_are_not_served_in_the_answer_order(world, login_as):
    for username in ("learner1", "learner2", "learner3"):
        attempt = start(login_as(username)).json()
        order = [q for q in attempt["questions"] if q["type"] == "order"]
        for q in order:
            assert [o["id"] for o in q["options"]] != RIGHT[q["id"]]["order"]


def test_first_attempt_holds_critical_questions_and_serves_only_approved_types(world, login_as):
    attempt = start(login_as("learner1")).json()
    ids = {q["id"] for q in attempt["questions"]}
    assert attempt["kind"] == "first" and attempt["number"] == 1
    assert len(ids) == 4
    assert CRITICAL <= ids
    assert not ids & {"q-8.1-09", "q-8.1-10"}  # a draft, and a type the test cannot serve
    assert {q["type"] for q in attempt["questions"]} <= {
        "single_choice",
        "true_false",
        "order",
        "tap_on_picture",
    }


def test_four_question_types_work_including_one_with_a_picture(make_world, login_as):
    make_world(quiz_test_size=8)
    attempt = start(login_as("learner1")).json()
    assert {q["type"] for q in attempt["questions"]} == {
        "single_choice",
        "true_false",
        "order",
        "tap_on_picture",
    }
    tap = next(q for q in attempt["questions"] if q["type"] == "tap_on_picture")
    assert tap["image"]["url"] == "/v1/content/images/module-08/fixture-picture.svg"
    assert [o["id"] for o in tap["options"]] == ["left", "right"]
    assert tap["options"][0]["area"] == {"x": 5, "y": 20, "w": 40, "h": 60}
    result = submit(login_as("learner1"), attempt).json()
    assert result["passed"] is True
    assert all(item["correct"] for item in result["feedback"])


def test_questions_follow_the_requested_language(world, login_as):
    learner = login_as("learner1")
    lv = start(learner, lang="lv").json()
    assert all(q["text"].startswith("TESTA") for q in lv["questions"])
    result = submit(learner, lv, wrong={"q-8.1-01"}, lang="lv").json()
    feedback = next(f for f in result["feedback"] if f["question_id"] == "q-8.1-01")
    assert feedback["explanation"] == "TESTA skaidrojums viens"


# --- feedback, R1, R2 ------------------------------------------------------------------------


def test_lrn11_feedback_names_right_or_wrong_the_reason_and_the_source(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    result = submit(learner, attempt, wrong={"q-8.1-04"}).json()
    by_id = {f["question_id"]: f for f in result["feedback"]}
    assert len(by_id) == 4
    assert by_id["q-8.1-04"]["correct"] is False
    assert by_id["q-8.1-04"]["explanation"] == "FIXTURE explanation four"
    assert by_id["q-8.1-04"]["source"] == {
        "doc": "Fixture Document",
        "date": "2026-01-01",
        "section": "Fixture 4",
    }
    assert by_id["q-8.1-01"]["correct"] is True
    assert by_id["q-8.1-01"]["explanation"] == "FIXTURE explanation one"
    assert by_id["q-8.1-01"]["question_version"] == 1


def test_feedback_names_lesson_blocks_and_source_for_a_later_explain_action(make_world, login_as):
    """Ticket 09 can start "explain this, with sources" from these fields. No AI runs here."""
    make_world(quiz_test_size=8)
    learner = login_as("learner1")
    result = submit(learner, start(learner).json(), wrong={"q-8.1-04", "q-8.1-06"}).json()
    by_id = {f["question_id"]: f for f in result["feedback"]}
    assert by_id["q-8.1-04"]["lesson_id"] == "8.1"
    assert by_id["q-8.1-04"]["blocks"] == ["picture"]
    assert by_id["q-8.1-04"]["source"]["section"] == "Fixture 4"
    assert by_id["q-8.1-06"]["blocks"] == []  # no mapping: the whole lesson
    assert all(f["lesson_id"] == "8.1" for f in result["feedback"])


def test_r1_pass_opens_the_next_lesson(world, login_as):
    learner = login_as("learner1")
    before = learner.get("/v1/me/progress?lang=en").json()
    assert [(x["lesson_id"], x["status"], x["locked"]) for x in before["lessons"]] == [
        ("8.1", "not_started", False),
        ("8.2", "not_started", True),
    ]
    assert before["next_lesson_id"] == "8.1"
    assert start(learner, "8.2").status_code == 409  # locked

    attempt = start(learner).json()
    result = submit(learner, attempt).json()

    assert result["passed"] is True and result["score_percent"] == 100
    assert result["next_lesson"] == {"id": "8.2", "title": "FIXTURE second lesson"}
    assert "missed_part" not in result and "retry" not in result
    assert result["progress"]["status"] == "passed"
    assert result["progress"]["passed_lesson_version"] == 1
    after = learner.get("/v1/me/progress?lang=en").json()
    assert [(x["lesson_id"], x["status"], x["locked"]) for x in after["lessons"]] == [
        ("8.1", "passed", False),
        ("8.2", "not_started", False),
    ]
    assert after["next_lesson_id"] == "8.2"
    assert start(learner, "8.2").status_code == 201


def test_locked_and_passed_lessons_answer_409_with_a_code(world, login_as):
    learner = login_as("learner1")
    locked = start(learner, "8.2")
    assert (locked.status_code, locked.json()["code"]) == (409, "lesson_locked")
    submit(learner, start(learner).json())
    passed = start(learner)
    assert (passed.status_code, passed.json()["code"]) == (409, "already_passed")


def test_r1_critical_rule_blocks_a_pass_at_a_score_above_the_mark(make_world, login_as):
    make_world(quiz_test_size=8)  # eight questions: seven right is 88 percent
    learner = login_as("learner1")
    attempt = start(learner).json()
    result = submit(learner, attempt, wrong={"q-8.1-04"}).json()
    assert result["score_percent"] == 88
    assert (result["critical_total"], result["critical_missed"]) == (2, 1)
    assert result["passed"] is False
    assert learner.get("/v1/me/progress").json()["next_lesson_id"] == "8.1"


def test_r1_non_critical_misses_pass_at_exactly_the_mark(make_world, login_as):
    make_world(quiz_test_size=5)  # five questions: four right is 80 percent
    learner = login_as("learner1")
    attempt = start(learner).json()
    spare = next(q["id"] for q in attempt["questions"] if q["id"] not in CRITICAL)
    result = submit(learner, attempt, wrong={spare}).json()
    assert (result["correct"], result["total"], result["score_percent"]) == (4, 5, 80)
    assert result["passed"] is True


def test_r1_just_below_the_mark_fails(make_world, login_as):
    make_world(quiz_test_size=5)
    learner = login_as("learner1")
    attempt = start(learner).json()
    spare = [q["id"] for q in attempt["questions"] if q["id"] not in CRITICAL][:2]
    result = submit(learner, attempt, wrong=set(spare)).json()
    assert result["score_percent"] == 60 and result["passed"] is False


def test_rules_are_configuration_pass_mark_and_critical_rule(make_world, login_as):
    make_world(quiz_test_size=5, quiz_pass_mark_percent=100)
    learner = login_as("learner1")
    attempt = start(learner).json()
    spare = next(q["id"] for q in attempt["questions"] if q["id"] not in CRITICAL)
    result = submit(learner, attempt, wrong={spare}).json()
    assert result["rules"]["pass_mark_percent"] == 100
    assert result["passed"] is False

    make_world(quiz_test_size=8, quiz_critical_must_pass=False)
    other = login_as("learner2")
    attempt = start(other).json()
    assert submit(other, attempt, wrong={"q-8.1-04"}).json()["passed"] is True


def test_r2_fail_shows_the_missed_part_then_the_retry(world, login_as):
    learner = login_as("learner1")
    first = start(learner).json()
    first_ids = {q["id"] for q in first["questions"]}
    result = submit(learner, first, wrong={"q-8.1-04"}).json()

    assert result["passed"] is False
    missed = result["missed_part"]
    assert missed["question_ids"] == ["q-8.1-04"]
    assert missed["whole_lesson"] is False
    assert missed["blocks"] == {
        "picture": {"path": "module-08/images/fixture-picture.svg", "alt": "FIXTURE picture"}
    }
    retry = result["retry"]
    assert retry["requested"] == 3
    assert retry["attempt"]["kind"] == "retry" and retry["attempt"]["number"] == 2
    retry_ids = [q["id"] for q in retry["attempt"]["questions"]]
    assert len(retry_ids) == 3
    # The missed critical question returns; the other two are new (four unseen were left).
    assert "q-8.1-04" in retry_ids
    assert not (set(retry_ids) - {"q-8.1-04"}) & first_ids
    assert (retry["new_questions"], retry["pool_too_small"]) == (2, False)
    assert not FORBIDDEN_KEYS & set(walk_keys(retry["attempt"]))
    assert result["progress"]["status"] == "in_progress"
    assert learner.get("/v1/me/progress").json()["next_lesson_id"] == "8.1"


def test_r2_every_missed_critical_question_is_in_the_retry_even_beyond_the_size(
    make_world, login_as
):
    make_world(quiz_test_size=4, quiz_retry_questions=1)  # a retry of one, two critical missed
    learner = login_as("learner1")
    first = start(learner).json()
    result = submit(learner, first, wrong=CRITICAL).json()
    retry = result["retry"]
    ids = {q["id"] for q in retry["attempt"]["questions"]}
    assert ids == CRITICAL
    assert retry["requested"] == 2  # max(configured 1, two missed critical questions)
    assert (retry["new_questions"], retry["pool_too_small"]) == (0, False)


def test_r2_the_missed_critical_question_returns_on_every_following_retry(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    for _ in range(3):
        result = submit(learner, attempt, wrong={"q-8.1-04"}).json()
        assert result["passed"] is False
        attempt = result["retry"]["attempt"]
        assert "q-8.1-04" in {q["id"] for q in attempt["questions"]}


def test_r2_fail_repeat_pass_end_to_end(world, login_as):
    learner = login_as("learner1")
    first = start(learner).json()
    failed = submit(learner, first, wrong={"q-8.1-04"}).json()
    # Starting again hands back the retry the failure opened, not a new first attempt.
    resumed = start(learner)
    assert resumed.status_code == 200
    assert resumed.json()["id"] == failed["retry"]["attempt"]["id"]
    assert resumed.json()["missed_part"]["question_ids"] == ["q-8.1-04"]
    retry = resumed.json()

    passed = submit(learner, retry).json()

    assert passed["passed"] is True and passed["kind"] == "retry"
    assert passed["next_lesson"]["id"] == "8.2"
    progress = learner.get("/v1/me/progress").json()
    assert progress["lessons"][0]["status"] == "passed"
    assert progress["lessons"][0]["attempts"] == 2
    assert progress["next_lesson_id"] == "8.2"


def test_r2_a_second_fail_opens_another_retry(world, login_as):
    learner = login_as("learner1")
    first = start(learner).json()
    one = submit(learner, first, wrong={"q-8.1-04"}).json()
    retry = one["retry"]["attempt"]
    two = submit(learner, retry, wrong={"q-8.1-04"}).json()
    assert two["passed"] is False
    assert two["retry"]["attempt"]["number"] == 3
    # Six of eight questions are seen now: the critical one returns, two new ones fill the rest.
    assert two["retry"]["new_questions"] == 2
    assert len(two["retry"]["attempt"]["questions"]) == 3


def test_r2_a_pool_too_small_is_reported_not_an_error(make_world, login_as):
    make_world(quiz_test_size=7)  # seven seen, one new: fewer than the two places left
    learner = login_as("learner1")
    first = start(learner).json()
    seen = {q["id"] for q in first["questions"]}
    response = submit(learner, first, wrong={"q-8.1-04"})
    assert response.status_code == 200
    retry = response.json()["retry"]
    ids = [q["id"] for q in retry["attempt"]["questions"]]
    assert (retry["requested"], retry["new_questions"], retry["pool_too_small"]) == (3, 1, True)
    assert len(ids) == 3 and len(set(ids) - seen) == 1
    assert "q-8.1-04" in ids  # the missed critical question is one of them


def test_r2_a_question_without_a_block_mapping_sends_the_learner_to_the_whole_lesson(
    make_world, login_as
):
    make_world(quiz_test_size=8)
    learner = login_as("learner1")
    attempt = start(learner).json()
    result = submit(learner, attempt, wrong={"q-8.1-06", "q-8.1-04"}).json()  # 06 maps to no block
    assert result["missed_part"]["whole_lesson"] is True
    assert set(result["missed_part"]["blocks"]) == {
        "key_point",
        "explanation",
        "steps",
        "picture",
        "common_mistake",
        "remember",
    }


def test_r2_missed_blocks_are_the_union_of_what_the_wrong_questions_test(make_world, login_as):
    make_world(quiz_test_size=8)
    learner = login_as("learner1")
    attempt = start(learner).json()
    result = submit(learner, attempt, wrong={"q-8.1-02", "q-8.1-03", "q-8.1-08"}).json()
    assert set(result["missed_part"]["blocks"]) == {"key_point", "explanation", "steps"}
    assert result["missed_part"]["blocks"]["steps"] == ["FIXTURE step one.", "FIXTURE step two."]


def test_a_question_left_out_counts_as_wrong(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    answers = answers_for(attempt)
    left_out = attempt["questions"][0]["id"]
    del answers[left_out]
    result = submit(learner, attempt, answers=answers).json()
    assert {f["question_id"]: f["correct"] for f in result["feedback"]}[left_out] is False
    stored = rows(
        world.engine,
        "SELECT submitted_answer, is_correct FROM core.quiz_answers "
        "WHERE attempt_id = :a AND question_id = :q",
        a=attempt["id"],
        q=left_out,
    )
    assert stored == [{"submitted_answer": None, "is_correct": False}]


# --- storage and content versions ------------------------------------------------------------


def test_cnt05_every_stored_answer_names_the_content_versions_it_answered(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    submit(learner, attempt, wrong={"q-8.1-04"})
    stored = rows(
        world.engine,
        "SELECT * FROM core.quiz_answers WHERE attempt_id = :a ORDER BY position",
        a=attempt["id"],
    )
    assert len(stored) == 4
    assert all(r["learner_id"] == "zs-k4m7q2x9" for r in stored)
    assert all(r["lesson_id"] == "8.1" and r["lesson_version"] == 1 for r in stored)
    assert all(r["question_version"] == 1 for r in stored)
    assert all(r["answered_at"] is not None for r in stored)
    tap = next(r for r in stored if r["question_id"] == "q-8.1-04")
    assert tap["submitted_answer"] == {"zone": "right"} and tap["is_correct"] is False
    header = rows(world.engine, "SELECT * FROM core.quiz_attempts WHERE id = :a", a=attempt["id"])[
        0
    ]
    assert header["lesson_version"] == 1 and header["passed"] is False
    assert header["rules"] == {
        "pass_mark_percent": 80,
        "critical_must_pass": True,
        "retry_questions": 3,
        "retry_pass_mark_percent": 67,
    }


def test_cnt05_an_edit_after_the_start_does_not_change_what_an_old_answer_points_at(
    world, login_as, core_engine
):
    learner = login_as("learner1")
    attempt = start(learner).json()

    path = world.root / "module-08/questions/8.1.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("FIXTURE explanation one", "FIXTURE edited one"),
        encoding="utf-8",
    )
    load_content(core_engine, world.root, on_approved=lambda e: None)

    result = submit(learner, attempt, wrong={"q-8.1-04"}).json()
    one = next(f for f in result["feedback"] if f["question_id"] == "q-8.1-01")
    assert one["question_version"] == 1
    assert one["explanation"] == "FIXTURE explanation one"  # the version it answered

    newcomer = login_as("learner2")
    later = start(newcomer).json()
    assert next(q for q in later["questions"] if q["id"] == "q-8.1-01")["version"] == 2
    submit(newcomer, later)
    versions = rows(
        world.engine,
        "SELECT learner_id, question_version FROM core.quiz_answers WHERE question_id = 'q-8.1-01'"
        " ORDER BY learner_id",
    )
    assert versions == [
        {"learner_id": "zs-k4m7q2x9", "question_version": 1},
        {"learner_id": "zs-t8w3b6n5", "question_version": 2},
    ]


def test_the_database_refuses_an_answer_for_a_version_that_does_not_exist(world, login_as):
    attempt = start(login_as("learner1")).json()
    with pytest.raises(Exception, match="fk_quiz_answers_question"), world.engine.begin() as conn:
        conn.execute(
            text("UPDATE core.quiz_answers SET question_version = 99 WHERE attempt_id = :a"),
            {"a": attempt["id"]},
        )


def test_no_attempt_table_holds_a_name(world):
    columns = rows(
        world.engine,
        "SELECT table_name, column_name FROM information_schema.columns "
        "WHERE table_schema = 'core' AND table_name IN "
        "('quiz_attempts', 'quiz_answers', 'lesson_progress')",
    )
    names = {c["column_name"] for c in columns}
    assert not names & {"name", "username", "full_name", "email", "unit", "rank"}


def test_loading_content_does_not_bump_versions_for_questions_that_did_not_change(
    world, core_engine
):
    first = load_content(core_engine, world.root, on_approved=lambda e: None)[0]
    assert first.updated == 0 and first.created == 0
    options = rows(
        world.engine,
        "SELECT options FROM core.questions WHERE id = 'q-8.1-01' AND current",
    )[0]["options"]
    assert all("area" not in o for o in options)  # unset fields are not stored


# --- who may do what -------------------------------------------------------------------------


def test_a_learner_reads_only_their_own_attempts(world, login_as):
    owner, other = login_as("learner1"), login_as("learner2")
    attempt = start(owner).json()
    stranger = other.get(f"/v1/attempts/{attempt['id']}")
    missing = other.get(f"/v1/attempts/{uuid.uuid4()}")
    assert stranger.status_code == missing.status_code == 404
    assert stranger.json() == missing.json()
    sub = other.post(f"/v1/attempts/{attempt['id']}/submit", json={"answers": {}})
    assert sub.status_code == 404
    assert owner.get(f"/v1/attempts/{attempt['id']}").status_code == 200
    # The stranger's refused submit changed nothing.
    assert owner.get(f"/v1/attempts/{attempt['id']}").json()["state"] == "open"


def test_each_learner_gets_their_own_attempt_and_progress(world, login_as):
    one, two = login_as("learner1"), login_as("learner2")
    a, b = start(one).json(), start(two).json()
    assert a["id"] != b["id"]
    submit(one, a)
    assert two.get("/v1/me/progress").json()["lessons"][0]["status"] == "in_progress"
    assert one.get("/v1/me/progress").json()["lessons"][0]["status"] == "passed"


@pytest.mark.parametrize("username", ["instructor1", "owner1", "admin1"])
def test_other_roles_cannot_take_tests_or_read_attempts(world, login_as, username):
    learner = login_as("learner1")
    attempt = start(learner).json()
    client = login_as(username)
    assert start(client).status_code == 403
    assert client.get(f"/v1/attempts/{attempt['id']}").status_code == 403
    assert (
        client.post(f"/v1/attempts/{attempt['id']}/submit", json={"answers": {}}).status_code == 403
    )
    assert client.get("/v1/me/progress").status_code == 403


def test_prn07_the_ai_service_cannot_submit_attempts(world, login_as, client_as):
    attempt = start(login_as("learner1")).json()
    ai = client_as("service:ai", "ai_service")
    assert start(ai).status_code == 403
    assert ai.post(f"/v1/attempts/{attempt['id']}/submit", json={"answers": {}}).status_code == 403


def test_a_token_that_claims_learner_but_has_no_learner_row_is_refused(world, client_as):
    assert start(client_as("zs-nobody", "learner")).status_code == 403


def test_quiz_routes_need_a_token(world, db_app):
    anonymous = TestClient(db_app)
    assert anonymous.post("/v1/lessons/8.1/attempts").status_code == 401
    assert anonymous.get(f"/v1/attempts/{uuid.uuid4()}").status_code == 401
    assert anonymous.get("/v1/me/progress").status_code == 401


# --- refusals --------------------------------------------------------------------------------


def test_a_second_submit_is_refused_and_stores_nothing_more(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    assert submit(learner, attempt).status_code == 200
    again = submit(learner, attempt, wrong={q["id"] for q in attempt["questions"]})
    assert again.status_code == 409
    stored = rows(
        world.engine,
        "SELECT is_correct FROM core.quiz_answers WHERE attempt_id = :a",
        a=attempt["id"],
    )
    assert all(r["is_correct"] for r in stored)


def test_an_answer_for_a_question_outside_the_attempt_is_refused(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    answers = answers_for(attempt)
    answers["q-8.1-09"] = {"value": True}  # a draft
    response = submit(learner, attempt, answers=answers)
    assert response.status_code == 422
    assert learner.get(f"/v1/attempts/{attempt['id']}").json()["state"] == "open"


@pytest.mark.parametrize(
    ("question_id", "bad"),
    [
        ("q-8.1-01", {"option": "nope"}),
        ("q-8.1-02", {"value": "yes"}),
        ("q-8.1-03", {"order": ["first"]}),
        ("q-8.1-04", {"zone": "middle"}),
        ("q-8.1-05", {"value": True}),
    ],
)
def test_an_unreadable_answer_is_refused_and_nothing_is_stored(
    make_world, login_as, question_id, bad
):
    world = make_world(quiz_test_size=8)
    learner = login_as("learner1")
    attempt = start(learner).json()
    answers = answers_for(attempt)
    answers[question_id] = bad
    assert submit(learner, attempt, answers=answers).status_code == 422
    stored = rows(
        world.engine,
        "SELECT is_correct FROM core.quiz_answers WHERE attempt_id = :a",
        a=attempt["id"],
    )
    assert all(r["is_correct"] is None for r in stored)


def test_starting_twice_resumes_the_same_open_attempt(world, login_as):
    learner = login_as("learner1")
    first = start(learner)
    second = start(learner)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["questions"] == second.json()["questions"]


def test_an_unknown_draft_or_empty_lesson_is_404(world, login_as):
    learner = login_as("learner1")
    assert start(learner, "7.7").status_code == 404
    assert learner.post("/v1/lessons/8.1/attempts?lang=de").status_code == 422
    assert learner.get("/v1/attempts/not-a-uuid").status_code == 422


def test_a_submitted_attempt_can_be_read_again_with_its_result(world, login_as):
    learner = login_as("learner1")
    attempt = start(learner).json()
    submit(learner, attempt, wrong={"q-8.1-04"})
    again = learner.get(f"/v1/attempts/{attempt['id']}?lang=en").json()
    assert again["state"] == "submitted"
    assert again["result"]["passed"] is False
    assert again["result"]["retry"]["attempt"]["kind"] == "retry"
    assert again["result"]["missed_part"]["question_ids"] == ["q-8.1-04"]


# --- pictures --------------------------------------------------------------------------------


def test_a_question_picture_is_served_to_a_signed_in_user(world, login_as):
    learner = login_as("learner1")
    response = learner.get("/v1/content/images/module-08/fixture-picture.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert "FIXTURE LEFT" in response.text
    assert response.headers["x-content-type-options"] == "nosniff"


def test_a_picture_nobody_approved_is_not_served(world, login_as):
    (world.root / "module-08/images/orphan.svg").write_text(
        "<svg xmlns='http://www.w3.org/2000/svg'/>"
    )
    learner = login_as("learner1")
    assert learner.get("/v1/content/images/module-08/orphan.svg").status_code == 404
    assert learner.get("/v1/content/images/module-08/..%2F..%2Fcourse.yaml").status_code == 404
    assert learner.get("/v1/content/images/module-99/fixture-picture.svg").status_code == 404
    assert (
        TestClient(learner.app).get("/v1/content/images/module-08/fixture-picture.svg").status_code
        == 401
    )


# --- the retry pass mark ---------------------------------------------------------------------


def failed_first(learner):
    """Fail the first attempt on its critical tap question; return the open retry."""
    first = start(learner).json()
    return submit(learner, first, wrong={"q-8.1-04"}).json()["retry"]["attempt"]


def spare_ids(retry):
    return [q["id"] for q in retry["questions"] if q["id"] not in CRITICAL]


def test_r2_a_retry_passes_with_two_of_three_when_the_critical_question_is_right(world, login_as):
    learner = login_as("learner1")
    retry = failed_first(learner)
    result = submit(learner, retry, wrong={spare_ids(retry)[0]}).json()
    assert (result["correct"], result["total"], result["score_percent"]) == (2, 3, 67)
    assert result["pass_mark_percent"] == 67 and result["rules"]["retry_pass_mark_percent"] == 67
    assert result["passed"] is True
    assert result["next_lesson"]["id"] == "8.2"


def test_r2_a_retry_with_a_critical_question_wrong_fails_at_two_of_three(world, login_as):
    learner = login_as("learner1")
    retry = failed_first(learner)
    result = submit(learner, retry, wrong={"q-8.1-04"}).json()
    assert (result["correct"], result["score_percent"], result["critical_missed"]) == (2, 67, 1)
    assert result["passed"] is False


def test_r2_a_retry_with_one_of_three_right_fails(world, login_as):
    learner = login_as("learner1")
    retry = failed_first(learner)
    result = submit(learner, retry, wrong=set(spare_ids(retry))).json()
    assert (result["correct"], result["score_percent"], result["critical_missed"]) == (1, 33, 0)
    assert result["passed"] is False
    assert result["retry"]["attempt"]["number"] == 3


def test_the_first_attempt_is_still_held_to_80_percent(make_world, login_as):
    make_world(quiz_test_size=3)  # critical 01 and 04, and one more: two of three is 67 percent
    learner = login_as("learner1")
    attempt = start(learner).json()
    assert len(attempt["questions"]) == 3
    spare = next(q["id"] for q in attempt["questions"] if q["id"] not in CRITICAL)
    result = submit(learner, attempt, wrong={spare}).json()
    assert (result["kind"], result["score_percent"], result["pass_mark_percent"]) == (
        "first",
        67,
        80,
    )
    assert result["passed"] is False


def test_the_retry_pass_mark_is_configuration(make_world, login_as):
    make_world(quiz_test_size=4, quiz_retry_pass_mark_percent=100)
    learner = login_as("learner1")
    retry = failed_first(learner)
    result = submit(learner, retry, wrong={spare_ids(retry)[0]}).json()
    assert result["pass_mark_percent"] == 100
    assert result["passed"] is False
