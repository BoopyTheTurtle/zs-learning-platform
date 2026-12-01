"""DOC-01, DOC-04, NFR-01 (#254): an upload returns at once and a worker processes it in stages.

The upload stores the file and answers 202 with the version in `uploaded`. Four stages (scan,
extract, render, index) follow, each with a status and an error. The version publishes when the
last one succeeds. A retry resumes at the failed stage; a withdrawn upload stops; a job whose
worker is gone returns to the queue or fails, and is never stuck.
"""

import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import ingest_jobs
from app.ingest_jobs import get_kick
from app.ingestion.pipeline import IngestError
from app.main import app
from tests import files
from tests.conftest import make_token, processor_for_overrides
from tests.corpus import BLEEDING, DUTY

TXT = files.make_txt(BLEEDING)


def as_user(*roles, sub="instr1", clearance="restricted", groups=()) -> TestClient:
    token = make_token(sub, *roles, clearance=clearance, groups=list(groups))
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def uploader(index_env):
    return as_user("instructor")


@pytest.fixture
def owner(index_env):
    return as_user("content_owner", sub="owner1")


@pytest.fixture
def waiting(index_env):
    """The worker has not looked yet: an upload only queues its job. The kicks it gets go in a
    list."""
    kicks = []
    app.dependency_overrides[get_kick] = lambda: kicks.append
    return kicks


def upload(client, data=TXT, name="a.txt", title="Dokuments", classification="public", **form):
    return client.post(
        "/v1/documents",
        data={"classification": classification, "title": title, **form},
        files={"file": (name, data)},
    )


def add_version(client, document_id, data, name="b.txt"):
    return client.post(
        f"/v1/documents/{document_id}/versions",
        data={"classification": "public"},
        files={"file": (name, data)},
    )


def read(client, version_id) -> dict:
    response = client.get(f"/v1/versions/{version_id}")
    assert response.status_code == 200, response.text
    return response.json()


def stages(version: dict) -> dict:
    return {s["stage"]: s for s in version["ingestion"]["stages"]}


def chunks_of(env, version_id) -> int:
    with env.engine.connect() as conn:
        return conn.execute(
            text("SELECT count(*) FROM chunks WHERE version_id = :v"), {"v": version_id}
        ).scalar_one()


def run_all(env) -> int:
    return processor_for_overrides().drain()


def search(query="žņaugu uzliek brūces") -> list:
    return (
        as_user("learner", sub="learner1")
        .post("/v1/search", json={"query": query})
        .json()["results"]
    )


# --- the upload returns before extraction starts ---


def test_nfr01_the_upload_returns_before_the_scan_and_the_extraction_start(
    uploader, index_env, waiting, monkeypatch
):
    started = []
    monkeypatch.setattr(ingest_jobs, "scan_file", lambda *a, **k: started.append("scan"))
    monkeypatch.setattr(ingest_jobs, "extract_checked", lambda *a, **k: started.append("extract"))
    response = upload(uploader)
    assert response.status_code == 202, response.text
    version = response.json()["version"]
    assert version["status"] == "uploaded"
    assert version["chunk_count"] == 0
    assert version["ingestion"]["state"] == "queued"
    assert [s["status"] for s in version["ingestion"]["stages"]] == ["pending"] * 4
    assert [s["stage"] for s in version["ingestion"]["stages"]] == [
        "scan",
        "extract",
        "render",
        "index",
    ]
    assert started == [] and index_env.gateway.embed_calls == []
    assert waiting == [uuid.UUID(version["id"])]  # the worker was woken, nothing more


def test_doc01_the_stages_run_in_order_and_the_version_publishes_with_the_last(
    uploader, index_env, waiting
):
    version = upload(uploader).json()["version"]
    assert search() == []  # stored, not published: nobody finds it
    assert run_all(index_env) == 1
    done = read(uploader, version["id"])
    assert done["status"] == "published" and done["chunk_count"] > 0
    assert done["ingestion"]["state"] == "done" and done["ingestion"]["retryable"] is False
    assert [s["status"] for s in done["ingestion"]["stages"]] == ["done"] * 4
    assert all(s["error"] is None and s["finished_at"] for s in done["ingestion"]["stages"])
    assert done["scanner"] and done["language"] != "und"
    assert search() != []
    assert index_env.sink.actions().count("version.upload") == 1


