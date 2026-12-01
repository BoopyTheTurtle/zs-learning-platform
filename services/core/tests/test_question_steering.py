"""AUT-02, AUT-04, CNT-03, PRN-07: an instructor steers AI drafting (#240)."""

import pytest

from app.config import Settings, get_settings
from app.deck_client import Deck, DeckChunk
from app.gateway_client import Completion, get_gateway
from app.question_plan import groups, seed_target_level, share, slots
from app.question_prompts import NEWEST, PROMPTS
from tests import courses_helpers
from tests import test_question_drafting as base
from tests.courses_helpers import audit_entries
from tests.drafting_helpers import settle
from tests.questions_helpers import add_module, make_course

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses
instructor = base.instructor
owner = base.owner
module = base.module
SENTENCES = base.SENTENCES


@pytest.fixture(autouse=True)
def ai_on(login_as, catalog):
    """An earlier test file may leave the AI switch off in the shared database."""
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200


@pytest.fixture(autouse=True)
def newest_prompt(db_app):
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_prompt_version": NEWEST}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings


@pytest.fixture
def deck_source(db_app, newest_prompt):
    fake = base.FakeDeckSource()
    db_app.dependency_overrides[base.get_deck_source] = lambda: fake
    return fake


class ScriptedGateway(base.FakeGateway):
    """One scripted answer per call, the last one repeated."""

    def __init__(self, *answers):
        super().__init__(answers[0])
        self.answers = list(answers)

    def chat(self, messages, classification, **options):
        self.chats.append((messages, classification, options))
        index = min(len(self.chats), len(self.answers)) - 1
        return Completion(self.answers[index], "stop")


def steered(question, level=1, topics=("pirmā palīdzība",)):
    return {**question, "level": level, "topics": list(topics)}


def drafts(*specs):
    """Choice drafts: (number, page, level, topics) each."""
    return [steered(base.choice(n, page), level, topics) for n, page, level, topics in specs]


@pytest.fixture
def gateway(db_app):
    fake = base.FakeGateway(
        base.answer([steered(q, 1 + i % 3) for i, q in enumerate(base.eight())])
    )
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


def draft(client, module, body=None):
    return settle(client, client.post(f"/v1/modules/{module['id']}/question-drafts", json=body))


def user_prompt(gateway, call=0):
    return gateway.chats[call][0][1]["content"]


def test_aut02_the_default_prompt_is_the_newest_version():
    assert Settings().question_prompt_version == NEWEST == max(PROMPTS)


def test_aut02_no_body_drafts_eight_with_topics_and_stays_draft(
    instructor, module, deck_source, gateway
):
    response = draft(instructor, module)
    assert response.status_code == 201, response.text
    body = response.json()
    questions = [p["question"] for p in body["proposals"]]
    assert len(questions) == 8 and body["rejected"] == [] and body["rejected_drafts"] == []
    assert body["generation"]["prompt_version"] == NEWEST
    for q in questions:
        assert (q["status"], q["origin"]) == ("draft", "ai")
        assert q["topics"] == ["pirmā palīdzība"]
    assert "Levels: 3 of level 1, 3 of level 2, 2 of level 3" in user_prompt(gateway)


def test_aut02_count_free_text_and_levels_shape_the_prompt(
    instructor, module, deck_source, gateway
):
    response = draft(instructor, module, {"count": 6, "free_text_count": 0, "levels": [1, 3]})
    assert response.status_code == 201, response.text
    prompt = user_prompt(gateway)
    assert "Write 6 questions" in prompt and "6 choice questions" in prompt
    assert '0 "free_text"' in prompt and "Levels: 3 of level 1, 3 of level 3." in prompt
    assert "level 2" not in prompt.split("SOURCE TEXT")[0].split("Levels:")[1]


def test_aut02_a_count_that_does_not_divide_gives_the_lower_levels_the_extra(
    instructor, module, deck_source, gateway
):
    draft(instructor, module, {"count": 4, "free_text_count": 1, "levels": [1, 2, 3]})
    assert "Levels: 2 of level 1, 1 of level 2, 1 of level 3." in user_prompt(gateway)


