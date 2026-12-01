"""RAG-06, SEC-09, SEC-23 (#249): a content owner marks a refused or unhelpful answer as an eval
case, and a command exports the marked cases in the eval set's production format."""

import sys
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text

from app.audit import AuditEvent
from app.config import Settings, get_settings
from app.main import app
from app.tools import export_eval_cases
from tests import corpus
from tests.conftest import SECRET
from tests.corpus import BLEEDING, as_user
from tests.test_answer import ask
from tests.test_safety_critical import put

EVAL = Path(__file__).resolve().parents[3] / "eval"
sys.path.insert(0, str(EVAL))

from zs_eval import production  # noqa: E402

BASE = EVAL / "data" / "production" / "synthetic"


def owner(clearance="restricted"):
    return as_user("content_owner", clearance=clearance, sub="owner1")


@pytest.fixture
def bleeding(index_env):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    index_env.gateway.replies = ["NO_ANSWER"]
    return index_env


def refused(question="Kā lietot žņaugu?"):
    assert ask(question).json()["status"] == "refused"


def listing(client=None, query=""):
    response = (client or owner()).get(f"/v1/answer-outcomes{query}")
    assert response.status_code == 200, response.text
    return response.json()


def mark(outcome_id, value=True, client=None):
    return (client or owner()).put(
        f"/v1/answer-outcomes/{outcome_id}/eval-case", json={"eval_case": value}
    )


def rows(env, sql="SELECT * FROM answer_outcomes ORDER BY at"):
    with env.engine.connect() as conn:
        return conn.execute(text(sql)).mappings().all()


# --- listing ---


def test_rag06_the_list_holds_refused_and_unhelpful_outcomes_without_a_user_id(bleeding):
    refused()
    bleeding.gateway.replies = [
        "[1] «Žņaugu uzliek virs brūces un pievelk, līdz asiņošana apstājas.»"
    ]
    answered = ask("Kā lietot žņaugu?").json()
    assert answered["status"] == "answered"
    assert (
        as_user("learner", sub="learner1")
        .post(f"/v1/answers/{answered['answer_id']}/rating", json={"rating": "helpful"})
        .status_code
        == 201
    )
    bleeding.gateway.replies = ["NO_ANSWER"]
    unhelpful = ask("Kā lietot žņaugu?").json()
    bleeding.gateway.replies = [
        "[1] «Žņaugu uzliek virs brūces un pievelk, līdz asiņošana apstājas.»"
    ]
    third = ask("Kā pārsiet brūci?").json()
    assert third["status"] == "answered"
    as_user("learner", sub="learner1").post(
        f"/v1/answers/{third['answer_id']}/rating", json={"rating": "not_helpful"}
    )
    found = listing()
    assert len(found) == 3  # two refusals and the answer rated not_helpful; the helpful one is out
    assert unhelpful["answer_id"] not in str(found)
    assert not {k for o in found for k in o if "user" in k or k in {"sub", "answer_id"}}
    assert {o["status"] for o in found} == {"refused", "answered"}
    only = listing(query="?kind=not_helpful")
    assert [o["rating"] for o in only] == ["not_helpful"]
    assert {o["status"] for o in listing(query="?kind=refused")} == {"refused"}


def test_rag06_a_stored_question_text_shows_and_a_missing_one_is_null(bleeding):
    refused()
    assert listing()[0]["question"] == "Kā lietot žņaugu?"
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, query_classification="public"
    )
    refused("Spiedošais pārsējs?")
    by_question = {o["question"] for o in listing()}
    assert by_question == {"Kā lietot žņaugu?", None}


def test_rag06_the_list_filters_by_eval_case_and_topic(bleeding):
    refused()
    refused("Spiedošais pārsējs?")
    first = listing()[0]
    assert mark(first["id"]).status_code == 200
    assert [o["id"] for o in listing(query="?eval_case=true")] == [first["id"]]
    assert first["id"] not in [o["id"] for o in listing(query="?eval_case=false")]
    assert [o["id"] for o in listing(query=f"?topic={first['topic']}")] == [first["id"]]


@pytest.mark.parametrize(
    "client",
    [
        as_user("admin", sub="a1"),
        as_user("instructor", sub="i1"),
        as_user("learner", sub="l1"),
    ],
)
def test_sec09_only_a_content_owner_reads_and_marks_outcomes(bleeding, client):
    refused()
    outcome = listing()[0]
    assert client.get("/v1/answer-outcomes").status_code == 403
    assert mark(outcome["id"], client=client).status_code == 403


def test_sec09_a_service_principal_and_a_missing_token_are_refused(bleeding):
    from fastapi.testclient import TestClient

    assert TestClient(app).get("/v1/answer-outcomes").status_code == 401
    assert (
        as_user("content_owner", sub="service:core").get("/v1/answer-outcomes").status_code == 403
    )


def test_sec03_an_outcome_above_the_readers_clearance_is_left_out(bleeding):
    internal = corpus.upload_and_approve(BLEEDING, "internal", "Iekšējais")[0]
    assert put(internal, False).status_code == 200
    refused()
    as_user("learner", clearance="internal", sub="learner2").post(
        "/v1/answer",
        json={"question": "Spiedošais pārsējs?", "scope": {"document_id": internal}},
    )
    with bleeding.engine.begin() as conn:
        conn.execute(text("UPDATE answer_outcomes SET retrieved_classification = 'public'"))
        conn.execute(
            text(
                "UPDATE answer_outcomes SET retrieved_classification = 'internal' "
                "WHERE question LIKE 'Spiedo%'"
            )
        )
    assert len(listing(owner("public"))) == 1
    assert len(listing(owner("internal"))) == 2
    hidden = [o["id"] for o in listing(owner("internal")) if o["scope"]][0]
    assert mark(hidden, client=owner("public")).status_code == 404


