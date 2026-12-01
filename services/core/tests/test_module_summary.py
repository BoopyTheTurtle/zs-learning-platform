"""AUT-03, CNT-03, CNT-04, ADR-0011, PRN-07: the AI drafts a module's summary and key terms; a
content owner approves; learners see the approved text only (#243)."""

import json
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.deck_client import Deck, DeckChunk, DeckForbidden, get_deck_source
from app.gateway_client import get_gateway
from tests import courses_helpers
from tests.courses_helpers import ID, audit_entries, publish
from tests.questions_helpers import add_module, make_course
from tests.test_question_drafting import SENTENCES, FakeDeckSource, FakeGateway

catalog = courses_helpers.catalog
empty_courses = courses_helpers.empty_courses

SENTENCE_1 = {
    "text": "Vidi novērtē pirms katras darbības.",
    "page": 1,
    "quote": SENTENCES[1][0],
}
SENTENCE_2 = {"text": "Zvana uz 112 bez kavēšanās.", "page": 2, "quote": SENTENCES[2][0]}
TERM_1 = {
    "term": "Cietušais",
    "definition": "Persona, kurai vajadzīga palīdzība.",
    "page": 2,
    "quote": SENTENCES[2][1],
}


def answer(sentences, terms=()):
    return json.dumps({"sentences": list(sentences), "terms": list(terms)}, ensure_ascii=False)


@pytest.fixture(autouse=True)
def ai_on(login_as, catalog):
    """Other test files leave the AI switch off in the shared database."""
    assert login_as("admin1").put("/v1/admin/ai", json={"enabled": True}).status_code == 200


@pytest.fixture
def deck_source(db_app):
    fake = FakeDeckSource()
    db_app.dependency_overrides[get_deck_source] = lambda: fake
    return fake


@pytest.fixture
def gateway(db_app):
    fake = FakeGateway(answer([SENTENCE_1, SENTENCE_2], [TERM_1]))
    db_app.dependency_overrides[get_gateway] = lambda: fake
    return fake


@pytest.fixture
def instructor(login_as):
    return login_as("instructor1")


@pytest.fixture
def owner(login_as):
    return login_as("owner1")


@pytest.fixture
def learner(login_as):
    return login_as("learner1")


@pytest.fixture
def module(instructor):
    return add_module(instructor, make_course(instructor)["id"])


def ask(client, module):
    return client.post(f"/v1/modules/{module['id']}/summary-drafts")


def summary_of(client, module):
    return client.get(f"/v1/modules/{module['id']}/summary")


def approve(owner, proposal):
    response = owner.post(f"/v1/proposals/{proposal['id']}/approve")
    assert response.status_code == 200, response.text
    return response.json()


def drafted(instructor, module):
    response = ask(instructor, module)
    assert response.status_code == 201, response.text
    return response.json()


def test_aut03_a_summary_lands_as_a_draft_proposal_with_quotes_and_pages(
    instructor, owner, module, deck_source, gateway
):
    body = drafted(instructor, module)
    proposal = body["proposal"]
    assert (proposal["kind"], proposal["status"], proposal["origin"]) == (
        "module_summary",
        "draft",
        "ai",
    )
    assert proposal["proposed_by"] == "service:drafter"
    summary = proposal["summary"]
    assert (summary["status"], summary["version"], summary["origin"]) == ("draft", 1, "ai")
    assert [(s["page"], s["quote"]) for s in summary["sentences"]] == [
        (1, SENTENCES[1][0]),
        (2, SENTENCES[2][0]),
    ]
    assert summary["terms"][0]["term"] == {"lv": "Cietušais", "en": ""}
    assert body["rejected"] == [] and body["pages_sent"] == [{"first": 1, "last": 3}]
    assert body["generation"]["prompt_version"] == "v1"
    queue = owner.get("/v1/proposals", params={"kind": "module_summary"}).json()
    assert [p["id"] for p in queue] == [proposal["id"]]