def test_aut04_a_page_range_sends_only_those_pages_and_drops_other_pages(
    instructor, module, deck_source, gateway
):
    gateway.answer = base.answer(
        drafts((1, 2, 1, ["zvani"]), (2, 3, 2, ["zvani"]), (3, 1, 1, ["x"]))
    )
    response = draft(
        instructor, module, {"count": 3, "free_text_count": 0, "pages": {"first": 2, "last": 3}}
    )
    body = response.json()
    prompt = user_prompt(gateway)
    assert "[page 2]" in prompt and "[page 3]" in prompt and "[page 1]" not in prompt
    assert body["pages_sent"] == [{"first": 2, "last": 3}] and body["pages_not_sent"] == []
    assert len(body["proposals"]) == 2
    assert body["rejected"] == [{"code": "page_out_of_range", "count": 1}]
    (entry,) = body["rejected_drafts"]
    assert entry["code"] == "page_out_of_range" and entry["page"] == 1
    assert entry["text"].startswith("Jautājums numur 3")


@pytest.mark.parametrize(
    "pages",
    [{"first": 1, "last": 9}, {"first": 4, "last": 4}],
)
def test_aut04_a_range_outside_the_module_answers_422_before_the_model(
    instructor, module, deck_source, gateway, pages
):
    assert draft(instructor, module, {"pages": pages}).status_code == 422
    assert gateway.chats == []


@pytest.mark.parametrize(
    "body",
    [
        {"count": 0},
        {"count": 21},
        {"count": 2, "free_text_count": 3},
        {"free_text_count": 9},
        {"levels": []},
        {"levels": [1, 1]},
        {"levels": [4]},
        {"pages": {"first": 3, "last": 2}},
        {"unknown": 1},
        {"seed": {"question_id": "00000000-0000-0000-0000-000000000000", "direction": "up"}},
    ],
)
def test_aut02_a_bad_body_answers_422_before_the_model(
    instructor, module, deck_source, gateway, body
):
    assert draft(instructor, module, body).status_code == 422
    assert gateway.chats == []


def test_aut02_a_draft_with_no_topics_or_four_topics_is_dropped(
    instructor, module, deck_source, gateway
):
    good = steered(base.choice(1), 1, ["zvani", "  zvani ", "Zvani"])  # repeats collapse to one
    none = steered(base.choice(2), 1, [])
    four = steered(base.choice(3), 1, ["a", "b", "c", "d"])
    missing = {k: v for k, v in steered(base.choice(4), 1).items() if k != "topics"}
    english = steered(base.choice(5), 1, ["the first thing you must do"])
    gateway.answer = base.answer([good, none, four, missing, english])
    body = draft(instructor, module, {"count": 5, "free_text_count": 0}).json()
    assert [p["question"]["topics"] for p in body["proposals"]] == [["zvani"]]
    assert body["rejected"] == [{"code": "malformed", "count": 4}]
    assert [d["code"] for d in body["rejected_drafts"]] == ["malformed"] * 4


def test_aut02_a_run_sends_the_existing_questions_and_drops_a_repeat(
    instructor, module, deck_source, gateway
):
    first = draft(instructor, module, {"count": 2, "free_text_count": 0})
    assert first.status_code == 201
    stored = [p["question"]["text"]["lv"] for p in first.json()["proposals"]]
    assert "QUESTIONS THE MODULE ALREADY HAS" not in user_prompt(gateway, 0)
    repeat = steered(base.choice(1), 2, ["zvani"])
    repeat["text"] = stored[0].upper()  # case alone does not make a question new
    fresh = steered(base.choice(7, 2), 2, ["zvani"])
    gateway.answer = base.answer([repeat, fresh])
    second = draft(instructor, module, {"count": 2, "free_text_count": 0}).json()
    prompt = user_prompt(gateway, 1)
    assert all(f"- {text}" in prompt for text in stored)
    assert prompt.index("ALREADY HAS") < prompt.index("SOURCE TEXT")
    assert len(second["proposals"]) == 1
    assert second["rejected_drafts"][0]["code"] == "duplicate"
    assert second["rejected"] == [{"code": "duplicate", "count": 1}]


