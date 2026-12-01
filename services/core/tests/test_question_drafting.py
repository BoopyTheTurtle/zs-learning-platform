"""AUT-02, ADR-0003, ADR-0011, PRN-07, SEC-19: the AI drafts questions for a module."""

import json

import pytest

from app.config import get_settings
from app.deck_client import Deck, DeckChunk, DeckForbidden, get_deck_source
from app.gateway_client import (
    Completion,
    GatewayError,
    GatewayInfo,
    GatewayPolicyError,
    get_gateway,
)
from app.knowledge_client import KnowledgeUnavailable
from tests import courses_helpers
from tests.courses_helpers import CURRENT_VERSION, ID, audit_entries
from tests.drafting_helpers import settle
from tests.questions_helpers import add_module, make_course

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

SENTENCES = {
    1: ["Vide ir jānovērtē pirms katras darbības.", "Drošība ir pirmā prioritāte."],
    2: ["Zvani uz numuru 112 bez kavēšanās.", "Pasaki, kur atrodas cietušais."],
    3: ["Apskati cietušo no galvas līdz kājām.", "Pieraksti visu, ko redzi."],
}
DECK = Deck(
    "public",
    [DeckChunk(page, page, " ".join(lines)) for page, lines in SENTENCES.items()],
)


class FakeDeckSource:
    def __init__(self, deck=DECK):
        self.deck = deck
        self.error = None
        self.calls = []

    def read(self, token, version_id):
        self.calls.append((token, version_id))
        if self.error:
            raise self.error
        return self.deck


class FakeGateway:
    """Answers with a scripted text; never touches the network."""

    def __init__(self, answer=None):
        self.answer = answer
        self.error = None
        self.chats = []
        self.provider = GatewayInfo("fake-provider", "fake-model", "local", False)

    def info(self):
        if self.error:
            raise self.error
        return self.provider

    def chat(self, messages, classification, **options):
        self.chats.append((messages, classification, options))
        if self.error:
            raise self.error
        return Completion(self.answer, "stop")


def choice(n, page=1, kind="single", **changes):
    line = SENTENCES[page][n % 2]
    correct = [True, False, False, False] if kind == "single" else [True, True, False, False]
    body = {
        "type": kind,
        "text": f"Jautājums numur {n}, kas attiecas uz šo tekstu?",
        "options": [
            {"text": f"Atbilde {n}{letter}", "correct": ok}
            for letter, ok in zip("abcd", correct, strict=True)
        ],
        "explanation": "Tā teikts materiālā.",
        "source": {"page": page, "quote": line},
    }
    return {**body, **changes}


def free(n, page=2):
    return {
        "type": "free_text",
        "text": f"Paskaidro, ko nozīmē punkts {n}?",
        "expected_points": ["Zvanīt uz 112", "Pateikt, kur atrodas cietušais"],
        "explanation": "Tā teikts materiālā.",
        "source": {"page": page, "quote": SENTENCES[page][0]},
    }


def eight():
    pages = [1, 2, 3, 1, 2, 3]
    kinds = ["single", "multi", "single", "multi", "single", "multi"]
    return [choice(i, pages[i], kinds[i]) for i in range(6)] + [free(1), free(2, 3)]


def answer(questions):
    return json.dumps({"questions": questions}, ensure_ascii=False)


@pytest.fixture
def deck_source(db_app):
    """The deck; also pins prompt v1, which the tests of the first drafting ticket expect. The
    newest prompt (the default since #240) is tested in test_question_steering."""
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_prompt_version": "v1"}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    fake = FakeDeckSource()
    db_app.dependency_overrides[get_deck_source] = lambda: fake
    return fake


@pytest.fixture
def gateway(db_app):
    fake = FakeGateway(answer(eight()))
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


@pytest.fixture
def instructor(login_as, catalog):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def module(instructor):
    return add_module(instructor, make_course(instructor)["id"])


