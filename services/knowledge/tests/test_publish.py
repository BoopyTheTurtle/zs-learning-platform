"""DOC-07, DOC-08, DOC-04, SEC-19, ADR-0016: upload is approval. A version that passes the scan and
extraction is published and searchable at once; withdraw removes it at once; both write audit
events that name the actor."""

import pytest
from sqlalchemy import text

from app.gateway import GatewayError, GatewayPolicyError
from tests import corpus, files
from tests.corpus import BLEEDING, DUTY, as_user, leave_in_review, search, texts, upload


def count(env, sql: str) -> int:
    with env.engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


def failed_stage(response) -> tuple[str, str]:
    """The upload is answered at once (#254); its ingestion failed at this stage with this code."""
    assert response.status_code == 202, response.text
    ingestion = response.json()["version"]["ingestion"]
    assert ingestion["state"] == "failed", ingestion
    stage = next(s for s in ingestion["stages"] if s["status"] == "failed")
    return stage["stage"], stage["error"]["code"]


def nothing_published(env) -> None:
    for table in ("chunks", "active_embeddings"):
        assert count(env, f"SELECT count(*) FROM {table}") == 0
    assert count(env, "SELECT count(*) FROM document_versions WHERE status = 'published'") == 0
    assert env.sink.events == []


def flag_malware(monkeypatch) -> None:
    """The scanner's verdict, without the EICAR string on disk: a virus scanner on a developer's
    machine deletes that file."""
    from app import ingest_jobs
    from app.ingestion.pipeline import IngestError

    def flagged(*args, **kwargs):
        raise IngestError(422, "malware_detected", "The malware scanner flagged this file.")

    monkeypatch.setattr(ingest_jobs, "scan_file", flagged)


def raw_upload(client, data, name="a.txt", **form):
    form = {"title": "Dokuments", **form}
    return client.post("/v1/documents", data=form, files={"file": (name, data)})


def withdraw(version_id, client=None):
    return (client or corpus.owner()).post(f"/v1/versions/{version_id}/withdraw")


# --- DOC-07: upload publishes ---


@pytest.mark.parametrize("role", ["instructor", "content_owner", "admin"])
def test_doc07_an_upload_is_searchable_without_a_second_step(index_env, role):
    client = as_user(role, sub="uploader1")
    response = raw_upload(client, files.make_txt(BLEEDING), classification="public")
    assert response.status_code == 202, response.text
    version = response.json()["version"]
    assert (version["status"], version["published_by"]) == ("published", "uploader1")
    assert version["published_at"]
    assert any("Žņaugu uzliek" in t for t in texts(search("žņaugs")))
    chunks = count(index_env, "SELECT count(*) FROM chunks")
    assert count(index_env, "SELECT count(*) FROM active_embeddings") == chunks > 0


@pytest.mark.parametrize("role", ["learner", "ai_service"])
def test_doc07_a_learner_cannot_upload(index_env, role):
    response = raw_upload(as_user(role), files.make_txt(BLEEDING), classification="public")
    assert response.status_code == 403
    assert count(index_env, "SELECT count(*) FROM document_versions") == 0
    assert index_env.gateway.embed_calls == []


def test_doc04_an_upload_without_a_classification_is_internal_for_search_too(index_env):
    response = raw_upload(as_user("instructor"), files.make_txt(DUTY))
    assert response.status_code == 202, response.text
    assert response.json()["document"]["classification"] == "internal"
    assert index_env.gateway.embed_calls[0][1] == "internal"
    assert texts(search("sardzes maiņa", clearance="public")) == []
    assert texts(search("sardzes maiņa", clearance="internal"))


def test_doc04_an_uploader_below_the_default_must_name_a_level_they_hold(index_env):
    low = as_user("instructor", clearance="public")
    response = raw_upload(low, files.make_txt(DUTY))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "classification_above_clearance"
    assert raw_upload(low, files.make_txt(DUTY), classification="public").status_code == 202


