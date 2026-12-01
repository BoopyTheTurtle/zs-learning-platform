"""AST-04, ADR-0011, PRN-07, SCN-06, SEC-19, SEC-23: three hints in practice (#227)."""

import pytest
from sqlalchemy import text

from app import practice_hints
from app.gateway_client import GatewayError, GatewayInfo, get_gateway
from tests import courses_helpers
from tests.ai_grading_helpers import FakeGateway
from tests.questions_helpers import (
    add_module,
    approved_question,
    free_text_body,
    make_course,
    publish,
    question_body,
)
from tests.test_module_tests_api import right, start, submit
from tests.test_practice_api import answer, practise

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

OUTCOMES = "Prot nosaukt sardzes pienākumus.\nProt pārbaudīt drošību pirms palīdzības sniegšanas."
NUDGE = "Padomā, kas jānoskaidro, pirms tuvojies cietušajam."


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


def build(instructor, owner, body=None, **course_fields):
    """A published course with one module that states outcomes and holds one approved question.
    Returns the module and the question."""
    course = make_course(instructor, **course_fields)
    module = add_module(instructor, course["id"], outcomes=OUTCOMES)
    question = approved_question(
        instructor, owner, module, (body or question_body)(module, topics=["drošība"])
    )
    publish(instructor, owner, course["id"], questions=False)
    return module, question


@pytest.fixture
def made(instructor, owner):
    return build(instructor, owner)


@pytest.fixture
def gateway(db_app):
    fake = FakeGateway(NUDGE)
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


@pytest.fixture
def ai_on(login_as):
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200


@pytest.fixture
def ai_off(login_as):
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": False}).status_code == 200


def hint(client, attempt, question_id, step, expect=200, lang=None):
    response = client.post(
        f"/v1/test-attempts/{attempt['id']}/questions/{question_id}/hints",
        json={"step": step},
        params={"lang": lang} if lang else None,
    )
    assert response.status_code == expect, response.text
    return response.json()


APPROVED_NUDGE = {
    "step": 1,
    "origin": "approved_content",
    "topics": ["drošība"],
    "outcome": "Prot pārbaudīt drošību pirms palīdzības sniegšanas.",
    "text": None,
    "source": None,
    "explanation": None,
    "assisted": False,
}


# --- only in practice ----------------------------------------------------------------------


def test_ast04_prn07_the_hint_route_refuses_a_graded_attempt_open_or_submitted(
    made, login_as, ai_off
):
    module, question = made
    learner = login_as("learner1")
    attempt = start(learner, module)

    for step in (1, 2, 3):
        assert hint(learner, attempt, question["id"], step, expect=409)["code"] == "not_practice"
    submit(learner, attempt, right(attempt))
    assert hint(learner, attempt, question["id"], 1, expect=409)["code"] == "not_practice"


def test_ast04_a_hint_is_refused_after_the_answer_and_after_the_attempt_closes(
    instructor, owner, login_as, ai_off
):
    module, question = build(instructor, owner)
    other = approved_question(instructor, owner, module)
    learner = login_as("learner1")
    attempt = practise(learner, module)

    answer(learner, attempt, question["id"], ["a"])
    assert hint(learner, attempt, question["id"], 1, expect=409)["code"] == "already_answered"
    submit(learner, attempt, {})
    assert hint(learner, attempt, other["id"], 1, expect=409)["code"] == "already_submitted"


def test_sec19_a_hint_is_for_the_learner_of_the_attempt_and_a_question_in_it(
    instructor, owner, login_as, ai_off
):
    module, question = build(instructor, owner)
    learner = login_as("learner1")
    attempt = practise(learner, module)
    outside = approved_question(instructor, owner, module)  # approved after the draw

    hint(login_as("learner2"), attempt, question["id"], 1, expect=404)
    hint(learner, attempt, outside["id"], 1, expect=404)
    hint(learner, attempt, "not-a-uuid", 1, expect=404)
    hint(instructor, attempt, question["id"], 1, expect=403)
    for step in (0, 4, "1", None):
        hint(learner, attempt, question["id"], step, expect=422)


# --- approved content ----------------------------------------------------------------------


def test_ast04_each_step_returns_approved_content_and_no_answer(made, login_as, ai_off):
    module, question = made
    learner = login_as("learner1")
    attempt = practise(learner, module)

    nudge = hint(learner, attempt, question["id"], 1)
    slide = hint(learner, attempt, question["id"], 2)
    explained = hint(learner, attempt, question["id"], 3)

    assert nudge == APPROVED_NUDGE
    assert slide == APPROVED_NUDGE | {
        "step": 2,
        "topics": [],
        "outcome": None,
        "source": {
            "document_id": module["document_id"],
            "version_id": module["version_id"],
            "page": 2,
        },
    }
    assert explained == APPROVED_NUDGE | {
        "step": 3,
        "topics": [],
        "outcome": None,
        "explanation": "Vispirms drošība.",
        "assisted": True,
    }
    for body in (nudge, slide, explained):
        assert "correct" not in str(body) and "Pārbaudīt drošību" not in str(body)
    # Once step 3 was returned, every hint of the question says so.
    assert hint(learner, attempt, question["id"], 1) == APPROVED_NUDGE | {"assisted": True}
    assert (
        hint(learner, attempt, question["id"], 3, lang="en")["explanation"] == "Safety comes first."
    )


