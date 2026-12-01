"""DOC-01, DOC-02, DOC-04, DOC-05, DOC-07, SEC-01: upload a document, publish it, list versions."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from tests import files
from tests.conftest import make_token

TXT = files.make_txt()


def upload(client, data=TXT, name="kurss.txt", **fields):
    form = {"classification": "internal", "title": "Pirmās palīdzības pamati", **fields}
    form = {k: v for k, v in form.items() if v is not None}
    return client.post("/v1/documents", data=form, files={"file": (name, data)})


def add_version(client, document_id, data, name="kurss.txt", **fields):
    form = {"classification": "internal", **fields}
    form = {k: v for k, v in form.items() if v is not None}
    return client.post(
        f"/v1/documents/{document_id}/versions", data=form, files={"file": (name, data)}
    )


def count(env, table: str) -> int:
    with env.engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def blobs(env) -> list:
    return [p for p in env.blob_dir.rglob("*") if p.is_file()] if env.blob_dir.exists() else []


def as_user(*roles, clearance="restricted", sub="u1"):
    token = make_token(sub, *roles, clearance=clearance)
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


@pytest.fixture
def instructor(upload_env):
    return as_user("instr1", "instructor")


# --- the four acceptance criteria ---


def test_doc04_upload_without_a_classification_is_internal(instructor, upload_env):
    for index, value in enumerate((None, "", "   ")):
        response = upload(instructor, TXT + b"\n" * index, classification=value)
        assert response.status_code == 202, response.text
        assert response.json()["document"]["classification"] == "internal"
    with upload_env.engine.connect() as conn:
        levels = conn.execute(text("SELECT DISTINCT classification FROM chunks")).scalars().all()
    assert levels == ["internal"]


@pytest.mark.parametrize("fmt", ["pdf", "docx", "html", "txt"])
def test_doc01_each_format_is_published_with_chunks_carrying_their_metadata(
    instructor, upload_env, fmt
):
    data, name = {
        "pdf": (
            files.make_pdf(
                [[files.LV_TITLE, files.LV_PARAGRAPHS[0][:60], files.LV_PARAGRAPHS[0][60:]]]
            ),
            "kurss.pdf",
        ),
        "docx": (files.make_docx(), "kurss.docx"),
        "html": (files.make_html(), "kurss.html"),
        "txt": (TXT, "kurss.txt"),
    }[fmt]
    response = upload(instructor, data, name, classification="restricted")
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["version"]["status"] == "published"
    assert body["version"]["published_by"] == "u1"
    assert body["version"]["version_number"] == 1
    assert body["version"]["format"] == fmt
    assert body["document"]["classification"] == "restricted"
    with upload_env.engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT document_id, version_id, language, classification, source_sha256,"
                " page_start, section_index, text FROM chunks"
            )
        ).all()
    assert len(rows) == body["version"]["chunk_count"] > 0
    for row in rows:
        assert str(row.document_id) == body["document"]["id"]
        assert str(row.version_id) == body["version"]["id"]
        assert row.language == "lv"
        assert row.classification == "restricted"
        assert row.source_sha256 == body["version"]["sha256"]
        assert row.section_index >= 1
        assert fmt != "pdf" or row.page_start == 1
    assert "asiņošanu" in " ".join(row.text for row in rows)


def failed_stage(response) -> tuple[str, str]:
    """The upload is answered at once (#254); its ingestion failed at this stage with this code."""
    assert response.status_code == 202, response.text
    ingestion = response.json()["version"]["ingestion"]
    assert ingestion["state"] == "failed", ingestion
    stage = next(s for s in ingestion["stages"] if s["status"] == "failed")
    return stage["stage"], stage["error"]["code"]


def test_doc02_a_file_the_scanner_flags_publishes_nothing_and_its_file_is_deleted(
    instructor, upload_env, monkeypatch
):
    from app import ingest_jobs
    from app.ingestion.pipeline import IngestError

    def flagged(*args, **kwargs):
        raise IngestError(422, "malware_detected", "The malware scanner flagged this file.")

    monkeypatch.setattr(ingest_jobs, "scan_file", flagged)
    response = upload(instructor, TXT, "tests.txt")
    assert failed_stage(response) == ("scan", "malware_detected")
    assert response.json()["version"]["ingestion"]["retryable"] is False
    assert count(upload_env, "chunks") == 0
    assert blobs(upload_env) == []


def test_doc05_the_version_list_shows_published(instructor, upload_env):
    document = upload(instructor).json()["document"]
    listed = instructor.get(f"/v1/documents/{document['id']}/versions").json()
    assert [v["status"] for v in listed] == ["published"]
    assert instructor.get("/v1/documents").json()[0]["latest_version"]["status"] == "published"


# --- versions (DOC-05) ---


def test_doc05_a_new_upload_becomes_the_next_version_and_old_ones_stay(instructor, upload_env):
    first = upload(instructor).json()
    document_id = first["document"]["id"]
    second = add_version(instructor, document_id, TXT + b"\n\nPapildinajums.")
    third = add_version(instructor, document_id, TXT + b"\n\nVelreiz papildinajums.")
    assert [r.status_code for r in (second, third)] == [202, 202]
    assert [r.json()["version"]["version_number"] for r in (second, third)] == [2, 3]
    assert second.json()["document"]["version_count"] == 2
    listed = instructor.get(f"/v1/documents/{document_id}/versions").json()
    assert [v["version_number"] for v in listed] == [3, 2, 1]
    assert [v["status"] for v in listed] == ["published", "superseded", "superseded"]
    assert len(blobs(upload_env)) == 3
    assert instructor.get("/v1/documents").json()[0]["latest_version"]["version_number"] == 3


def test_doc05_the_same_file_again_is_a_conflict(instructor, upload_env):
    document_id = upload(instructor).json()["document"]["id"]
    again = add_version(instructor, document_id, TXT)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "duplicate_version"
    add_version(instructor, document_id, TXT + b" mainits")
    assert add_version(instructor, document_id, TXT).status_code == 409  # any earlier version
    assert count(upload_env, "document_versions") == 2
    assert len(blobs(upload_env)) == 2


def test_doc05_the_original_is_stored_unchanged(instructor, upload_env):
    import hashlib

    version = upload(instructor).json()["version"]
    stored = [p for p in blobs(upload_env)]
    assert len(stored) == 1
    assert hashlib.sha256(stored[0].read_bytes()).hexdigest() == version["sha256"]
    assert stored[0].read_bytes() == TXT


def test_doc05_a_new_version_keeps_the_documents_classification(instructor, upload_env):
    document_id = upload(instructor).json()["document"]["id"]
    response = add_version(instructor, document_id, TXT + b"x", classification="public")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "classification_mismatch"
    absent = add_version(instructor, document_id, TXT + b"x", classification=None)
    assert absent.status_code == 202, absent.text
    assert absent.json()["document"]["classification"] == "internal"


def test_doc05_a_new_version_of_an_unknown_document_is_404(instructor, upload_env):
    assert add_version(instructor, uuid.uuid4(), TXT).status_code == 404
    assert add_version(instructor, "not-a-uuid", TXT).status_code == 404
    assert instructor.get(f"/v1/documents/{uuid.uuid4()}/versions").status_code == 404


def test_doc05_two_uploads_at_once_take_different_version_numbers(upload_env):
    from concurrent.futures import ThreadPoolExecutor

    client = as_user("instr1", "instructor")
    document_id = upload(client).json()["document"]["id"]

    def go(n: int):
        return add_version(client, document_id, TXT + str(n).encode()).status_code

    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(go, range(4))) == [202] * 4
    numbers = [
        v["version_number"] for v in client.get(f"/v1/documents/{document_id}/versions").json()
    ]
    assert sorted(numbers) == [1, 2, 3, 4, 5]


