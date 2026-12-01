"""AST-03, SEC-19, SEC-23, PRN-07, SCN-06: the tutor after a test (#229).

Knowledge is faked: core asks it through the contract and stores what it returns."""

from uuid import uuid4

import pytest
from sqlalchemy import text

from app.answer_client import AnswerRateLimited, AnswerSwitchedOff, get_answer_source
from app.gateway_client import get_gateway
from app.knowledge_client import KnowledgeUnavailable
from tests import courses_helpers
from tests.ai_grading_helpers import FakeGateway
from tests.courses_helpers import ID, PAGES
from tests.questions_helpers import (
    add_module,
    approved_question,
    make_course,
    publish,
)
from tests.test_module_tests_api import right, start, submit
from tests.test_practice_api import practise

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

CHUNK = str(uuid4())
ANSWERED = {
    "status": "answered",
    "mode": "quotes",
    "answer": "«Vispirms drošība.» [1]",
    "explanation": [],
    "citations": [
        {"marker": 1, "quote": "Vispirms drošība.", "chunk_id": CHUNK, "page": 2},
    ],
    "refusal": None,
    "ai": {"locality": "local", "showcase": False},
    "answer_id": "dropped-by-core",
}
REFUSED = ANSWERED | {
    "status": "refused",
    "mode": None,
    "answer": None,
    "citations": [],
    "refusal": {"reason": "off_topic", "message": "Nav avota."},
}