def test_cnt03_nothing_shows_to_a_learner_before_a_content_owner_approves(
    instructor, owner, learner, module, deck_source, gateway
):
    proposal = drafted(instructor, module)["proposal"]
    publish(instructor, owner, module["course_id"])
    assert summary_of(learner, module).status_code == 404
    assert summary_of(instructor, module).status_code == 404  # a draft is read as a proposal
    approved = approve(owner, proposal)
    assert approved["status"] == "approved"
    shown = summary_of(learner, module)
    assert shown.status_code == 200
    assert shown.json()["sentences"][0] == {
        "text": "Vidi novērtē pirms katras darbības.",
        "quote": SENTENCES[1][0],
        "source": {
            "document_id": module["document_id"],
            "version_id": module["version_id"],
            "page": 1,
        },
    }


def test_cnt03_the_module_page_text_comes_in_both_locales(
    instructor, owner, learner, module, deck_source, gateway
):
    proposal = drafted(instructor, module)["proposal"]
    publish(instructor, owner, module["course_id"])
    summary = proposal["summary"]
    edited = instructor.patch(
        f"/v1/module-summaries/{summary['id']}",
        json={
            "sentences": [
                {
                    "text": {
                        "lv": "Vidi novērtē pirms katras darbības.",
                        "en": "Assess the scene.",
                    },
                    "page": 1,
                    "quote": SENTENCES[1][0],
                }
            ],
            "terms": [
                {
                    "term": {"lv": "Cietušais", "en": "Casualty"},
                    "definition": {"lv": "Persona, kurai vajadzīga palīdzība.", "en": ""},
                    "page": 2,
                    "quote": SENTENCES[2][1],
                }
            ],
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["proposal_id"] == proposal["id"]  # a draft keeps its open proposal
    approve(owner, proposal)
    lv = learner.get(f"/v1/modules/{module['id']}/summary", params={"lang": "lv"}).json()
    en = learner.get(f"/v1/modules/{module['id']}/summary", params={"lang": "en"}).json()
    assert lv["sentences"][0]["text"] == "Vidi novērtē pirms katras darbības."
    assert en["sentences"][0]["text"] == "Assess the scene."
    assert (lv["terms"][0]["term"], en["terms"][0]["term"]) == ("Cietušais", "Casualty")
    # No English definition: the Latvian one shows.
    assert en["terms"][0]["definition"] == "Persona, kurai vajadzīga palīdzība."


def test_aut03_the_validator_drops_what_the_page_does_not_say(
    instructor, module, deck_source, gateway
):
    wrong_page = {**SENTENCE_1, "page": 3}  # the quote is on page 1
    invented = {**SENTENCE_2, "quote": "Šī frāze nav nevienā lappusē."}
    missing = {**SENTENCE_2, "page": 9}
    bad_term = {**TERM_1, "quote": "Cita frāze, kuras tur nav."}
    gateway.answer = answer([SENTENCE_1, wrong_page, invented, missing], [TERM_1, bad_term])
    body = drafted(instructor, module)
    assert len(body["proposal"]["summary"]["sentences"]) == 1
    assert len(body["proposal"]["summary"]["terms"]) == 1
    assert [(r["item"], r["code"], r["page"]) for r in body["rejected"]] == [
        ("sentence", "quote_not_found", 3),
        ("sentence", "quote_not_found", 2),
        ("sentence", "source_page_missing", 9),
        ("term", "quote_not_found", 2),
    ]
    assert body["rejected"][1]["text"] == SENTENCE_2["text"]


def test_aut03_nothing_that_passes_stores_nothing_and_answers_200(
    instructor, owner, module, deck_source, gateway
):
    gateway.answer = answer([{**SENTENCE_1, "quote": "Tāda teikuma lappusē nav nekur."}])
    response = ask(instructor, module)
    assert response.status_code == 200, response.text
    assert response.json()["proposal"] is None and len(response.json()["rejected"]) == 1
    assert owner.get("/v1/proposals", params={"kind": "module_summary"}).json() == []


def test_aut04_a_page_outside_the_modules_range_is_dropped(
    instructor, module, deck_source, gateway
):
    ranged = add_module(instructor, make_course(instructor)["id"], first_page=2, last_page=3)
    body = drafted(instructor, ranged)
    assert body["pages_sent"] == [{"first": 2, "last": 3}]
    assert [r["code"] for r in body["rejected"]] == ["page_out_of_range"]
    assert [s["page"] for s in body["proposal"]["summary"]["sentences"]] == [2]
    prompt = gateway.chats[-1][0][1]["content"]
    assert SENTENCES[2][0] in prompt and SENTENCES[1][0] not in prompt


def test_adr0011_a_safety_critical_course_gets_the_quotes_only(
    instructor, owner, learner, deck_source, gateway
):
    course = make_course(instructor, safety_critical=True)
    module = add_module(instructor, course["id"])
    gateway.answer = answer(
        [{"page": 1, "quote": SENTENCES[1][0]}, {"page": 2, "quote": SENTENCES[2][0]}],
        [{"term": "112", "page": 2, "quote": SENTENCES[2][0]}],
    )
    body = drafted(instructor, module)
    summary = body["proposal"]["summary"]
    assert [s["text"] for s in summary["sentences"]] == [None, None]
    assert summary["terms"][0]["definition"] is None
    assert "SAFETY-CRITICAL" in gateway.chats[-1][0][0]["content"]
    publish(instructor, owner, course["id"])
    approve(owner, body["proposal"])
    shown = summary_of(learner, module).json()
    assert shown["sentences"][0]["text"] is None
    assert shown["sentences"][0]["quote"] == SENTENCES[1][0]
    assert shown["terms"][0] == {
        "term": "112",
        "definition": None,
        "quote": SENTENCES[2][0],
        "source": shown["terms"][0]["source"],
    }


def test_adr0011_a_sentence_the_model_wrote_is_dropped_in_a_safety_critical_course(
    instructor, deck_source, gateway
):
    module = add_module(instructor, make_course(instructor, safety_critical=True)["id"])
    gateway.answer = answer(
        [SENTENCE_1, {"page": 2, "quote": SENTENCES[2][0]}],
        [
            {"term": "Zvani", "page": 2, "quote": SENTENCES[2][0]},
            {"term": "Ugunsgrēks", "page": 2, "quote": SENTENCES[2][0]},  # not in its quote
        ],
    )
    body = drafted(instructor, module)
    assert [(r["item"], r["code"]) for r in body["rejected"]] == [
        ("sentence", "model_text_not_allowed"),
        ("term", "malformed"),
    ]
    assert len(body["proposal"]["summary"]["sentences"]) == 1
    assert len(body["proposal"]["summary"]["terms"]) == 1


def test_adr0011_an_edit_in_a_safety_critical_course_may_not_add_model_text(
    instructor, deck_source, gateway
):
    module = add_module(instructor, make_course(instructor, safety_critical=True)["id"])
    gateway.answer = answer([{"page": 1, "quote": SENTENCES[1][0]}])
    summary = drafted(instructor, module)["proposal"]["summary"]
    refused = instructor.patch(
        f"/v1/module-summaries/{summary['id']}",
        json={
            "sentences": [{"text": {"lv": "Manis teikums."}, "page": 1, "quote": SENTENCES[1][0]}]
        },
    )
    assert refused.status_code == 422, refused.text
    assert "model_text_not_allowed" in refused.text


def test_prn07_only_a_content_owner_approves_and_the_approval_is_audited(
    instructor, owner, client_as, module, deck_source, gateway, core_engine
):
    proposal = drafted(instructor, module)["proposal"]
    path = f"/v1/proposals/{proposal['id']}/approve"
    assert instructor.post(path).status_code == 403
    assert client_as("service:drafter", "ai_service").post(path).status_code == 403
    approve(owner, proposal)
    (event,) = audit_entries(core_engine, "summary.approve", f"summary/{proposal['target_id']}")
    assert event["actor"] == ID["owner1"]
    assert event["detail"]["version"] == 1 and event["detail"]["approver"] == ID["owner1"]
    assert owner.post(path).status_code == 409  # no longer a draft


def test_prn07_the_draft_call_is_audited_with_model_provider_and_prompt_version(
    instructor, module, deck_source, gateway, core_engine
):
    drafted(instructor, module)
    (event,) = audit_entries(core_engine, "summary.draft", f"module/{module['id']}")
    assert event["actor"] == ID["instructor1"]
    detail = event["detail"]
    assert (detail["sentences"], detail["terms"], detail["quotes_only"]) == (2, 1, False)
    assert (detail["model"], detail["provider"], detail["prompt_version"]) == (
        "fake-model",
        "fake-provider",
        "v1",
    )


@pytest.mark.parametrize(
    ("username", "status"),
    [("learner1", 403), ("admin1", 403), ("owner1", 201), ("instructor1", 201)],
)
def test_prn07_who_may_ask_for_a_summary(
    login_as, instructor, module, deck_source, gateway, username, status
):
    assert ask(login_as(username), module).status_code == status


def test_cnt01_an_instructor_who_does_not_own_the_course_cannot_ask(
    login_as, module, deck_source, gateway
):
    refused = ask(login_as("instructor2"), module)
    assert (refused.status_code, refused.json()["code"]) == (403, "not_course_owner")


def test_cnt03_a_new_draft_replaces_the_open_one_and_leaves_the_approved_text_shown(
    instructor, owner, learner, module, deck_source, gateway
):
    first = drafted(instructor, module)["proposal"]
    publish(instructor, owner, module["course_id"])
    approve(owner, first)
    second = drafted(instructor, module)["proposal"]
    assert summary_of(learner, module).json()["version"] == 1  # still the approved text
    third = drafted(instructor, module)["proposal"]
    old = owner.get("/v1/proposals", params={"kind": "module_summary", "status": "rejected"}).json()
    assert [(p["id"], p["decision_note"]) for p in old] == [(second["id"], "replaced")]
    assert [
        p["id"] for p in owner.get("/v1/proposals", params={"kind": "module_summary"}).json()
    ] == [third["id"]]
    approve(owner, third)
    assert summary_of(learner, module).status_code == 200
    queue = owner.get("/v1/proposals", params={"kind": "module_summary"}).json()
    assert queue == []


def test_cnt03_editing_an_approved_summary_hides_it_until_it_is_approved_again(
    instructor, owner, learner, module, deck_source, gateway
):
    proposal = drafted(instructor, module)["proposal"]
    publish(instructor, owner, module["course_id"])
    approve(owner, proposal)
    edited = instructor.patch(
        f"/v1/module-summaries/{proposal['target_id']}",
        json={
            "sentences": [{"text": {"lv": "Jauns teikums."}, "page": 1, "quote": SENTENCES[1][0]}]
        },
    )
    body = edited.json()
    assert (edited.status_code, body["status"], body["version"]) == (200, "draft", 2)
    assert body["proposal_id"] not in (None, proposal["id"])
    assert summary_of(learner, module).status_code == 404
    approve(owner, {"id": body["proposal_id"]})
    assert summary_of(learner, module).json()["sentences"][0]["text"] == "Jauns teikums."


def test_cnt03_an_edit_whose_quote_is_not_on_its_page_answers_422(
    instructor, module, deck_source, gateway
):
    summary = drafted(instructor, module)["proposal"]["summary"]
    refused = instructor.patch(
        f"/v1/module-summaries/{summary['id']}",
        json={"terms": [{**TERM_1, "term": {"lv": "Cietušais"}, "definition": None, "page": 3}]},
    )
    assert refused.status_code == 422 and "quote_not_found" in refused.text
    outside = instructor.patch(
        f"/v1/module-summaries/{summary['id']}",
        json={"sentences": [{"text": None, "page": 99, "quote": SENTENCES[1][0]}]},
    )
    assert outside.status_code == 422 and "source_page_missing" in outside.text


def test_cnt03_approval_answers_422_when_a_quote_left_its_page(
    db_app, instructor, owner, module, deck_source, gateway
):
    proposal = drafted(instructor, module)["proposal"]
    deck_source.deck = Deck("public", [DeckChunk(p, p, "Cits teksts.") for p in (1, 2, 3)])
    refused = owner.post(f"/v1/proposals/{proposal['id']}/approve")
    assert refused.status_code == 422, refused.text
    assert owner.get("/v1/proposals", params={"kind": "module_summary"}).json()[0]["status"] == (
        "draft"
    )


def test_cnt03_a_content_owner_withdraws_an_approved_summary(
    instructor, owner, learner, module, deck_source, gateway, core_engine
):
    proposal = drafted(instructor, module)["proposal"]
    publish(instructor, owner, module["course_id"])
    approve(owner, proposal)
    path = f"/v1/module-summaries/{proposal['target_id']}/withdraw"
    assert instructor.post(path).status_code == 403
    withdrawn = owner.post(path)
    assert withdrawn.status_code == 200, withdrawn.text
    assert (withdrawn.json()["status"], withdrawn.json()["version"]) == ("draft", 1)
    assert withdrawn.json()["proposal_id"] is not None
    assert summary_of(learner, module).status_code == 404
    assert (owner.post(path).status_code, owner.post(path).json()["code"]) == (409, "not_approved")
    assert (
        len(audit_entries(core_engine, "summary.withdraw", f"summary/{proposal['target_id']}")) == 1
    )


def test_prn07_a_content_owner_discards_a_draft_summary(
    instructor, owner, module, deck_source, gateway
):
    proposal = drafted(instructor, module)["proposal"]
    rejected = owner.post(f"/v1/proposals/{proposal['id']}/reject")
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert owner.get("/v1/proposals", params={"kind": "module_summary"}).json() == []
    assert (
        instructor.patch(
            f"/v1/module-summaries/{proposal['target_id']}", json={"terms": []}
        ).status_code
        == 404
    )


def test_aut03_a_drafting_job_of_the_module_blocks_the_call(
    instructor, module, deck_source, gateway, core_engine
):
    with core_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO core.drafting_jobs (id, module_id, requested_by, status) "
                "VALUES (:id, :m, 'x', 'running')"
            ),
            {"id": uuid4(), "m": module["id"]},
        )
    refused = ask(instructor, module)
    assert (refused.status_code, refused.json()["code"]) == (409, "drafting_in_progress")