def test_doc04_the_classification_set_at_upload_holds_through_the_stages(
    uploader, index_env, waiting
):
    document = upload(uploader, classification="restricted").json()["document"]
    run_all(index_env)
    with index_env.engine.connect() as conn:
        levels = conn.execute(text("SELECT DISTINCT classification FROM chunks")).scalars().all()
    assert document["classification"] == "restricted" and levels == ["restricted"]
    assert index_env.gateway.embed_calls[-1][1] == "restricted"


# --- a failed stage keeps its error; nothing publishes; a retry resumes there ---


def test_doc01_a_failed_stage_says_why_and_nothing_publishes_before_the_last(
    uploader, index_env, waiting
):
    index_env.gateway.fail_embeddings = RuntimeError("down")
    from app.gateway import GatewayError

    index_env.gateway.fail_embeddings = GatewayError("down")
    version = upload(uploader).json()["version"]
    run_all(index_env)
    failed = read(uploader, version["id"])
    assert failed["status"] == "processed"  # scanned, extracted, and drawn; not indexed
    assert failed["ingestion"]["state"] == "failed" and failed["ingestion"]["retryable"] is True
    by = stages(failed)
    assert [by[n]["status"] for n in ("scan", "extract", "render")] == ["done"] * 3
    assert by["index"]["status"] == "failed"
    assert by["index"]["error"]["code"] == "embedding_unavailable"
    assert by["index"]["error"]["message"]
    assert chunks_of(index_env, version["id"]) == 0 and search() == []
    assert index_env.sink.actions().count("version.upload") == 0


def test_doc01_a_retry_resumes_at_the_failed_stage_and_publishes(
    uploader, index_env, waiting, monkeypatch
):
    from app.gateway import GatewayError

    scans = []
    real = ingest_jobs.scan_file
    monkeypatch.setattr(ingest_jobs, "scan_file", lambda *a, **k: scans.append(1) or real(*a, **k))
    index_env.gateway.fail_embeddings = GatewayError("down")
    version = upload(uploader).json()["version"]
    run_all(index_env)
    assert read(uploader, version["id"])["ingestion"]["state"] == "failed"
    index_env.gateway.fail_embeddings = None

    response = uploader.post(f"/v1/versions/{version['id']}/ingestion/retry")
    assert response.status_code == 202, response.text
    queued = response.json()
    assert queued["ingestion"]["state"] == "queued"
    assert [s["status"] for s in queued["ingestion"]["stages"]] == [
        "done",
        "done",
        "done",
        "pending",
    ]
    assert queued["ingestion"]["stages"][3]["error"] is None
    run_all(index_env)
    done = read(uploader, version["id"])
    assert done["status"] == "published" and done["ingestion"]["state"] == "done"
    assert len(scans) == 1  # the scan did not run again


def test_doc01_a_retry_of_a_render_failure_runs_extract_again_only_for_the_index_stage(
    uploader, index_env, waiting, monkeypatch
):
    """A stage that resumes needs what the earlier ones made: the extraction is repeated in
    memory, the stage is not marked again."""
    from app.gateway import GatewayError

    extractions = []
    real = ingest_jobs.extract_checked
    monkeypatch.setattr(
        ingest_jobs, "extract_checked", lambda *a, **k: extractions.append(1) or real(*a, **k)
    )
    index_env.gateway.fail_embeddings = GatewayError("down")
    version = upload(uploader).json()["version"]
    run_all(index_env)
    assert len(extractions) == 1  # extract, render, and index shared one extraction
    index_env.gateway.fail_embeddings = None
    uploader.post(f"/v1/versions/{version['id']}/ingestion/retry")
    run_all(index_env)
    assert len(extractions) == 2
    assert read(uploader, version["id"])["status"] == "published"