def test_doc07_a_scan_failure_never_publishes(index_env, monkeypatch):
    flag_malware(monkeypatch)
    response = raw_upload(as_user("instructor"), files.make_txt(DUTY), classification="public")
    assert failed_stage(response) == ("scan", "malware_detected")
    assert index_env.gateway.embed_calls == []
    nothing_published(index_env)


def test_doc07_an_extraction_failure_never_publishes(index_env):
    response = raw_upload(
        as_user("instructor"), b"%PDF-1.4 not a pdf at all", "a.pdf", classification="public"
    )
    assert failed_stage(response) == ("extract", "extraction_failed")
    assert index_env.gateway.embed_calls == []
    nothing_published(index_env)


def test_doc07_a_stuck_extraction_never_publishes(index_env, stuck_worker):
    response = raw_upload(as_user("instructor"), files.make_txt(DUTY), classification="public")
    assert failed_stage(response) == ("extract", "extraction_timeout")
    nothing_published(index_env)


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (GatewayError("down"), "index", "embedding_unavailable"),
        (GatewayPolicyError("no"), "index", "embedding_policy_refused"),
    ],
)
def test_doc07_an_embedding_failure_publishes_nothing(index_env, failure, status, code):
    index_env.gateway.fail_embeddings = failure
    response = raw_upload(as_user("instructor"), files.make_txt(DUTY), classification="public")
    assert failed_stage(response) == (status, code)
    nothing_published(index_env)


def test_doc07_a_failed_new_version_leaves_the_previous_one_published(index_env):
    document_id, version_id = corpus.upload_and_approve(DUTY, "public", "Dienests")
    index_env.gateway.fail_embeddings = GatewayError("down")
    client = as_user("instructor", sub="instr1")
    failed = client.post(
        f"/v1/documents/{document_id}/versions",
        files={"file": ("a.txt", files.make_txt(BLEEDING))},
    )
    assert failed_stage(failed) == ("index", "embedding_unavailable")
    published = count(index_env, "SELECT count(*) FROM document_versions WHERE status='published'")
    assert (published, version_id) == (1, version_id)
    assert texts(search("sardzes maiņa"))


# --- DOC-08: a new version supersedes the old one ---


def test_doc08_a_new_version_replaces_the_published_one_in_the_index(index_env):
    first = upload(DUTY, "public", "Dienests")
    second = upload(BLEEDING, "public", document_id=first["document"]["id"])
    assert [first["version"]["status"], second["version"]["status"]] == ["published"] * 2
    assert second["version"]["version_number"] == 2

    assert not any("Sardzes" in t for t in texts(search("sardzes maiņa")))
    assert any("Žņaugu uzliek" in t for t in texts(search("žņaugs")))
    with index_env.engine.connect() as conn:
        rows = conn.execute(
            text("SELECT version_number, status FROM document_versions ORDER BY version_number")
        ).all()
        old_chunks = conn.execute(
            text("SELECT count(*) FROM chunks WHERE version_id = :v"),
            {"v": first["version"]["id"]},
        ).scalar_one()
    assert [tuple(r) for r in rows] == [(1, "superseded"), (2, "published")]
    assert old_chunks == 0
    assert index_env.sink.actions() == ["version.upload", "version.upload", "version.supersede"]
    superseded = index_env.sink.events[2]
    assert superseded.target == first["version"]["id"]
    assert superseded.detail["superseded_by"] == second["version"]["id"]


# --- SEC-19: every upload and withdrawal is audited with its actor ---


def test_sec19_an_upload_writes_an_audit_event_with_the_actor(index_env):
    client = as_user("instructor", sub="instr7")
    response = raw_upload(client, files.make_txt(DUTY), classification="internal")
    version = response.json()["version"]
    [event] = index_env.sink.events
    assert (event.action, event.actor, event.target) == ("version.upload", "instr7", version["id"])
    assert event.detail["document_id"] == response.json()["document"]["id"]
    assert event.detail["classification"] == "internal"
    assert event.detail["version_number"] == 1


def test_sec19_a_withdrawal_writes_an_audit_event_with_the_actor(index_env):
    _, version_id = corpus.upload_and_approve(BLEEDING)
    index_env.sink.events.clear()
    assert withdraw(version_id).status_code == 200
    [event] = index_env.sink.events
    assert (event.action, event.actor, event.target) == ("version.withdraw", "owner1", version_id)
    assert event.detail["chunks_removed"] >= 2
    assert event.detail["classification"] == "public"