def test_aut02_one_more_like_a_seed_takes_its_type_and_the_next_level(
    instructor, module, deck_source, gateway
):
    seed = draft(instructor, module, {"count": 1, "free_text_count": 0, "levels": [1]}).json()
    seed_question = seed["proposals"][0]["question"]
    assert seed_question["level"] == 1
    gateway.answer = base.answer([steered(base.choice(8, 3), 2, ["zvani"])])
    response = draft(
        instructor, module, {"seed": {"question_id": seed_question["id"], "direction": "harder"}}
    )
    assert response.status_code == 201, response.text
    prompt = user_prompt(gateway, 1)
    assert "SEED QUESTION" in prompt and "harder than this one" in prompt
    assert seed_question["text"]["lv"] in prompt and "have the seed's type (single)" in prompt
    assert "level 2" in prompt and "Write 1 questions" in prompt and '0 "free_text"' in prompt
    assert len(response.json()["proposals"]) == 1


def test_aut02_a_seed_of_another_module_answers_422(instructor, module, deck_source, gateway):
    other = add_module(instructor, make_course(instructor)["id"])
    seed = draft(instructor, other, {"count": 1, "free_text_count": 0}).json()
    seed_id = seed["proposals"][0]["question"]["id"]
    body = {"seed": {"question_id": seed_id, "direction": "similar"}}
    response = draft(instructor, module, body)
    assert (response.status_code, response.json()["code"]) == (422, "seed_not_in_module")


def test_aut02_a_seed_takes_no_levels_or_free_text_count(instructor, module, deck_source, gateway):
    seed = {"question_id": "00000000-0000-0000-0000-000000000000", "direction": "easier"}
    assert draft(instructor, module, {"seed": seed, "levels": [1]}).status_code == 422
    assert draft(instructor, module, {"seed": seed, "free_text_count": 0}).status_code == 422


@pytest.mark.parametrize(
    "level, direction, target",
    [(1, "similar", 1), (2, "harder", 3), (3, "harder", 3), (2, "easier", 1), (1, "easier", 1)]
    + [(None, "similar", 1), (None, "harder", 2), (None, "easier", 1)],
)
def test_aut02_the_seed_direction_picks_the_level(level, direction, target):
    assert seed_target_level(level, direction) == target


def test_aut02_an_older_prompt_cannot_take_levels_or_a_seed(
    db_app, instructor, module, deck_source, gateway
):
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_prompt_version": "v4"}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    response = draft(instructor, module, {"levels": [1]})
    assert (response.status_code, response.json()["code"]) == (422, "prompt_cannot_steer")
    assert gateway.chats == []
    assert draft(instructor, module, {"count": 2}).status_code == 201  # a count steers any prompt


# --- long decks ----------------------------------------------------------------------------


def chunk_deck(texts, classification="public"):
    return Deck(classification, [DeckChunk(page, page, text) for page, text in texts.items()])


def test_cnt03_groups_cover_every_page_with_text_and_name_the_pages_without():
    deck = chunk_deck({1: "a" * 600, 2: "b" * 600, 3: "c" * 100, 5: "e" * 100})
    found, not_sent = groups(deck, 1, 6, 1000)
    assert [(g.first, g.last) for g in found] == [(1, 1), (2, 3), (5, 5)]
    assert not_sent == [4, 6]
    sent = {p for g in found for p in range(g.first, g.last + 1)}
    assert sent | set(not_sent) == set(range(1, 7)) and sent.isdisjoint(not_sent)


def test_cnt03_one_group_when_the_deck_fits_and_a_chunk_over_the_budget_stands_whole():
    deck = chunk_deck({1: "a" * 50, 2: "b" * 50})
    assert [(g.first, g.last) for g in groups(deck, 1, 2, 1000)[0]] == [(1, 2)]
    big = chunk_deck({1: "a" * 5000, 2: "b" * 50})
    found, _ = groups(big, 1, 2, 1000)
    assert [(g.first, g.last) for g in found] == [(1, 1), (2, 2)]
    assert found[0].deck.chunks[0].text == "a" * 5000  # whole, never cut


def test_cnt03_a_chunk_over_several_pages_never_splits_a_range():
    deck = Deck("public", [DeckChunk(1, 2, "a" * 600), DeckChunk(2, 3, "b" * 600)])
    found, not_sent = groups(deck, 1, 3, 1000)
    assert [(g.first, g.last) for g in found] == [(1, 2), (3, 3)] and not_sent == []