def draft(client, module):
    return settle(client, client.post(f"/v1/modules/{module['id']}/question-drafts"))


def questions_of(client, module):
    return client.get(f"/v1/modules/{module['id']}/questions").json()


def test_aut02_eight_grounded_drafts_land_in_the_owners_queue(
    instructor, owner, module, deck_source, gateway
):
    response = draft(instructor, module)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["rejected"] == [] and len(body["proposals"]) == 8
    questions = [p["question"] for p in body["proposals"]]
    assert (
        sorted(q["type"] for q in questions) == ["free_text"] * 2 + ["multi"] * 3 + ["single"] * 3
    )
    for q in questions:
        assert (q["status"], q["version"], q["origin"]) == ("draft", 1, "ai")
        assert q["source"]["document_id"] == module["document_id"]
        assert q["source"]["version_id"] == module["version_id"]
        assert q["created_by"] == "service:drafter" and q["approved_by"] is None
        assert q["generation"]["source_quote"] in SENTENCES[q["source"]["page"]]
    assert {q["grader"] for q in questions if q["type"] == "free_text"} == {"ai"}
    queue = owner.get("/v1/proposals", params={"kind": "question"}).json()
    assert {p["id"] for p in queue} == {p["id"] for p in body["proposals"]}
    assert {p["origin"] for p in queue} == {"ai"}
    assert {p["proposed_by"] for p in queue} == {"service:drafter"}
    assert queue[0]["generation"]["model"] == "fake-model"


def test_aut02_the_prompt_is_safety_critical_and_carries_the_deck_text(
    instructor, module, deck_source, gateway
):
    draft(instructor, module)
    messages, classification, options = gateway.chats[0]
    system, user = messages[0]["content"], messages[1]["content"]
    assert "SAFETY-CRITICAL" in system and "ONLY the deck text" in system
    assert "[page 2]" in user and SENTENCES[2][0] in user
    assert "Write 8 questions" in user and "6 choice questions" in user
    assert classification == "public"  # the deck's own classification travels with the call
    assert deck_source.calls[0][1] == CURRENT_VERSION


def test_aut02_model_provider_and_prompt_version_are_recorded_from_configuration(
    instructor, module, deck_source, gateway, core_engine
):
    body = draft(instructor, module).json()
    assert body["generation"] == {
        "model": "fake-model",
        "model_version": None,
        "provider": "fake-provider",
        "prompt_version": "v1",
        "locality": "local",
    }
    (event,) = audit_entries(core_engine, "question.draft", f"module/{module['id']}")
    assert event["actor"] == ID["instructor1"]
    assert event["detail"] == {
        "module_id": module["id"],
        "requested": 8,
        "drafted": 8,
        "rejected": {},
        "pages_sent": [{"first": 1, "last": 3}],
        "pages_not_sent": [],
        "seeded": False,
        "outcomes_sent": False,
        "model": "fake-model",
        "provider": "fake-provider",
        "prompt_version": "v1",
        "locality": "local",
    }


def test_aut02_a_hosted_showcase_gateway_is_labelled(instructor, module, deck_source, gateway):
    gateway.provider = GatewayInfo("fake-hosted", "fake-model", "public_cloud", True)
    assert draft(instructor, module).json()["generation"]["locality"] == "hosted_showcase"


def test_aut02_rejected_drafts_are_counted_and_not_saved(
    instructor, module, deck_source, gateway, core_engine
):
    questions = eight()
    questions[0]["source"]["page"] = 9  # no such page
    questions[1]["source"]["quote"] = "Šis teikums nav slaidā nekur."  # invented
    questions[2]["options"][1]["correct"] = True  # two correct in a single-choice question
    questions[7]["expected_points"] = []  # a free-text question without points
    questions[6]["source"]["quote"] = "Zvani uz numuru 112"  # still fine
    gateway.answer = answer(questions)
    body = draft(instructor, module).json()
    assert len(body["proposals"]) == 4
    assert body["rejected"] == [
        {"code": "expected_points_missing", "count": 1},
        {"code": "malformed", "count": 1},
        {"code": "quote_not_found", "count": 1},
        {"code": "source_page_missing", "count": 1},
    ]
    assert len(questions_of(instructor, module)) == 4
    (event,) = audit_entries(core_engine, "question.draft", f"module/{module['id']}")
    assert event["detail"]["drafted"] == 4 and sum(event["detail"]["rejected"].values()) == 4


