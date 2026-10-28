"""DOC-07, DOC-08, AST-06, SEC-25, PRN-07: revoking a version removes it from the index in the
same transaction as the status change, and the next search cannot return it."""

import pytest
from sqlalchemy import text

from app import repo
from tests import corpus
from tests.corpus import BLEEDING, DUTY, approve, as_user, search, texts, upload


def revoke(version_id, client=None):
    return (client or corpus.owner()).post(f"/v1/versions/{version_id}/revoke")


def count(env, sql: str) -> int:
    with env.engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


def test_doc08_after_revoke_search_never_returns_the_version(index_env):
    corpus.upload_and_approve(DUTY, "internal", "Iekšējs")
    _, version_id = corpus.upload_and_approve(BLEEDING, "public", "Atklāts")
    assert texts(search("žņaugs"))

    response = revoke(version_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["revoked_by"]) == ("revoked", "owner1")
    assert body["revoked_at"]

    for query in ("žņaugs", "žņaugu uzliek virs brūces", "spiedošais pārsējs"):
        titles = {r["document_title"] for r in search(query, top_k=20).json()["results"]}
        assert "Atklāts" not in titles
    # The other document stays searchable.
    assert any("Sardzes" in t for t in texts(search("sardzes maiņa")))


def test_doc08_revoke_deletes_chunks_and_embeddings_with_the_status_change(index_env):
    _, version_id = corpus.upload_and_approve(BLEEDING)
    assert count(index_env, "SELECT count(*) FROM chunk_embeddings") >= 2
    revoke(version_id)
    assert count(index_env, "SELECT count(*) FROM chunks") == 0
    assert count(index_env, "SELECT count(*) FROM chunk_embeddings") == 0
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='revoked'") == 1


def test_doc08_revoke_is_atomic_when_the_status_change_fails(index_env, monkeypatch):
    _, version_id = corpus.upload_and_approve(BLEEDING)
    before = count(index_env, "SELECT count(*) FROM chunks")

    def boom(*args, **kwargs):
        raise RuntimeError("database went away mid-transaction")

    monkeypatch.setattr(repo, "set_status", boom)
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app, raise_server_exceptions=False, headers=dict(corpus.owner().headers))
    assert client.post(f"/v1/versions/{version_id}/revoke").status_code == 500
    # Chunks, embeddings, and status are all as they were.
    assert count(index_env, "SELECT count(*) FROM chunks") == before
    assert count(index_env, "SELECT count(*) FROM chunk_embeddings") == before
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='approved'") == 1
    assert texts(search("žņaugs"))


def test_doc08_the_audit_event_names_actor_action_target_and_time(index_env):
    document_id, version_id = corpus.upload_and_approve(BLEEDING)
    revoke(version_id, as_user("admin", sub="admin1"))
    event = index_env.sink.events[-1]
    assert event.action == "version.revoke"
    assert (event.actor, event.target) == ("admin1", version_id)
    assert event.occurred_at is not None
    assert event.detail["document_id"] == document_id
    assert event.detail["chunks_removed"] >= 2


@pytest.mark.parametrize(
    "client",
    [
        as_user("ai_service", sub="service:ai"),
        as_user("content_owner", "admin", sub="service:ai"),
        as_user("learner"),
        as_user("instructor"),
    ],
)
def test_prn07_only_a_human_curator_can_revoke(index_env, client):
    _, version_id = corpus.upload_and_approve(BLEEDING)
    assert revoke(version_id, client).status_code == 403
    assert texts(search("žņaugs"))
    assert index_env.sink.actions() == ["version.approve"]


def test_doc08_only_an_approved_version_can_be_revoked(index_env):
    in_review = upload(BLEEDING)["version"]["id"]
    response = revoke(in_review)
    assert (response.status_code, response.json()["detail"]["code"]) == (
        409,
        "version_not_approved",
    )
    approve(in_review)
    assert revoke(in_review).status_code == 200
    assert revoke(in_review).status_code == 409
    assert revoke(corpus.new_id()).status_code == 404
    assert revoke("nope").status_code == 404


def test_doc08_a_superseded_version_cannot_be_revoked_and_stays_out_of_the_index(index_env):
    document_id, first = corpus.upload_and_approve(BLEEDING)
    second = upload([*BLEEDING, ("p", "Vēl viens teikums.")], document_id=document_id)
    approve(second["version"]["id"])
    assert revoke(first).status_code == 409
    found = search("pārsēju", top_k=20).json()["results"]
    assert {r["version_id"] for r in found} == {second["version"]["id"]}


def test_doc08_revoking_the_current_version_does_not_bring_back_the_old_one(index_env):
    document_id, first = corpus.upload_and_approve(BLEEDING)
    second = upload([*BLEEDING, ("p", "Vēl viens teikums.")], document_id=document_id)["version"]
    approve(second["id"])
    revoke(second["id"])
    assert texts(search("žņaugs", top_k=20)) == []
    with index_env.engine.connect() as conn:
        statuses = dict(conn.execute(text("SELECT id::text, status FROM document_versions")).all())
    assert statuses == {first: "superseded", second["id"]: "revoked"}


def test_doc08_a_reader_below_the_curators_clearance_cannot_revoke_a_hidden_document(index_env):
    _, version_id = corpus.upload_and_approve(DUTY, "internal")
    response = revoke(version_id, as_user("content_owner", clearance="public"))
    assert response.status_code == 404
    assert texts(search("sardzes", clearance="internal"))