class FakeAnswers:
    """Stands in for knowledge's `/v1/answer`: records what core sent."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.reply = ANSWERED
        self.error: Exception | None = None

    def answer(self, token, request):
        self.calls.append((token, request))
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture(autouse=True)
def no_conversations(core_engine):
    with core_engine.begin() as conn:
        conn.execute(text("DELETE FROM core.tutor_conversations"))


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def module(instructor, owner):
    course = make_course(instructor)
    made = add_module(instructor, course["id"])
    publish(instructor, owner, course["id"])
    for seeded in instructor.get(f"/v1/modules/{made['id']}/questions").json():
        assert owner.post(f"/v1/questions/{seeded['id']}/withdraw").status_code == 200
    return made


@pytest.fixture
def five(instructor, owner, module):
    return [approved_question(instructor, owner, module) for _ in range(5)]


@pytest.fixture
def knowledge(db_app):
    fake = FakeAnswers()
    db_app.dependency_overrides[get_answer_source] = lambda: fake
    return fake


@pytest.fixture
def gateway(db_app):
    fake = FakeGateway("never used")
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


@pytest.fixture
def ai_on(login_as):
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200


@pytest.fixture
def ai_off(login_as):
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": False}).status_code == 200


@pytest.fixture
def learner(login_as):
    return login_as("learner1")


@pytest.fixture
def submitted(learner, module, five):
    """A submitted module test with one wrong answer; returns its answers."""
    attempt = start(learner, module)
    return submit(learner, attempt, right(attempt, wrong=[0]))["answers"]


def open_conversation(client, question="Kāpēc?", expect=201, **context):
    body = {"question": question} | ({"context": context} if context else {})
    response = client.post("/v1/tutor/conversations", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def follow_up(client, conversation, question="Un vēl?", expect=201, **context):
    body = {"question": question} | ({"context": context} if context else {})
    response = client.post(f"/v1/tutor/conversations/{conversation['id']}/turns", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def rows(core_engine, table):
    with core_engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM core.{table}")).scalar_one()


# --- ask about an answer -------------------------------------------------------------------


def test_ast03_after_a_test_the_learner_asks_about_an_answer(
    ai_on, learner, knowledge, module, submitted
):
    wrong = next(a for a in submitted if a["correct"] is False)
    conversation = open_conversation(learner, "Kāpēc tā?", answer_id=wrong["answer_id"])
    [turn] = conversation["turns"]
    assert conversation["learner_id"] == ID["learner1"]
    assert turn["context"] == {"answer_id": wrong["answer_id"]}
    assert turn["module_id"] == module["id"]
    assert turn["answer"]["status"] == "answered" and turn["answer"]["citations"][0]["page"] == 2
    assert "answer_id" not in turn["answer"]
    [(token, request)] = knowledge.calls
    assert token == learner.headers["Authorization"].split()[1]  # the learner's own token
    assert request["question"] == "Kāpēc tā?" and request["language"] == "lv"
    assert request["subject"] == "Kas jādara vispirms?"
    assert request["scope"] == {"document_id": module["document_id"], "page": 2}
    sent = str(request)
    assert "Pārbaudīt drošību" not in sent and "Skriet" not in sent  # no option, no key
    assert "previous" not in request


def test_ast03_the_english_question_text_is_the_subject_in_english(
    ai_on, learner, knowledge, submitted
):
    answer_id = submitted[0]["answer_id"]
    response = learner.post(
        "/v1/tutor/conversations?lang=en",
        json={"question": "Why?", "context": {"answer_id": answer_id}},
    )
    assert response.status_code == 201
    assert knowledge.calls[0][1]["subject"] == "What comes first?"
    assert knowledge.calls[0][1]["language"] == "en"


def test_ast03_a_follow_up_sends_the_previous_turn_and_keeps_the_context(
    ai_on, learner, knowledge, module, submitted
):
    conversation = open_conversation(learner, "Kāpēc tā?", answer_id=submitted[0]["answer_id"])
    turn = follow_up(learner, conversation, "Un kas ir drošība?")
    assert turn["context"] == {"answer_id": submitted[0]["answer_id"]}
    assert turn["module_id"] == module["id"]
    request = knowledge.calls[1][1]
    assert request["previous"] == {"question": "Kāpēc tā?", "chunk_ids": [CHUNK]}
    assert request["subject"] == "Kas jādara vispirms?"  # the context carries over
    full = learner.get(f"/v1/tutor/conversations/{conversation['id']}").json()
    assert [t["question"] for t in full["turns"]] == ["Kāpēc tā?", "Un kas ir drošība?"]
    assert full["turn_count"] == 2


def test_ast03_a_refusal_is_stored_as_a_turn(ai_on, learner, knowledge, submitted):
    knowledge.reply = REFUSED
    conversation = open_conversation(learner, answer_id=submitted[0]["answer_id"])
    assert conversation["turns"][0]["answer"]["status"] == "refused"
    knowledge.reply = ANSWERED
    follow_up(learner, conversation)
    assert knowledge.calls[1][1]["previous"]["chunk_ids"] == []


# --- ask about a slide ---------------------------------------------------------------------


def test_ast03_the_learner_asks_about_the_slide_in_front_of_them(ai_on, learner, knowledge, module):
    conversation = open_conversation(learner, module_id=module["id"], page=2)
    assert conversation["turns"][0]["module_id"] == module["id"]
    assert knowledge.calls[0][1]["scope"] == {"document_id": module["document_id"], "page": 2}
    assert "subject" not in knowledge.calls[0][1]


def test_ast03_a_page_past_the_end_and_a_double_context_are_422(
    ai_on, learner, knowledge, module, submitted
):
    open_conversation(learner, module_id=module["id"], page=PAGES + 1, expect=422)
    open_conversation(
        learner, module_id=module["id"], answer_id=submitted[0]["answer_id"], expect=422
    )
    open_conversation(learner, page=1, expect=422)
    assert knowledge.calls == []


def test_ast03_without_a_context_the_question_goes_across_everything(ai_on, learner, knowledge):
    conversation = open_conversation(learner, "Kas ir ZS?")
    assert conversation["turns"][0]["context"] is None
    assert conversation["module_id"] is None
    assert set(knowledge.calls[0][1]) == {"question", "language"}


# --- silence while a graded test is open ---------------------------------------------------


def test_prn07_the_tutor_refuses_while_a_graded_attempt_is_open(
    ai_on, learner, knowledge, module, five, submitted, core_engine
):
    conversation = open_conversation(learner, answer_id=submitted[0]["answer_id"])
    start(learner, module)  # a second attempt of the module test, left open
    stored = rows(core_engine, "tutor_turns")
    for response in (
        learner.post("/v1/tutor/conversations", json={"question": "Palīdzi?"}),
        learner.post(
            f"/v1/tutor/conversations/{conversation['id']}/turns", json={"question": "Palīdzi?"}
        ),
    ):
        assert response.status_code == 409
        assert response.json()["code"] == "graded_attempt_open"
    assert len(knowledge.calls) == 1 and rows(core_engine, "tutor_turns") == stored
    # Reading what is stored stays possible.
    assert learner.get(f"/v1/tutor/conversations/{conversation['id']}").status_code == 200


def test_prn07_an_open_practice_attempt_does_not_silence_the_tutor(
    ai_on, learner, knowledge, module, five
):
    practise(learner, module)
    open_conversation(learner, module_id=module["id"], page=1)


def test_prn07_the_tutor_changes_no_grade(
    ai_on, learner, knowledge, submitted, core_engine, module
):
    def snapshot():
        with core_engine.connect() as conn:
            return conn.execute(
                text(
                    "SELECT (SELECT array_agg(score ORDER BY id) FROM core.learning_grades),"
                    " (SELECT array_agg(score ORDER BY id) FROM core.learning_test_attempts)"
                )
            ).one()

    before = snapshot()
    conversation = open_conversation(learner, answer_id=submitted[0]["answer_id"])
    follow_up(learner, conversation)
    assert snapshot() == before


# --- who reads it --------------------------------------------------------------------------


def test_sec19_another_learner_gets_404_on_every_route_and_on_an_answer(
    ai_on, login_as, learner, knowledge, submitted
):
    conversation = open_conversation(learner, answer_id=submitted[0]["answer_id"])
    other = login_as("learner2")
    assert other.get(f"/v1/tutor/conversations/{conversation['id']}").status_code == 404
    follow_up(other, conversation, expect=404)
    open_conversation(other, answer_id=submitted[0]["answer_id"], expect=404)
    assert other.get(f"/v1/tutor/conversations/{uuid4()}").status_code == 404
    assert other.get("/v1/tutor/conversations").json() == []
    assert len(knowledge.calls) == 1


@pytest.mark.parametrize("who", ["instructor1", "owner1", "admin1"])
def test_sec19_no_other_role_reads_or_writes_a_conversation(
    who, ai_on, login_as, learner, knowledge, submitted
):
    conversation = open_conversation(learner, answer_id=submitted[0]["answer_id"])
    client = login_as(who)
    assert client.get("/v1/tutor/conversations").status_code == 403
    assert client.get(f"/v1/tutor/conversations/{conversation['id']}").status_code == 403
    assert client.post("/v1/tutor/conversations", json={"question": "x"}).status_code == 403
    turns = f"/v1/tutor/conversations/{conversation['id']}/turns"
    assert client.post(turns, json={"question": "x"}).status_code == 403
    assert len(knowledge.calls) == 1


def test_sec19_a_learner_lists_their_conversations_newest_first(ai_on, learner, knowledge, module):
    first = open_conversation(learner, "Pirmais?")
    second = open_conversation(learner, "Otrais?", module_id=module["id"], page=1)
    follow_up(learner, first)  # the first conversation is now the newest
    listing = learner.get("/v1/tutor/conversations").json()
    assert [c["id"] for c in listing] == [first["id"], second["id"]]
    assert listing[0]["turn_count"] == 2 and "turns" not in listing[0]
    assert learner.get("/v1/tutor/conversations?limit=1").json()[0]["id"] == first["id"]


# --- instructors read counts ---------------------------------------------------------------


def test_ast03_an_instructor_reads_counts_per_module_and_no_text(
    ai_on, login_as, learner, instructor, knowledge, module, submitted
):
    from app.seed import ALPHA

    conversation = open_conversation(
        learner, "Slepenais teksts", answer_id=submitted[0]["answer_id"]
    )
    follow_up(learner, conversation, "Vēl slepenāks teksts")
    open_conversation(login_as("learner2"), module_id=module["id"], page=1)
    open_conversation(learner, "Bez moduļa")
    response = instructor.get(f"/v1/groups/{ALPHA}/tutor-questions")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["group"] == {"id": ALPHA, "label": "Demo group Alpha"}
    assert (body["total"], body["without_module"]) == (4, 1)
    [row] = body["modules"]
    assert row == {
        "module": {
            "id": module["id"],
            "course_id": module["course_id"],
            "title": row["module"]["title"],
        },
        "questions": 3,
    }
    assert "teksts" not in response.text and ID["learner1"] not in response.text
    assert (
        instructor.get(
            f"/v1/groups/{ALPHA}/tutor-questions", params={"course_id": str(uuid4())}
        ).json()["modules"]
        == []
    )


def test_sec19_only_the_groups_instructor_reads_its_counts(
    ai_on, login_as, learner, instructor, knowledge, module
):
    from app.seed import ALPHA, BRAVO

    open_conversation(learner, module_id=module["id"], page=1)
    assert login_as("instructor2").get(f"/v1/groups/{ALPHA}/tutor-questions").status_code == 404
    assert instructor.get(f"/v1/groups/{BRAVO}/tutor-questions").status_code == 404
    for who in ("admin1", "owner1", "learner1"):
        assert login_as(who).get(f"/v1/groups/{ALPHA}/tutor-questions").status_code == 403
    bravo = login_as("instructor2").get(f"/v1/groups/{BRAVO}/tutor-questions").json()
    assert bravo["total"] == 0  # learner3 and learner4 asked nothing


# --- switch, limits, failures --------------------------------------------------------------


def test_scn06_with_the_ai_off_the_tutor_answers_503_and_stores_nothing(
    ai_off, learner, knowledge, core_engine, module
):
    response = learner.post("/v1/tutor/conversations", json={"question": "Kas?"})
    assert response.status_code == 503 and response.json()["code"] == "ai_disabled"
    assert knowledge.calls == [] and rows(core_engine, "tutor_conversations") == 0


def test_scn06_knowledge_down_answers_503_and_stores_nothing(
    ai_on, learner, knowledge, core_engine
):
    for error, code in (
        (KnowledgeUnavailable("down"), "ai_unavailable"),
        (AnswerSwitchedOff(), "ai_disabled"),
    ):
        knowledge.error = error
        response = learner.post("/v1/tutor/conversations", json={"question": "Kas?"})
        assert response.status_code == 503 and response.json()["code"] == code
    assert rows(core_engine, "tutor_conversations") == 0


def test_ast03_knowledges_limit_comes_back_as_429_with_retry_after(
    ai_on, learner, knowledge, core_engine
):
    knowledge.error = AnswerRateLimited("12")
    response = learner.post("/v1/tutor/conversations", json={"question": "Kas?"})
    assert response.status_code == 429 and response.headers["Retry-After"] == "12"
    assert rows(core_engine, "tutor_conversations") == 0


def test_sec23_core_calls_no_model_and_sends_only_the_question_and_its_context(
    ai_on, learner, knowledge, gateway, submitted
):
    open_conversation(learner, "Mans vārds ir slepens", answer_id=submitted[0]["answer_id"])
    assert gateway.calls == []  # knowledge classes the text and picks the model
    [(_, request)] = knowledge.calls
    assert set(request) == {"question", "language", "subject", "scope"}


def test_sec23_a_conversation_goes_with_its_learner_and_old_ones_are_deleted(
    ai_on, learner, knowledge, core_engine
):
    old = open_conversation(learner, "Vecais?")
    with core_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE core.tutor_conversations SET updated_at = now() - interval '181 days'"
                " WHERE id = :id"
            ),
            {"id": old["id"]},
        )
    fresh = open_conversation(learner, "Jaunais?")  # the next question sweeps the old one
    assert learner.get(f"/v1/tutor/conversations/{old['id']}").status_code == 404
    assert learner.get(f"/v1/tutor/conversations/{fresh['id']}").status_code == 200
    assert rows(core_engine, "tutor_turns") == 1
