"""ADR-0011, AST-03, SEC-03, PRN-07 (#222): a document is safety-critical until its uploader or a
curator says otherwise, and the change writes an audit event."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from tests import corpus
from tests.corpus import BLEEDING, DEPLOYMENT, as_user


def put(document_id, value=False, client=None, **body):
    payload = {"safety_critical": value, **body}
    return (client or corpus.owner()).put(
        f"/v1/documents/{document_id}/safety-critical", json=payload
    )


def changes(env):
    return [e for e in env.sink.events if e.action == "document.safety_critical"]


@pytest.fixture
def document(index_env):
    document_id, _ = corpus.upload_and_approve(BLEEDING, "public", "Asiņošana")
    index_env.sink.events.clear()
    return document_id


def test_adr0011_a_new_document_is_safety_critical(index_env):
    uploaded = corpus.upload(BLEEDING, "public", "Asiņošana")
    assert uploaded["document"]["safety_critical"] is True
    listed = corpus.owner().get("/v1/documents").json()
    assert [d["safety_critical"] for d in listed] == [True]


def test_adr0011_a_document_stored_before_the_flag_counts_as_safety_critical(index_env):
    """The column's default, not the service, sets the flag: a row written without it is true."""
    document_id = corpus.new_id()
    with index_env.engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO documents (id, title, classification, language, created_by)"
                " VALUES (:id, 'Vecs', 'public', 'lv', 'instr1')"
            ),
            {"id": document_id},
        )
        flag = conn.execute(
            text("SELECT safety_critical FROM documents WHERE id = :id"), {"id": document_id}
        ).scalar_one()
    assert flag is True


def test_adr0011_a_curator_changes_the_flag_and_the_change_is_audited(index_env, document):
    response = put(document, False)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["id"], body["safety_critical"]) == (document, False)
    assert body["latest_version"]["status"] == "published"
    (event,) = changes(index_env)
    assert (event.actor, event.target) == ("owner1", document)
    assert event.detail == {"from": True, "to": False}
    assert corpus.owner().get("/v1/documents").json()[0]["safety_critical"] is False

    assert put(document, True).json()["safety_critical"] is True
    assert changes(index_env)[-1].detail == {"from": False, "to": True}


def test_adr0011_setting_the_value_the_document_has_writes_no_event(index_env, document):
    assert put(document, True).status_code == 200
    assert changes(index_env) == []
    put(document, False)
    put(document, False)
    assert len(changes(index_env)) == 1


def test_sec03_the_uploader_may_change_the_flag_and_another_instructor_may_not(index_env, document):
    other = put(document, False, client=as_user("instructor", sub="instr2"))
    assert other.status_code == 403
    assert other.json()["detail"]["code"] == "role_not_permitted"
    assert changes(index_env) == []
    own = put(document, False, client=as_user("instructor", sub="instr1"))
    assert own.status_code == 200 and own.json()["safety_critical"] is False
    assert changes(index_env)[0].actor == "instr1"
    assert put(document, True, client=as_user("admin", sub="admin1")).status_code == 200


@pytest.mark.parametrize(
    ("sub", "roles"),
    [
        ("learner1", ("learner",)),
        ("service:ai", ("ai_service",)),
        ("service:ai", ("content_owner", "admin")),  # a service never writes, whatever it claims
        ("service:knowledge", ("instructor",)),
    ],
)
def test_prn07_a_learner_and_every_service_principal_get_403(index_env, document, sub, roles):
    response = put(document, False, client=as_user(*roles, sub=sub))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "role_not_permitted"
    assert changes(index_env) == []
    assert corpus.owner().get("/v1/documents").json()[0]["safety_critical"] is True


def test_sec03_a_missing_document_and_one_above_the_clearance_look_the_same(index_env):
    secret, _ = corpus.upload_and_approve(DEPLOYMENT, "restricted", "Izvietojums")
    index_env.sink.events.clear()
    low = corpus.owner(clearance="internal")
    for document_id in (secret, corpus.new_id(), "not-a-uuid"):
        response = put(document_id, False, client=low)
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "document_not_found"
    assert changes(index_env) == []
    assert put(secret, False).status_code == 200  # the same curator with the clearance


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"safety_critical": "false"},
        {"safety_critical": 0},
        {"safety_critical": None},
        {"safety_critical": False, "reason": "law, not medicine"},
    ],
)
def test_adr0011_the_body_is_one_boolean_and_nothing_else(index_env, document, body):
    response = corpus.owner().put(f"/v1/documents/{document}/safety-critical", json=body)
    assert response.status_code == 422
    assert changes(index_env) == []


def test_sec03_the_route_needs_a_token(index_env, document):
    response = TestClient(app).put(
        f"/v1/documents/{document}/safety-critical", json={"safety_critical": False}
    )
    assert response.status_code == 401


def test_adr0011_the_flag_holds_for_a_withdrawn_document_and_for_a_new_version(index_env, document):
    assert put(document, False).status_code == 200
    revised = [*BLEEDING[:-1], ("p", "Spiedošo pārsēju maina reizi dienā, ja tas samirkst.")]
    second = corpus.upload(revised, document_id=document)
    assert second["document"]["safety_critical"] is False  # a new version keeps the flag
    version_id = second["version"]["id"]
    assert corpus.owner().post(f"/v1/versions/{version_id}/withdraw").status_code == 200
    assert put(document, True).json()["safety_critical"] is True


def test_ast07_search_results_do_not_change_shape(index_env, document):
    put(document, False)
    result = corpus.search("žņaugs").json()["results"][0]
    assert "safety_critical" not in result