def test_aut02_slots_spread_levels_and_make_the_last_ones_free_text():
    plan = slots(8, 2, [1, 2, 3])
    assert [s.level for s in plan] == [1, 2, 3, 1, 2, 3, 1, 2]
    assert [s.free_text for s in plan] == [False] * 6 + [True] * 2
    assert [[s.level for s in share(plan, part, 3)] for part in range(3)] == [
        [1, 3, 2],
        [2, 1],
        [3, 2, 1],
    ]


def test_cnt03_a_deck_over_the_budget_is_drafted_range_by_range_and_every_page_is_sent(
    db_app, instructor, module, gateway
):
    deck = chunk_deck({1: "Pirmā lapa. " * 60, 2: "Otrā lapa. " * 60, 3: "Trešā lapa. " * 60})
    fake = base.FakeDeckSource(deck)
    db_app.dependency_overrides[base.get_deck_source] = lambda: fake
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_draft_max_chars": 1000}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    gateway.answer = base.answer([])
    body = draft(instructor, module, {"count": 6, "free_text_count": 0}).json()
    assert body["pages_sent"] == [
        {"first": 1, "last": 1},
        {"first": 2, "last": 2},
        {"first": 3, "last": 3},
    ]
    assert body["pages_not_sent"] == []
    assert len(gateway.chats) == 3
    for i, label in enumerate(["Pirmā", "Otrā", "Trešā"]):
        prompt = user_prompt(gateway, i)
        assert label in prompt and "Write 2 questions" in prompt
        assert sum(other in prompt for other in ["Pirmā", "Otrā", "Trešā"]) == 1


def test_cnt03_a_page_without_text_is_named_and_a_short_count_still_reads_every_range(
    db_app, instructor, module, gateway
):
    deck = chunk_deck({1: "Pirmā lapa. " * 60, 3: "Trešā lapa. " * 60})
    fake = base.FakeDeckSource(deck)
    db_app.dependency_overrides[base.get_deck_source] = lambda: fake
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_draft_max_chars": 1000}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    gateway.answer = base.answer([])
    body = draft(instructor, module, {"count": 1, "free_text_count": 0}).json()
    assert body["pages_sent"] == [{"first": 1, "last": 1}, {"first": 3, "last": 3}]
    assert body["pages_not_sent"] == [2]
    assert len(gateway.chats) == 2  # one question per range, though one was asked for


def test_cnt03_a_long_deck_files_the_drafts_of_every_range(db_app, instructor, module, core_engine):
    text = {1: SENTENCES[1][0] + " " + "x " * 400, 2: SENTENCES[2][0] + " " + "y " * 400}
    deck = chunk_deck({**text, 3: SENTENCES[3][0]})
    fake = base.FakeDeckSource(deck)
    db_app.dependency_overrides[base.get_deck_source] = lambda: fake
    settings = db_app.dependency_overrides[get_settings]().model_copy(
        update={"question_draft_max_chars": 1000}
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    gateway = ScriptedGateway(
        base.answer(drafts((0, 1, 1, ["vide"]))),
        base.answer(drafts((2, 2, 2, ["zvani"]))),
    )
    db_app.dependency_overrides[get_gateway] = lambda: gateway
    body = draft(instructor, module, {"count": 2, "free_text_count": 0, "levels": [1, 2]}).json()
    assert len(body["pages_sent"]) == 2 and len(body["proposals"]) == 2
    (event,) = audit_entries(core_engine, "question.draft", f"module/{module['id']}")
    assert event["detail"]["pages_sent"] == body["pages_sent"]


def test_prn07_steered_drafts_still_wait_for_the_owner(
    instructor, owner, module, deck_source, gateway
):
    body = draft(instructor, module, {"count": 4, "levels": [2, 3]}).json()
    assert {p["question"]["status"] for p in body["proposals"]} == {"draft"}
    approved = owner.get(f"/v1/modules/{module['id']}/questions", params={"status": "approved"})
    assert approved.json() == []


def test_prn07_a_learner_cannot_steer_drafting(login_as, module, deck_source, gateway):
    response = draft(login_as("learner1"), module, {"count": 3})
    assert response.status_code == 403 and gateway.chats == []