def test_doc01_a_malware_verdict_fails_the_scan_deletes_the_file_and_offers_no_retry(
    uploader, index_env, waiting, monkeypatch
):
    # The file is not the EICAR string itself: a virus scanner on a developer's machine deletes
    # that from disk. The scanner's verdict is what the stage reacts to.
    def flagged(*args, **kwargs):
        raise IngestError(422, "malware_detected", "The malware scanner flagged this file.")

    monkeypatch.setattr(ingest_jobs, "scan_file", flagged)
    version = upload(uploader).json()["version"]
    run_all(index_env)
    failed = read(uploader, version["id"])
    by = stages(failed)
    assert by["scan"]["status"] == "failed" and by["scan"]["error"]["code"] == "malware_detected"
    assert [by[n]["status"] for n in ("extract", "render", "index")] == ["pending"] * 3
    assert failed["ingestion"] == {**failed["ingestion"], "state": "failed", "retryable": False}
    assert failed["status"] == "uploaded" and chunks_of(index_env, version["id"]) == 0
    stored = [p for p in index_env.blob_dir.rglob("*") if p.is_file()]
    assert stored == []  # the stored file went at once
    response = uploader.post(f"/v1/versions/{version['id']}/ingestion/retry")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "ingestion_not_retryable"


def test_doc01_a_file_with_no_text_fails_the_extract_stage_without_a_retry(
    uploader, index_env, waiting
):
    version = upload(uploader, b"   \n\n  ", "empty.txt").json()["version"]
    run_all(index_env)
    failed = read(uploader, version["id"])
    assert stages(failed)["scan"]["status"] == "done"
    assert stages(failed)["extract"]["error"]["code"] == "no_text"
    assert failed["ingestion"]["retryable"] is False


def test_doc01_a_retry_is_refused_unless_the_ingestion_failed(uploader, index_env, waiting):
    version = upload(uploader).json()["version"]
    run_all(index_env)
    response = uploader.post(f"/v1/versions/{version['id']}/ingestion/retry")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "ingestion_not_failed"


def test_doc01_only_the_uploader_or_a_curator_may_retry(uploader, index_env, waiting, owner):
    from app.gateway import GatewayError

    index_env.gateway.fail_embeddings = GatewayError("down")
    version = upload(uploader).json()["version"]
    run_all(index_env)
    index_env.gateway.fail_embeddings = None
    other = as_user("instructor", sub="instr2")
    assert other.post(f"/v1/versions/{version['id']}/ingestion/retry").status_code == 403
    assert (
        as_user("learner", sub="l1")
        .post(f"/v1/versions/{version['id']}/ingestion/retry")
        .status_code
        == 403
    )
    assert owner.post(f"/v1/versions/{version['id']}/ingestion/retry").status_code == 202


# --- a withdrawn upload stops ---


def test_doc01_a_withdrawn_upload_stops_and_publishes_nothing(uploader, index_env, waiting):
    version = upload(uploader).json()["version"]
    response = uploader.post(f"/v1/versions/{version['id']}/withdraw")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "withdrawn"
    assert response.json()["ingestion"]["state"] == "stopped"
    assert run_all(index_env) == 0  # nothing left to claim
    after = read(uploader, version["id"])
    assert after["status"] == "withdrawn" and after["ingestion"]["state"] == "stopped"
    assert chunks_of(index_env, version["id"]) == 0 and search() == []
    assert "version.upload" not in index_env.sink.actions()
    assert "version.withdraw" in index_env.sink.actions()


def test_doc01_a_withdrawal_during_the_last_stage_publishes_nothing(
    uploader, index_env, waiting, monkeypatch
):
    version = upload(uploader).json()["version"]
    real = index_env.gateway.embed
    withdrawn = []

    def embed_then_withdraw(texts, classification):
        result = real(texts, classification)
        if not withdrawn:  # the batches of one version come one after the other
            withdrawn.append(uploader.post(f"/v1/versions/{version['id']}/withdraw"))
            assert withdrawn[0].status_code == 200, withdrawn[0].text
        return result

    monkeypatch.setattr(index_env.gateway, "embed", embed_then_withdraw)
    run_all(index_env)
    after = read(uploader, version["id"])
    assert after["status"] == "withdrawn" and after["ingestion"]["state"] == "stopped"
    assert chunks_of(index_env, version["id"]) == 0 and search() == []
    assert "version.upload" not in index_env.sink.actions()