# --- rejections ---


def test_doc04_unknown_classification_is_rejected(instructor):
    response = upload(instructor, classification="top")
    assert response.json()["detail"]["code"] == "classification_invalid"


@pytest.mark.parametrize("value", ["secret", "SLEPENI", "valsts noslēpums", "state_secret"])
def test_sec01_a_state_secret_classification_is_rejected_outright(instructor, upload_env, value):
    response = upload(instructor, classification=value)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "classified_material_rejected"
    assert count(upload_env, "documents") == 0


def test_sec01_a_state_secret_marking_in_the_text_is_rejected(instructor, upload_env):
    response = upload(instructor, b"PILNIGI SLEPENI\n\nTeksts.", "dok.txt")
    assert failed_stage(response) == ("extract", "classified_material_rejected")
    assert count(upload_env, "chunks") == 0 and blobs(upload_env) == []


def test_doc04_a_title_is_required(instructor):
    assert upload(instructor, title=None).json()["detail"]["code"] == "title_required"
    assert upload(instructor, title="  ").json()["detail"]["code"] == "title_required"
    assert upload(instructor, title="x" * 201).json()["detail"]["code"] == "title_required"


def test_doc01_a_file_is_required(instructor):
    response = instructor.post("/v1/documents", data={"classification": "public", "title": "T"})
    assert response.json()["detail"]["code"] == "file_required"