def test_aut02_a_repeated_question_is_dropped(instructor, module, deck_source, gateway):
    questions = eight()
    questions[1]["text"] = questions[0]["text"]
    gateway.answer = answer(questions)
    body = draft(instructor, module).json()
    assert len(body["proposals"]) == 7 and body["rejected"] == [{"code": "duplicate", "count": 1}]


def test_aut02_the_number_per_module_is_a_setting(db_app, instructor, module, deck_source, gateway):
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_draft_count": 4, "question_draft_free_text": 1}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    gateway.answer = answer(eight() + [choice(9)])
    body = draft(instructor, module).json()
    kinds = sorted(p["question"]["type"] == "free_text" for p in body["proposals"])
    assert kinds == [False, False, False, True]  # three choice and one free text, the rest ignored
    prompt = gateway.chats[0][0][1]["content"]
    assert "Write 4 questions" in prompt and "3 choice" in prompt and '1 "free_text"' in prompt


@pytest.mark.parametrize("text", ["not json at all", "{}", '{"questions": "no"}', "[1, 2]"])
def test_aut02_an_unusable_answer_saves_nothing(instructor, module, deck_source, gateway, text):
    gateway.answer = text
    response = draft(instructor, module)
    assert (response.status_code, response.json()["code"]) == (503, "ai_unavailable")
    assert questions_of(instructor, module) == []


def test_aut02_a_fenced_answer_is_read(instructor, module, deck_source, gateway):
    gateway.answer = "```json\n" + answer(eight()) + "\n```"
    assert len(draft(instructor, module).json()["proposals"]) == 8


@pytest.mark.parametrize("error", [GatewayError("down"), GatewayPolicyError("refused")])
def test_aut02_a_gateway_failure_answers_503_and_saves_nothing(
    instructor, module, deck_source, gateway, core_engine, error
):
    gateway.error = error
    response = draft(instructor, module)
    assert (response.status_code, response.json()["code"]) == (503, "ai_unavailable")
    assert questions_of(instructor, module) == []
    assert audit_entries(core_engine, "question.draft", f"module/{module['id']}") == []


def test_aut02_the_gateways_reason_is_logged_when_drafting_fails(
    instructor, module, deck_source, gateway, caplog
):
    gateway.error = GatewayError("gateway error: HTTP 502: provider returned no answer text")
    with caplog.at_level("WARNING", logger="app.question_drafting"):
        response = draft(instructor, module)
    assert response.status_code == 503
    assert "provider returned no answer text" in caplog.text
    assert "provider returned no answer text" not in response.text


def test_aut02_the_ai_switch_off_stops_drafting_before_any_call(
    login_as, instructor, module, deck_source, gateway
):
    admin = login_as("admin1")
    assert admin.put("/v1/admin/ai", json={"enabled": False}).status_code == 200
    try:
        response = draft(instructor, module)
        assert (response.status_code, response.json()["code"]) == (503, "ai_disabled")
        assert gateway.chats == [] and deck_source.calls == []
    finally:
        admin.put("/v1/admin/ai", json={"enabled": True})


@pytest.mark.parametrize(
    "error, status, code",
    [
        (KnowledgeUnavailable("down"), 503, "ai_unavailable"),
        # The job has no error code `deck_not_readable` (#242); the reason stays in the log.
        (DeckForbidden(), 503, "ai_unavailable"),
    ],
)
def test_aut02_a_deck_that_cannot_be_read_stops_drafting(
    instructor, module, deck_source, gateway, error, status, code
):
    deck_source.error = error
    response = draft(instructor, module)
    assert (response.status_code, response.json()["code"]) == (status, code)
    assert gateway.chats == []