def test_doc01_a_published_version_still_withdraws_as_before(uploader, index_env, waiting):
    version = upload(uploader).json()["version"]
    run_all(index_env)
    response = uploader.post(f"/v1/versions/{version['id']}/withdraw")
    assert response.status_code == 200 and response.json()["status"] == "withdrawn"
    assert search() == []


# --- a new version replaces the old one only when its last stage succeeds ---


def test_doc05_the_current_version_stays_published_until_the_new_one_finishes(
    uploader, index_env, waiting
):
    first = upload(uploader).json()
    run_all(index_env)
    document_id = first["document"]["id"]
    second = add_version(uploader, document_id, files.make_txt(DUTY))
    assert second.status_code == 202, second.text
    assert second.json()["version"]["version_number"] == 2
    assert read(uploader, first["version"]["id"])["status"] == "published"
    assert search() != []
    run_all(index_env)
    assert read(uploader, first["version"]["id"])["status"] == "superseded"
    assert read(uploader, second.json()["version"]["id"])["status"] == "published"
    assert "version.supersede" in index_env.sink.actions()


def test_doc05_an_older_version_that_finishes_last_does_not_replace_the_newer_one(
    uploader, index_env, waiting
):
    first = upload(uploader).json()
    run_all(index_env)
    document_id = first["document"]["id"]
    v2 = add_version(uploader, document_id, files.make_txt(DUTY)).json()["version"]
    v3 = add_version(uploader, document_id, files.make_txt(BLEEDING[:3])).json()["version"]
    processor = processor_for_overrides()
    processor.run(uuid.UUID(v3["id"]))
    processor.run(uuid.UUID(v2["id"]))
    assert read(uploader, v3["id"])["status"] == "published"
    late = read(uploader, v2["id"])
    assert late["status"] == "superseded" and late["ingestion"]["state"] == "done"
    assert chunks_of(index_env, v2["id"]) == 0


def test_doc04_a_duplicate_file_is_refused_at_upload(uploader, index_env, waiting):
    document_id = upload(uploader).json()["document"]["id"]
    run_all(index_env)
    response = add_version(uploader, document_id, TXT)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "duplicate_version"


# --- who sees a version that is not published ---


def test_doc06_a_version_in_the_pipeline_shows_only_to_its_uploader_and_the_curators(
    uploader, index_env, waiting, owner
):
    version = upload(uploader).json()["version"]
    document_id = uploader.get("/v1/documents").json()[0]["id"]
    other = as_user("instructor", sub="instr2")
    assert other.get("/v1/documents").json() == []
    assert other.get(f"/v1/documents/{document_id}/versions").json() == []
    assert other.get(f"/v1/versions/{version['id']}").status_code == 403
    assert [d["id"] for d in owner.get("/v1/documents").json()] == [document_id]
    assert len(uploader.get(f"/v1/documents/{document_id}/versions").json()) == 1
    for path in ("pages", "pdf"):
        assert uploader.get(f"/v1/versions/{version['id']}/{path}").status_code == 404
    run_all(index_env)
    assert len(other.get("/v1/documents").json()) == 1


def test_doc01_the_deprecated_approve_leaves_a_version_in_the_pipeline_alone(
    uploader, index_env, waiting, owner
):
    version = upload(uploader).json()["version"]
    assert owner.post(f"/v1/versions/{version['id']}/approve").status_code == 409
    assert (
        owner.post(f"/v1/versions/{version['id']}/reject", json={"reason": "other"}).status_code
        == 409
    )


# --- the worker survives a restart, or marks the job failed ---


def set_running(env, version_id, *, attempts, minutes_ago):
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE version_ingestion SET state = 'running', attempts = :a,"
                " locked_at = now() - make_interval(mins => :m) WHERE version_id = :v"
            ),
            {"a": attempts, "m": minutes_ago, "v": version_id},
        )