def test_sec03_an_outcome_scoped_to_a_document_above_clearance_is_left_out(bleeding):
    internal = corpus.upload_and_approve(BLEEDING, "internal", "Iekšējais")[0]
    assert put(internal, False).status_code == 200
    as_user("learner", clearance="internal", sub="learner2").post(
        "/v1/answer", json={"question": "Kā lietot žņaugu?", "scope": {"document_id": internal}}
    )
    with bleeding.engine.begin() as conn:
        conn.execute(text("UPDATE answer_outcomes SET retrieved_classification = NULL"))
    assert listing(owner("public")) == []
    assert len(listing(owner("internal"))) == 1


# --- marking ---


def test_rag06_marking_is_idempotent_and_changes_nothing_else(bleeding):
    refused()
    before = listing()[0]
    first = mark(before["id"])
    second = mark(before["id"])
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json() == {**before, "eval_case": True}
    assert mark(before["id"], False).json()["eval_case"] is False


def test_rag06_an_outcome_with_no_stored_text_cannot_be_marked(bleeding):
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, query_classification="public"
    )
    refused()
    outcome = listing()[0]
    assert outcome["question"] is None
    response = mark(outcome["id"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "question_not_stored"


def test_rag06_an_unknown_outcome_is_404_and_a_bad_body_is_422(bleeding):
    assert mark("5f1c7f4e-3a0c-4b8e-9d3c-0123456789ab").status_code == 404
    refused()
    outcome = listing()[0]
    response = owner().put(f"/v1/answer-outcomes/{outcome['id']}/eval-case", json={})
    assert response.status_code == 422


def test_rag06_marking_records_an_audit_event_without_the_question(bleeding):
    refused()
    outcome = listing()[0]
    mark(outcome["id"])
    [event] = [e for e in bleeding.sink.events if e.action == "eval_case.mark"]
    assert (event.actor, event.target) == ("owner1", outcome["id"])
    assert event.detail == {"eval_case": True}


def test_sec23_a_marked_outcome_survives_retention_and_an_unmarked_one_does_not(bleeding):
    refused()
    refused("Spiedošais pārsējs?")
    keep = next(o for o in listing() if o["question"].startswith("Kā"))
    mark(keep["id"])
    with bleeding.engine.begin() as conn:
        conn.execute(text("UPDATE answer_outcomes SET at = now() - interval '91 days'"))
    refused("Cits jautājums par žņaugu?")
    left = {str(r["id"]) for r in rows(bleeding)}
    assert keep["id"] in left
    assert len(left) == 2  # the marked old one and the new one
    assert [o["id"] for o in listing(query="?eval_case=true")] == [keep["id"]]


# --- export ---


def export(env, tmp_path, clearance="internal"):
    return export_eval_cases.run(
        env.engine, env.sink, clearance=clearance, base=BASE, out=tmp_path / "reviewed", actor="ed"
    )


def mark_all(env):
    for o in listing():
        assert mark(o["id"]).status_code == 200


def test_rag06_only_marked_cases_export_and_the_export_loads_in_the_harness(bleeding, tmp_path):
    refused()
    refused("Spiedošais pārsējs?")
    marked = next(o for o in listing() if o["question"].startswith("Kā"))
    mark(marked["id"])
    result = export(bleeding, tmp_path)
    assert result.cases == 1
    loaded = production.load_corpus(tmp_path / "reviewed")
    [question] = loaded.questions
    assert question.question == "Kā lietot žņaugu?"
    assert question.answer is False
    assert question.reason == "no_source"
    assert {d.id for d in loaded.documents} == {
        d.id for d in production.load_corpus(BASE).documents
    }
    assert all(d.path.is_file() for d in loaded.documents)


def test_rag06_the_export_holds_no_user_id_and_no_answer_id(bleeding, tmp_path):
    refused()
    mark_all(bleeding)
    answer_id = str(rows(bleeding)[0]["answer_id"])
    export(bleeding, tmp_path)
    written = (tmp_path / "reviewed" / "manifest.yaml").read_text(encoding="utf-8")
    assert "learner1" not in written and answer_id not in written
    cases = yaml.safe_load(written)["questions"]
    assert set(cases[0]) <= {"id", "category", "question", "expect"}


def test_rag06_the_export_stays_within_the_exporters_clearance(bleeding, tmp_path):
    refused()
    refused("Spiedošais pārsējs?")
    mark_all(bleeding)
    with bleeding.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE answer_outcomes SET retrieved_classification = 'restricted' "
                "WHERE question LIKE 'Spiedo%'"
            )
        )
    assert export(bleeding, tmp_path, "internal").cases == 1
    assert export(bleeding, tmp_path, "restricted").cases == 2
    assert export(bleeding, tmp_path, "public").cases == 1


def test_rag06_an_export_records_one_audit_event_with_counts_only(bleeding, tmp_path):
    refused()
    mark_all(bleeding)
    export(bleeding, tmp_path, "internal")
    [event] = [e for e in bleeding.sink.events if e.action == "eval.export"]
    assert isinstance(event, AuditEvent)
    assert event.actor == "ed"
    assert event.detail == {"cases": 1, "clearance": "internal"}
    assert "žņaug" not in str(event)


def test_rag06_an_export_with_no_marked_case_writes_nothing(bleeding, tmp_path):
    refused()
    result = export(bleeding, tmp_path)
    assert result.cases == 0
    assert not (tmp_path / "reviewed").exists()