def test_ast04_a_module_without_outcomes_gives_the_topics_alone(
    instructor, owner, login_as, ai_off
):
    course = make_course(instructor)
    module = add_module(instructor, course["id"])
    question = approved_question(instructor, owner, module)
    publish(instructor, owner, course["id"], questions=False)
    learner = login_as("learner1")

    body = hint(learner, practise(learner, module), question["id"], 1)
    assert (body["topics"], body["outcome"], body["origin"]) == (
        ["safety"],
        None,
        "approved_content",
    )


def test_ast04_step_three_marks_the_answer_assisted_and_the_steps_are_stored(
    instructor, owner, login_as, ai_off
):
    module, question = build(instructor, owner)
    plain = approved_question(instructor, owner, module)
    learner = login_as("learner1")
    attempt = practise(learner, module)
    hint(learner, attempt, question["id"], 3)
    hint(learner, attempt, question["id"], 1)
    hint(learner, attempt, question["id"], 3)
    hint(learner, attempt, plain["id"], 2)

    helped = answer(learner, attempt, question["id"], ["a"])["answer"]
    alone = answer(learner, attempt, plain["id"], ["a"])["answer"]

    assert (helped["hints_used"], helped["assisted"], helped["correct"]) == ([1, 3], True, True)
    assert (alone["hints_used"], alone["assisted"]) == ([2], False)
    read = learner.get(f"/v1/test-attempts/{attempt['id']}").json()
    assert [a["assisted"] for a in read["practice_answers"]] == [True, False]
    assert [a["hints_used"] for a in read["result"]["answers"]] in ([[1, 3], [2]], [[2], [1, 3]])


def test_ast04_a_graded_test_answer_has_no_hint_and_is_never_assisted(made, login_as):
    module, _ = made
    learner = login_as("learner1")
    attempt = start(learner, module)

    given = submit(learner, attempt, right(attempt))["answers"][0]
    assert (given["hints_used"], given["assisted"]) == ([], False)


def test_lrn05_an_assisted_answer_counts_in_no_run_of_the_level_rule(
    instructor, owner, login_as, ai_off
):
    module, first = build(instructor, owner)
    rest = [approved_question(instructor, owner, module)["id"] for _ in range(3)]
    learner = login_as("learner1")
    attempt = practise(learner, module)
    hint(learner, attempt, first["id"], 3)

    levels = [answer(learner, attempt, q, ["a"])["level"] for q in (rest[0], first["id"], rest[1])]
    assert levels == [1, 1, 1]  # the assisted answer belongs to no run and breaks none
    assert answer(learner, attempt, rest[2], ["a"])["level"] == 2


# --- the model-written nudge ---------------------------------------------------------------


def test_ast04_with_the_ai_on_step_one_may_be_one_model_written_sentence(
    made, login_as, gateway, ai_on
):
    module, question = made
    learner = login_as("learner1")
    attempt = practise(learner, module)

    body = hint(learner, attempt, question["id"], 1)

    assert body == {
        "step": 1,
        "origin": "ai",
        "topics": [],
        "outcome": None,
        "text": NUDGE,
        "source": None,
        "explanation": None,
        "assisted": False,
        "generation": {
            "model": "local-model",
            "model_version": None,
            "provider": "openai_compatible",
            "prompt_version": practice_hints.PROMPT_VERSION,
            "locality": "local",
        },
    }
    # A repeated step returns the same hint and asks the model once.
    assert hint(learner, attempt, question["id"], 1) == body
    assert len(gateway.calls) == 1
    # Steps 2 and 3 stay approved content.
    assert hint(learner, attempt, question["id"], 3)["origin"] == "approved_content"
    assert answer(learner, attempt, question["id"], ["a"])["answer"]["hints_used"] == [1, 3]


def test_sec23_the_hint_prompt_holds_the_question_and_nothing_of_the_learner(
    made, login_as, gateway, ai_on
):
    module, question = made
    learner = login_as("learner1")
    hint(learner, practise(learner, module), question["id"], 1)

    ((messages, classification),) = gateway.calls
    prompt = "\n".join(m["content"] for m in messages)
    assert "Kas jādara vispirms?" in prompt
    assert "zs-" not in prompt and "learner1" not in prompt
    # Core cannot read the document's classification for a learner: the strictest one applies.
    assert classification == "restricted"


@pytest.mark.parametrize(
    "reply",
    [
        "Atceries, ka vispirms jāveic: pārbaudīt drošību.",  # holds the text of option a
        "Tev noteikti nevajag SKRIET!",  # an option in another case
        "",
        "Pirmais teikums. Otrais teikums par to pašu.",
        "x" * 301,
    ],
)
def test_ast04_a_nudge_that_fails_the_validator_falls_back_to_approved_content(
    made, login_as, gateway, ai_on, reply
):
    module, question = made
    gateway.text = reply
    learner = login_as("learner1")
    attempt = practise(learner, module)

    assert hint(learner, attempt, question["id"], 1) == APPROVED_NUDGE
    # The fallback is stored too: the same hint comes back and the model is not asked again.
    assert hint(learner, attempt, question["id"], 1) == APPROVED_NUDGE
    assert len(gateway.calls) == 1