def test_sec19_a_failed_withdrawal_writes_no_event(index_env):
    _, version_id = corpus.upload_and_approve(BLEEDING)
    index_env.sink.events.clear()
    assert withdraw(corpus.new_id()).status_code == 404
    assert withdraw(version_id, as_user("learner")).status_code == 403
    assert index_env.sink.events == []


# --- DOC-08 / AST-06: withdraw ---


def test_doc08_withdraw_removes_chunks_and_embeddings_from_search_at_once(index_env):
    corpus.upload_and_approve(DUTY, "public", "Dienests")
    _, version_id = corpus.upload_and_approve(BLEEDING, "public", "Atklāts")
    assert texts(search("žņaugs"))

    response = withdraw(version_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["withdrawn_by"]) == ("withdrawn", "owner1")
    assert body["withdrawn_at"]

    for query in ("žņaugs", "žņaugu uzliek virs brūces", "spiedošais pārsējs"):
        titles = {r["document_title"] for r in search(query, top_k=20).json()["results"]}
        assert "Atklāts" not in titles
    assert any("Sardzes" in t for t in texts(search("sardzes maiņa")))
    sql = "SELECT count(*) FROM chunks WHERE version_id = '" + version_id + "'"
    assert count(index_env, sql) == 0
    assert (
        count(
            index_env,
            "SELECT count(*) FROM active_embeddings e JOIN chunks c "
            "ON c.id = e.chunk_id WHERE c.version_id = '" + version_id + "'",
        )
        == 0
    )


@pytest.mark.parametrize(
    "client",
    [
        as_user("content_owner", sub="someone"),
        as_user("admin", sub="someone"),
        as_user("instructor", sub="instr1"),  # the uploader of upload() in corpus
    ],
)
def test_doc08_a_curator_or_the_uploader_may_withdraw(index_env, client):
    version_id = upload(BLEEDING)["version"]["id"]
    response = withdraw(version_id, client)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "withdrawn"
    assert texts(search("žņaugs")) == []


@pytest.mark.parametrize(
    "client",
    [
        as_user("instructor", sub="instr2"),  # another instructor
        as_user("learner"),
        as_user("ai_service", sub="service:ai"),
        as_user("content_owner", "admin", sub="service:ai"),  # a service never writes
    ],
)
def test_doc08_nobody_else_may_withdraw(index_env, client):
    version_id = upload(BLEEDING)["version"]["id"]
    assert withdraw(version_id, client).status_code == 403
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='published'") == 1
    assert texts(search("žņaugs"))