def test_scn06_the_ai_switch_off_stops_the_call(login_as, instructor, module, deck_source, gateway):
    admin = login_as("admin1")
    assert admin.put("/v1/admin/ai", json={"enabled": False}).status_code == 200
    try:
        refused = ask(instructor, module)
        assert (refused.status_code, refused.json()["code"]) == (503, "ai_disabled")
        assert gateway.chats == []
    finally:
        admin.put("/v1/admin/ai", json={"enabled": True})


def test_aut03_a_gateway_failure_answers_503_and_stores_nothing(
    instructor, owner, module, deck_source, gateway
):
    from app.gateway_client import GatewayError

    gateway.error = GatewayError("down")
    refused = ask(instructor, module)
    assert (refused.status_code, refused.json()["code"]) == (503, "ai_unavailable")
    assert owner.get("/v1/proposals", params={"kind": "module_summary"}).json() == []


@pytest.mark.parametrize(
    "deck, status, code",
    [
        (DeckForbidden(), 403, "deck_not_readable"),
        (Deck("public", []), 422, "deck_empty"),
    ],
)
def test_aut03_doc06_a_deck_that_cannot_be_read_names_its_cause_and_stores_nothing(
    instructor, owner, module, deck_source, gateway, deck, status, code
):
    """#341: the call names the deck as the cause; the gateway is never asked."""
    if isinstance(deck, Exception):
        deck_source.error = deck
    else:
        deck_source.deck = deck
    refused = ask(instructor, module)
    assert (refused.status_code, refused.json()["code"]) == (status, code)
    assert gateway.chats == []
    assert owner.get("/v1/proposals", params={"kind": "module_summary"}).json() == []


def test_cnt03_a_learner_of_another_group_does_not_see_the_summary_route(
    instructor, owner, module, deck_source, gateway, client_as
):
    proposal = drafted(instructor, module)["proposal"]
    publish(instructor, owner, module["course_id"])
    approve(owner, proposal)
    stranger = client_as("zs-not-in-any-group", "learner")
    assert summary_of(stranger, module).status_code == 404