def test_ast04_a_nudge_may_not_hold_an_expected_point(instructor, owner, login_as, gateway, ai_on):
    module, question = build(instructor, owner, body=free_text_body)
    gateway.text = "Šeit galvenais vārds ir drošība."  # the expected point is `Drošība`
    learner = login_as("learner1")

    body = hint(learner, practise(learner, module), question["id"], 1)
    assert (body["origin"], body["text"]) == ("approved_content", None)


def test_adr0011_a_safety_critical_course_never_gets_a_model_written_nudge(
    instructor, owner, login_as, gateway, ai_on
):
    module, question = build(instructor, owner, safety_critical=True)
    learner = login_as("learner1")

    body = hint(learner, practise(learner, module), question["id"], 1)

    assert body == APPROVED_NUDGE and gateway.calls == []


def test_scn06_hints_work_with_the_ai_switched_off(made, login_as, gateway, ai_off):
    module, question = made
    learner = login_as("learner1")
    attempt = practise(learner, module)

    assert hint(learner, attempt, question["id"], 1) == APPROVED_NUDGE
    assert hint(learner, attempt, question["id"], 2)["source"]["page"] == 2
    assert hint(learner, attempt, question["id"], 3)["explanation"] == "Vispirms drošība."
    assert gateway.calls == []


def test_scn06_a_failing_or_hosted_gateway_gives_the_approved_nudge_and_never_503(
    instructor, owner, login_as, gateway, ai_on, db_app
):
    module, question = build(instructor, owner)
    second = approved_question(instructor, owner, module)
    learner = login_as("learner1")
    attempt = practise(learner, module)

    gateway.fail = GatewayError
    assert hint(learner, attempt, question["id"], 1) == APPROVED_NUDGE
    # A gateway whose provider core cannot label as local or showcase writes no nudge either.
    unknown = FakeGateway(NUDGE, info=GatewayInfo("x", "m", "public_cloud", False))
    db_app.dependency_overrides[get_gateway] = lambda: unknown
    assert hint(learner, attempt, second["id"], 1)["origin"] == "approved_content"


def test_sec25_the_model_writes_the_nudge_while_core_holds_no_transaction(
    made, login_as, db_app, core_engine, ai_on
):
    module, question = made
    learner = login_as("learner1")
    attempt = practise(learner, module)

    class Probing(FakeGateway):
        """While the model works, another connection locks the attempt and its questions."""

        def chat(self, messages, classification, *, max_tokens, **_):
            with core_engine.begin() as conn:
                conn.execute(text("SET LOCAL lock_timeout = '2s'"))
                conn.execute(
                    text("SELECT 1 FROM core.learning_test_attempts WHERE id = :id FOR UPDATE"),
                    {"id": attempt["id"]},
                )
                conn.execute(
                    text(
                        "SELECT 1 FROM core.learning_attempt_questions"
                        " WHERE attempt_id = :id FOR UPDATE"
                    ),
                    {"id": attempt["id"]},
                )
            return super().chat(messages, classification, max_tokens=max_tokens)

    probing = Probing(NUDGE)
    db_app.dependency_overrides[get_gateway] = lambda: probing

    assert hint(learner, attempt, question["id"], 1)["origin"] == "ai"
    assert len(probing.calls) == 1


# --- the validator -------------------------------------------------------------------------


SNAPSHOT = {
    "type": "single",
    "options": [
        {"id": "a", "text": {"lv": "Pārbaudīt drošību", "en": "Check safety"}, "correct": True},
        {"id": "b", "text": {"lv": "5", "en": "5"}, "correct": False},
    ],
    "expected_points": None,
}


@pytest.mark.parametrize(
    ("sentence", "accepted"),
    [
        ("Padomā, kas jānoskaidro vispirms.", True),
        ("Padomā par 50 metru attālumu.", True),  # `5` is no word of `50`
        ("Atbilde ir 5.", False),
        ("Vajag pārbaudīt  DROŠĪBU, protams.", False),  # case and spacing do not hide an option
        ("You should check safety first.", False),  # the other language counts too
        ("Divi teikumi. Otrs ir lieks.", False),
        ("Rinda\notra rinda", False),
        ("   ", False),
    ],
)
def test_ast04_the_validator_rejects_option_text_and_more_than_one_sentence(sentence, accepted):
    assert (practice_hints.valid_nudge(sentence, SNAPSHOT) is not None) is accepted


def test_ast04_the_validator_rejects_an_expected_point():
    snapshot = {"type": "free_text", "options": None, "expected_points": [{"lv": "Aplej ar ūdeni"}]}

    assert practice_hints.valid_nudge("Vispirms to aplej ar ūdeni.", snapshot) is None
    assert practice_hints.valid_nudge("Padomā par to, kā nodzēst liesmu.", snapshot) is not None