def test_doc08_withdraw_needs_a_published_version(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    assert withdraw(version_id).status_code == 200
    again = withdraw(version_id)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "version_not_published"


def test_doc08_a_superseded_version_stays_superseded(index_env):
    first = upload(DUTY, "public", "Dienests")
    upload(BLEEDING, "public", document_id=first["document"]["id"])
    response = withdraw(first["version"]["id"])
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "version_not_published"
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='superseded'") == 1


def test_doc08_withdraw_of_an_unknown_version_is_404(index_env):
    assert withdraw(corpus.new_id()).status_code == 404
    assert withdraw("not-a-uuid").status_code == 404


def test_doc08_an_uploader_below_the_documents_clearance_cannot_find_it(index_env):
    version_id = upload(DUTY, "restricted")["version"]["id"]
    low = as_user("instructor", clearance="internal", sub="instr1")
    assert withdraw(version_id, low).status_code == 404


# --- SEC-19: the uploader reads the extraction of their own version ---


def test_sec19_the_uploader_reads_their_own_version_and_no_one_elses(index_env):
    version_id = upload(DUTY)["version"]["id"]
    own = as_user("instructor", sub="instr1")
    other = as_user("instructor", sub="instr2")
    for path in ("", "/chunks", "/original"):
        assert own.get(f"/v1/versions/{version_id}{path}").status_code == 200
    # Another instructor reads the detail and the text of a published version they reach, so a
    # course owner drafts from it (#341); the original stays with the uploader.
    assert other.get(f"/v1/versions/{version_id}").status_code == 200
    assert other.get(f"/v1/versions/{version_id}/chunks").status_code == 200
    assert other.get(f"/v1/versions/{version_id}/original").status_code == 403
    assert corpus.owner().get(f"/v1/versions/{version_id}").status_code == 200
    withdraw(version_id)
    for path in ("", "/chunks", "/original"):
        assert other.get(f"/v1/versions/{version_id}{path}").status_code == 403


def test_sec19_a_published_version_can_be_reclassified_and_a_withdrawn_one_cannot(index_env):
    version_id = upload(DUTY, "public")["version"]["id"]
    ok = corpus.owner().put(
        f"/v1/versions/{version_id}/classification", json={"classification": "internal"}
    )
    assert ok.status_code == 200, ok.text
    assert texts(search("sardzes maiņa", clearance="public")) == []
    withdraw(version_id)
    refused = corpus.owner().put(
        f"/v1/versions/{version_id}/classification", json={"classification": "public"}
    )
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "version_not_published"


# --- the deprecated calls, kept as thin wrappers ---


def test_doc07_approve_of_a_published_version_returns_it_unchanged(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    index_env.sink.events.clear()
    calls = len(index_env.gateway.embed_calls)
    response = corpus.approve(version_id)
    assert response.status_code == 200
    assert response.json()["status"] == "published"
    assert response.json()["id"] == version_id
    assert index_env.sink.events == []
    assert len(index_env.gateway.embed_calls) == calls


def test_doc07_approve_of_a_withdrawn_version_conflicts(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    withdraw(version_id)
    response = corpus.approve(version_id)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "version_not_in_review"


def test_doc07_approve_publishes_a_version_left_in_review_and_supersedes_the_old_one(index_env):
    first = upload(DUTY, "public", "Dienests")
    second = upload(BLEEDING, "public", document_id=first["document"]["id"])
    leave_in_review(index_env, second["version"]["id"])
    with index_env.engine.begin() as conn:  # the first version is current again
        conn.execute(
            text("UPDATE document_versions SET status = 'published' WHERE id = :v"),
            {"v": first["version"]["id"]},
        )
    assert texts(search("žņaugs")) == []

    response = corpus.approve(second["version"]["id"])
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "published"
    assert any("Žņaugu uzliek" in t for t in texts(search("žņaugs")))
    with index_env.engine.connect() as conn:
        statuses = (
            conn.execute(text("SELECT status FROM document_versions ORDER BY version_number"))
            .scalars()
            .all()
        )
    assert statuses == ["superseded", "published"]
    assert index_env.sink.actions()[-2:] == ["version.upload", "version.supersede"]
    lifecycle = [e for e in index_env.sink.events if e.action != "search.query"]
    assert lifecycle[-2].detail["via"] == "approve"


def test_doc08_revoke_is_withdraw_for_curators_only(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    uploader = as_user("instructor", sub="instr1")
    assert uploader.post(f"/v1/versions/{version_id}/revoke").status_code == 403
    response = corpus.owner().post(f"/v1/versions/{version_id}/revoke")
    assert response.status_code == 200
    assert response.json()["status"] == "withdrawn"
    assert index_env.sink.actions()[-1] == "version.withdraw"
    assert texts(search("žņaugs")) == []


def test_doc08_reject_withdraws_a_version_left_in_review_and_conflicts_otherwise(index_env):
    published = upload(DUTY, "public", "Dienests")["version"]["id"]
    refused = corpus.owner().post(f"/v1/versions/{published}/reject", json={"reason": "other"})
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "version_not_in_review"

    waiting = upload(BLEEDING, "public", "Asiņošana")["version"]["id"]
    leave_in_review(index_env, waiting)
    response = corpus.owner().post(f"/v1/versions/{waiting}/reject", json={"reason": "duplicate"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["status"], body["reject_reason"]) == ("withdrawn", "duplicate")
    assert body["rejected_by"] == "owner1"