def test_doc01_the_language_may_be_declared_but_must_be_a_code(instructor):
    ok = upload(instructor, language="en")
    assert ok.json()["version"]["language"] == "en"
    bad = upload(instructor, language="Latvian!")
    assert bad.json()["detail"]["code"] == "language_invalid"


def test_doc01_unsupported_and_mismatched_files_are_rejected(instructor, upload_env):
    assert (
        upload(instructor, b"MZ" + bytes(500), "x.txt").json()["detail"]["code"]
        == "unsupported_type"
    )
    mismatch = upload(instructor, files.make_docx(), "x.pdf")
    assert mismatch.json()["detail"]["code"] == "type_mismatch"
    assert count(upload_env, "documents") == 0


def test_doc01_an_oversized_file_is_rejected_with_413(instructor, upload_env):
    upload_env.settings.max_upload_bytes = upload_env.settings.max_upload_bytes_office = 1000
    response = upload(instructor, b"a" * 2000)
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "file_too_large"
    assert count(upload_env, "documents") == 0


def test_doc01_a_huge_declared_body_is_refused_before_it_is_read(instructor, upload_env):
    upload_env.settings.max_upload_bytes = upload_env.settings.max_upload_bytes_office = 1000
    huge = 5 * 1024 * 1024
    response = instructor.post(
        "/v1/documents", content=b"x" * huge, headers={"content-type": "multipart/form-data"}
    )
    assert response.status_code == 413


def test_doc01_a_failing_blob_store_leaves_no_rows(instructor, upload_env):
    upload_env.blob_dir.parent.mkdir(parents=True, exist_ok=True)
    upload_env.blob_dir.write_text("a file where the directory should be")
    response = upload(instructor)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "storage_unavailable"
    assert count(upload_env, "documents") == 0
    assert count(upload_env, "chunks") == 0


# --- authorization (SEC-01, ADR-0003) ---


@pytest.mark.parametrize("roles", [("learner",), ("ai_service",), ()])
def test_roles_without_upload_rights_get_403(upload_env, roles):
    client = as_user("someone", *roles)
    assert upload(client).status_code == 403
    assert client.get("/v1/documents").status_code == 403
    assert client.get(f"/v1/documents/{uuid.uuid4()}/versions").status_code == 403


def test_the_ai_service_principal_cannot_upload_whatever_its_roles(upload_env):
    client = as_user("ai_service", "instructor", "admin", sub="service:ai")
    response = upload(client)
    assert response.status_code == 403
    assert count(upload_env, "documents") == 0


def test_uploading_needs_a_token(upload_env):
    response = TestClient(app).post("/v1/documents", files={"file": ("a.txt", TXT)})
    assert response.status_code == 401


@pytest.mark.parametrize("role", ["instructor", "content_owner", "admin"])
def test_uploader_roles_may_upload(upload_env, role):
    assert upload(as_user(role)).status_code == 202


def test_sec01_you_cannot_upload_above_your_clearance(upload_env):
    low = as_user("instructor", clearance="internal")
    response = upload(low, classification="restricted")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "classification_above_clearance"
    assert upload(low, classification="internal").status_code == 202


def test_sec01_the_list_shows_only_documents_at_or_below_clearance(upload_env):
    high = as_user("content_owner", clearance="restricted", sub="owner")
    ids = {}
    for level in ("public", "internal", "restricted"):
        ids[level] = upload(high, TXT + level.encode(), classification=level, title=level).json()[
            "document"
        ]["id"]

    def visible(clearance):
        client = as_user("instructor", clearance=clearance)
        return {d["classification"] for d in client.get("/v1/documents").json()}

    assert visible("public") == {"public"}
    assert visible("internal") == {"public", "internal"}
    assert visible("restricted") == {"public", "internal", "restricted"}
    low = as_user("instructor", clearance="public")
    for level in ("internal", "restricted"):
        assert low.get(f"/v1/documents/{ids[level]}/versions").status_code == 404
        assert add_version(low, ids[level], TXT + b"y", classification="public").status_code == 404


def test_the_list_carries_no_blob_path_or_chunk_text(instructor, upload_env):
    upload(instructor)
    body = instructor.get("/v1/documents").text
    assert "blob" not in body and "asiņošanu" not in body


# --- review fixes: body limits, titles, hostile files over HTTP ---


def chunked_multipart(total: int):
    """A multipart body sent in 64 KB pieces with no Content-Length (chunked transfer)."""
    boundary = "zsboundary"

    def body():
        yield (
            f'--{boundary}\r\nContent-Disposition: form-data; name="classification"\r\n\r\n'
            f'internal\r\n--{boundary}\r\nContent-Disposition: form-data; name="title"\r\n\r\nT'
            f'\r\n--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            'filename="a.txt"\r\nContent-Type: text/plain\r\n\r\n'
        ).encode()
        sent = 0
        while sent < total:
            yield b"a" * 65536
            sent += 65536
        yield f"\r\n--{boundary}--\r\n".encode()

    return body(), {"content-type": f"multipart/form-data; boundary={boundary}"}