def test_aut02_a_deck_without_text_is_refused(instructor, module, deck_source, gateway):
    deck_source.deck = Deck("public", [])
    response = draft(instructor, module)
    assert (response.status_code, response.json()["code"]) == (503, "ai_unavailable")  # #242
    assert gateway.chats == []


@pytest.mark.parametrize(
    "who, status",
    [("learner1", 403), ("admin1", 403), ("owner1", 201), ("instructor1", 201)],
)
def test_prn07_who_may_trigger_drafting(login_as, module, deck_source, gateway, who, status):
    assert draft(login_as(who), module).status_code == status


def test_prn07_the_ai_service_cannot_trigger_drafting_on_its_own(
    client_as, module, deck_source, gateway
):
    ai = client_as("service:drafter", "ai_service")
    assert draft(ai, module).status_code == 403
    assert gateway.chats == []


def test_prn07_drafting_needs_a_token(db_app, module, deck_source, gateway):
    from fastapi.testclient import TestClient

    anonymous = TestClient(db_app)
    assert anonymous.post(f"/v1/modules/{module['id']}/question-drafts").status_code == 401


def test_aut02_a_module_that_does_not_exist_answers_404(instructor, deck_source, gateway):
    assert draft(instructor, {"id": "00000000-0000-0000-0000-000000000000"}).status_code == 404
    assert gateway.chats == []


def test_prn07_a_draft_does_nothing_until_the_owner_approves_it(
    instructor, owner, module, deck_source, gateway
):
    proposals = draft(instructor, module).json()["proposals"]
    assert (
        owner.get(f"/v1/modules/{module['id']}/questions", params={"status": "approved"}).json()
        == []
    )
    first = proposals[0]
    approved = owner.post(f"/v1/proposals/{first['id']}/approve")
    assert approved.status_code == 200
    states = {q["status"] for q in questions_of(owner, module)}
    assert states == {"approved", "draft"}


def test_prn07_the_ai_service_cannot_approve_what_it_drafted(
    instructor, client_as, module, deck_source, gateway
):
    first = draft(instructor, module).json()["proposals"][0]
    ai = client_as("service:drafter", "ai_service")
    assert ai.post(f"/v1/proposals/{first['id']}/approve").status_code == 403
    assert ai.post(f"/v1/proposals/{first['id']}/reject").status_code == 403
    assert (
        ai.patch(f"/v1/questions/{first['target_id']}", json={"critical": True}).status_code == 403
    )


def test_aut02_nothing_in_a_learner_path_calls_the_gateway(
    login_as, instructor, module, deck_source, gateway
):
    learner = login_as("learner1")
    learner.get("/v1/catalog/courses")
    learner.get("/v1/me/recommendations")
    assert gateway.chats == []


def test_aut02_prompt_v2_asks_for_levels_and_the_drafts_keep_them(
    db_app, instructor, module, deck_source, gateway
):
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_prompt_version": "v2"}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    levels = [1, 2, 3, 1, 2, 3, 2, 3]
    drafts = [{**q, "level": level} for q, level in zip(eight(), levels, strict=True)]
    gateway.answer = answer(drafts + [choice(9)])  # the ninth states no level
    body = draft(instructor, module).json()
    assert sorted(p["question"]["level"] for p in body["proposals"]) == sorted(levels)
    assert body["generation"]["prompt_version"] == "v2"
    system, user = (m["content"] for m in gateway.chats[0][0])
    assert "3 = apply" in system and "one third level 3" in user
    assert "SAFETY-CRITICAL" not in system


def test_aut02_prompt_v2_drops_a_draft_that_states_no_level(
    db_app, instructor, module, deck_source, gateway
):
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_prompt_version": "v2"}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    gateway.answer = answer([{**choice(1), "level": 2}, choice(2)])
    body = draft(instructor, module).json()
    assert [p["question"]["level"] for p in body["proposals"]] == [2]
    assert body["rejected"] == [{"code": "malformed", "count": 1}]