def test_nfr01_a_job_whose_worker_died_goes_back_to_the_queue_and_finishes(
    uploader, index_env, waiting
):
    version = upload(uploader).json()["version"]
    set_running(index_env, version["id"], attempts=1, minutes_ago=120)
    with index_env.engine.begin() as conn:  # it had got through the scan
        conn.execute(
            text(
                "UPDATE version_ingestion SET stages = jsonb_set(jsonb_set(stages, '{0,status}',"
                " '\"done\"'), '{1,status}', '\"running\"') WHERE version_id = :v"
            ),
            {"v": version["id"]},
        )
    assert run_all(index_env) == 1
    done = read(uploader, version["id"])
    assert done["status"] == "published" and done["ingestion"]["state"] == "done"


def test_nfr01_a_job_that_is_still_inside_its_lease_is_left_alone(uploader, index_env, waiting):
    version = upload(uploader).json()["version"]
    set_running(index_env, version["id"], attempts=1, minutes_ago=1)
    assert run_all(index_env) == 0
    assert read(uploader, version["id"])["ingestion"]["state"] == "running"


def test_nfr01_a_job_that_lost_its_worker_too_often_is_marked_failed_with_a_retry(
    uploader, index_env, waiting
):
    version = upload(uploader).json()["version"]
    set_running(
        index_env, version["id"], attempts=index_env.settings.ingest_max_attempts, minutes_ago=120
    )
    assert run_all(index_env) == 0
    failed = read(uploader, version["id"])
    assert failed["ingestion"]["state"] == "failed" and failed["ingestion"]["retryable"] is True
    codes = [s["error"]["code"] for s in failed["ingestion"]["stages"] if s["error"]]
    assert codes == ["worker_interrupted"]
    assert uploader.post(f"/v1/versions/{version['id']}/ingestion/retry").status_code == 202
    run_all(index_env)
    assert read(uploader, version["id"])["status"] == "published"


def test_nfr01_an_unexpected_error_fails_the_job_instead_of_leaving_it_running(
    uploader, index_env, waiting, monkeypatch
):
    def boom(*args, **kwargs):
        raise ZeroDivisionError

    monkeypatch.setattr(ingest_jobs, "extract_checked", boom)
    version = upload(uploader).json()["version"]
    run_all(index_env)
    failed = read(uploader, version["id"])
    assert failed["ingestion"]["state"] == "failed" and failed["ingestion"]["retryable"] is True
    assert stages(failed)["extract"]["error"]["code"] == "internal_error"


def test_nfr01_a_missing_original_fails_the_job_with_a_retry(uploader, index_env, waiting):
    version = upload(uploader).json()["version"]
    for path in index_env.blob_dir.rglob("*"):
        if path.is_file():
            path.unlink()
    run_all(index_env)
    failed = read(uploader, version["id"])
    assert failed["ingestion"]["state"] == "failed"
    assert stages(failed)["scan"]["error"]["code"] == "storage_unavailable"


def test_nfr01_the_worker_thread_picks_up_an_upload_and_finishes_it(uploader, index_env):
    """The loop itself: an upload wakes the thread, which runs the job without any other call."""
    app.dependency_overrides[get_kick] = lambda: ingest_jobs.kick
    worker = ingest_jobs.Worker(processor_for_overrides())
    worker.start()
    try:
        version = upload(uploader).json()["version"]
        deadline = time.monotonic() + 60
        state = "queued"
        while state not in ("done", "failed") and time.monotonic() < deadline:
            time.sleep(0.2)
            state = read(uploader, version["id"])["ingestion"]["state"]
    finally:
        worker.stop()
        worker.join(timeout=10)
    assert state == "done"
    assert not worker.is_alive()
    assert threading.active_count() >= 1


def test_nfr01_the_two_claims_of_one_job_never_run_it_twice(uploader, index_env, waiting):
    upload(uploader)
    first = ingest_jobs.claim(index_env.engine, index_env.settings)
    second = ingest_jobs.claim(index_env.engine, index_env.settings)
    assert first is not None and second is None