def test_doc01_a_chunked_body_over_the_limit_is_stopped_mid_stream(instructor, upload_env):
    # The limit is 1000 bytes, plus 1 MB of envelope headroom.
    upload_env.settings.max_upload_bytes = upload_env.settings.max_upload_bytes_office = 1000
    body, headers = chunked_multipart(4 * 1024 * 1024)
    response = instructor.post("/v1/documents", content=body, headers=headers)
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "file_too_large"
    assert count(upload_env, "documents") == 0 and blobs(upload_env) == []


def test_doc01_a_chunked_body_within_the_limit_still_works(instructor, upload_env):
    body, headers = chunked_multipart(128 * 1024)
    response = instructor.post("/v1/documents", content=body, headers=headers)
    assert response.status_code == 202, response.text


def test_sec01_an_anonymous_upload_is_refused_before_the_body_is_read(upload_env):
    upload_env.settings.max_upload_bytes = upload_env.settings.max_upload_bytes_office = 1000
    body, headers = chunked_multipart(4 * 1024 * 1024)
    response = TestClient(app).post("/v1/documents", content=body, headers=headers)
    assert response.status_code == 401  # not 413: authentication comes first


def test_sec01_a_learner_is_refused_before_the_body_is_read(upload_env):
    upload_env.settings.max_upload_bytes = upload_env.settings.max_upload_bytes_office = 1000
    body, headers = chunked_multipart(4 * 1024 * 1024)
    response = as_user("learner").post("/v1/documents", content=body, headers=headers)
    assert response.status_code == 403


def test_doc01_the_version_route_counts_bytes_too(instructor, upload_env):
    document_id = upload(instructor).json()["document"]["id"]
    upload_env.settings.max_upload_bytes = upload_env.settings.max_upload_bytes_office = 1000
    body, headers = chunked_multipart(4 * 1024 * 1024)
    path = f"/v1/documents/{document_id}/versions"
    assert instructor.post(path, content=body, headers=headers).status_code == 413


def test_doc04_control_characters_in_the_title_are_stripped(instructor, upload_env):
    response = upload(instructor, title="Žņaugs\x00 un\x07 \x1bpārsējs")
    assert response.status_code == 202, response.text
    assert response.json()["document"]["title"] == "Žņaugs un pārsējs"


def test_doc04_a_title_of_only_control_characters_is_missing(instructor, upload_env):
    response = upload(instructor, title="\x00\x01\x02")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "title_required"


def test_a_database_value_error_is_a_422_not_a_500(instructor, upload_env, monkeypatch):
    from sqlalchemy.exc import DataError

    from app import repo

    def refuse(*args, **kwargs):
        raise DataError("INSERT", {}, Exception("invalid byte sequence"))

    monkeypatch.setattr(repo, "insert_document", refuse)
    response = upload(instructor)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_content"
    assert blobs(upload_env) == []


def test_doc01_a_zip_bomb_is_rejected_over_http(instructor, upload_env):
    bomb = files.minimal_docx(extra=[("word/b.bin", b"\x00" * 5_000_000)])
    response = upload(instructor, bomb, "a.docx")
    assert failed_stage(response) == ("scan", "archive_rejected")
    assert count(upload_env, "chunks") == 0


def test_doc01_a_stuck_extraction_is_a_422_over_http(instructor, upload_env, stuck_worker):
    upload_env.settings.extract_timeout_s = 0.5
    response = upload(instructor)
    assert failed_stage(response) == ("extract", "extraction_timeout")
    assert count(upload_env, "chunks") == 0


def test_sec01_a_marking_in_a_docx_header_is_rejected_over_http(instructor, upload_env):
    header = ("word/header1.xml", files.part(files.para("SLEPENI"), "w:hdr"))
    response = upload(instructor, files.minimal_docx(extra=[header]), "a.docx")
    assert failed_stage(response) == ("extract", "classified_material_rejected")
    assert count(upload_env, "chunks") == 0 and blobs(upload_env) == []


def test_a_100k_character_token_uploads_as_bounded_chunks(instructor, upload_env):
    response = upload(instructor, b"a" * 100_000)
    assert response.status_code == 202, response.text
    with upload_env.engine.connect() as conn:
        biggest = conn.execute(text("SELECT max(token_estimate) FROM chunks")).scalar_one()
    assert biggest <= 800