def test_aut02_prompt_v1_drafts_have_no_level(instructor, module, deck_source, gateway):
    body = draft(instructor, module).json()
    assert {p["question"]["level"] for p in body["proposals"]} == {None}


def test_aut02_prompt_v3_keeps_levels_and_forbids_giving_the_rule_away(
    db_app, instructor, module, deck_source, gateway
):
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_prompt_version": "v3"}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    levels = [1, 2, 3, 1, 2, 3, 2, 3]
    drafts = [{**q, "level": level} for q, level in zip(eight(), levels, strict=True)]
    gateway.answer = answer(drafts + [choice(9)])  # the ninth states no level and is dropped
    body = draft(instructor, module).json()
    assert sorted(p["question"]["level"] for p in body["proposals"]) == sorted(levels)
    assert body["generation"]["prompt_version"] == "v3"
    system, user = (m["content"] for m in gateway.chats[0][0])
    assert "Give raw facts only" in system and "ONE decisive circumstance" in system
    assert "it is level 1, not level 2" in system
    assert "at least one level-3 question is a choice question" in user


def test_aut02_an_earlier_prompt_version_keeps_its_words():
    from app.question_prompts import PROMPTS

    assert "Give raw facts only" not in PROMPTS["v2"][0]  # a version in use is never edited
    assert "SAFETY-CRITICAL" in PROMPTS["v1"][0]


OUTCOMES = "Nosauc zemessargam piemērojamos disciplinārsodus. Paskaidro, kas tos piemēro."


def with_prompt(db_app, version):
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_prompt_version": version}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings


def test_aut02_prompt_v4_carries_the_modules_outcomes(
    db_app, instructor, deck_source, gateway, core_engine
):
    with_prompt(db_app, "v4")
    module = add_module(instructor, make_course(instructor)["id"], outcomes=OUTCOMES)
    gateway.answer = answer([{**q, "level": 1} for q in eight()])
    assert draft(instructor, module).status_code == 201
    system, user = (m["content"] for m in gateway.chats[0][0])
    assert "LEARNING OUTCOMES of this module" in user and OUTCOMES in user
    assert user.index(OUTCOMES) < user.index("SOURCE TEXT")
    assert "It gives you no fact" in system and "ONLY from the source" in system
    (event,) = audit_entries(core_engine, "question.draft", f"module/{module['id']}")
    assert event["detail"]["outcomes_sent"] is True and event["detail"]["prompt_version"] == "v4"


def test_aut02_prompt_v4_without_outcomes_says_nothing_about_them(
    db_app, instructor, module, deck_source, gateway, core_engine
):
    with_prompt(db_app, "v4")
    gateway.answer = answer([{**q, "level": 2} for q in eight()])
    assert draft(instructor, module).status_code == 201
    user = gateway.chats[0][0][1]["content"]
    assert "LEARNING OUTCOMES of this module" not in user and "{outcomes}" not in user
    (event,) = audit_entries(core_engine, "question.draft", f"module/{module['id']}")
    assert event["detail"]["outcomes_sent"] is False


def test_aut02_an_earlier_prompt_does_not_carry_outcomes(
    db_app, instructor, deck_source, gateway, core_engine
):
    with_prompt(db_app, "v3")
    module = add_module(instructor, make_course(instructor)["id"], outcomes=OUTCOMES)
    gateway.answer = answer([{**q, "level": 3} for q in eight()])
    assert draft(instructor, module).status_code == 201
    system, user = (m["content"] for m in gateway.chats[0][0])
    assert OUTCOMES not in user and "LEARNING OUTCOMES" not in system
    (event,) = audit_entries(core_engine, "question.draft", f"module/{module['id']}")
    assert event["detail"]["outcomes_sent"] is False
