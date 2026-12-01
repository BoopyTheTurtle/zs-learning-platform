"""SCN-06, SEC-10, SEC-25: with the AI off, search and answer say so and curators keep working;
every answer or refusal writes one coded audit event that names the model, never the text."""

import pytest

from tests import corpus
from tests.corpus import BLEEDING
from tests.test_answer import ask, quoting


@pytest.fixture
def bleeding(index_env):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    index_env.sink.events.clear()
    return index_env


def ai_answers(env):
    return [e for e in env.sink.events if e.action == "ai.answer"]


def test_scn06_answer_and_search_refuse_while_the_ai_is_off(bleeding, ai_switch):
    ai_switch.on = False
    for response in (ask("Kā apturēt asiņošanu?"), corpus.search("asiņošana")):
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "ai_switched_off"
    assert bleeding.gateway.chat_calls == []


def test_scn06_curators_still_publish_and_withdraw_while_the_ai_is_off(index_env, ai_switch):
    ai_switch.on = False
    _, version_id = corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    response = corpus.owner().post(f"/v1/versions/{version_id}/withdraw")
    assert response.status_code == 200


def test_sec10_an_answer_event_names_the_model_and_the_version(bleeding):
    bleeding.gateway.replies = [quoting("asiņošan")]
    response = ask("Kā apturēt asiņošanu?")
    assert response.json()["status"] == "answered"
    (event,) = ai_answers(bleeding)
    assert event.actor == event.target == "learner1"
    assert event.detail["outcome"] == "answered"
    assert event.detail["model"] == "fake-chat-1"
    assert event.detail["model_version"] == "cfg-test"
    assert event.detail["locality"] == "local" and event.detail["showcase"] is False
    assert len(event.detail["document_ids"]) == 1 and len(event.detail["version_ids"]) == 1


def test_sec25_the_audit_event_never_carries_the_question_or_the_answer(bleeding):
    bleeding.gateway.replies = [quoting("asiņošan")]
    question = "Kā apturēt asiņošanu ar žņaugu?"
    response = ask(question)
    (event,) = ai_answers(bleeding)
    dumped = repr(event.detail)
    assert question not in dumped and "žņaug" not in dumped
    assert response.json()["answer"] not in dumped


def test_sec25_a_refusal_without_a_model_call_is_recorded_without_a_model(bleeding):
    ask("Kāda ir morfija deva?")
    (event,) = ai_answers(bleeding)
    assert event.detail == {"outcome": "refused", "reason": "medic_level", "mode": "quotes"}


def test_sec25_each_question_writes_exactly_one_event(bleeding):
    bleeding.gateway.replies = ["NO_ANSWER"]
    ask("Kā apturēt asiņošanu?")
    ask("Kāda ir morfija deva?")
    assert [e.detail["reason"] for e in ai_answers(bleeding)] == ["no_source", "medic_level"]


def test_sec10_a_model_name_core_would_refuse_is_left_out_not_sent(bleeding):
    bleeding.gateway.model = "bad name with spaces"
    bleeding.gateway.replies = [quoting("asiņošan")]
    ask("Kā apturēt asiņošanu?")
    (event,) = ai_answers(bleeding)
    assert "model" not in event.detail and event.detail["model_version"] == "cfg-test"
