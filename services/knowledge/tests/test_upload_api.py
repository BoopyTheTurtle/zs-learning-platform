"""DOC-01, DOC-02, DOC-04, DOC-05, SEC-01: upload a document, send it to review, list versions."""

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


def test_doc04_upload_without_a_classification_is_rejected(instructor, upload_env):
    for value in (None, "", "   "):
        response = upload(instructor, classification=value)
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "classification_required"
    assert count(upload_env, "documents") == 0
    assert blobs(upload_env) == []


@pytest.mark.parametrize("fmt", ["pdf", "docx", "html", "txt"])
def test_doc01_each_format_reaches_review_with_chunks_carrying_their_metadata(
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
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version"]["status"] == "in_review"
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


def test_doc02_a_file_the_scanner_flags_is_rejected_and_nothing_is_stored(instructor, upload_env):
    response = upload(instructor, files.EICAR_TEXT.encode(), "tests.txt")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "malware_detected"
    assert count(upload_env, "documents") == 0
    assert count(upload_env, "chunks") == 0
    assert blobs(upload_env) == []


def test_doc05_the_version_list_shows_in_review_and_nothing_is_searchable(instructor, upload_env):
    document = upload(instructor).json()["document"]
    listed = instructor.get(f"/v1/documents/{document['id']}/versions").json()
    assert [v["status"] for v in listed] == ["in_review"]
    assert instructor.get("/v1/documents").json()[0]["latest_version"]["status"] == "in_review"
    assert instructor.post("/v1/search", json={"query": "žņaugs"}).status_code == 501
    with upload_env.engine.connect() as conn:
        approved = conn.execute(
            text("SELECT count(*) FROM document_versions WHERE status = 'approved'")
        ).scalar_one()
    assert approved == 0


# --- versions (DOC-05) ---


def test_doc05_a_new_upload_becomes_the_next_version_and_old_ones_stay(instructor, upload_env):
    first = upload(instructor).json()
    document_id = first["document"]["id"]
    second = add_version(instructor, document_id, TXT + b"\n\nPapildinajums.")
    third = add_version(instructor, document_id, TXT + b"\n\nVelreiz papildinajums.")
    assert [r.status_code for r in (second, third)] == [201, 201]
    assert [r.json()["version"]["version_number"] for r in (second, third)] == [2, 3]
    assert second.json()["document"]["version_count"] == 2
    listed = instructor.get(f"/v1/documents/{document_id}/versions").json()
    assert [v["version_number"] for v in listed] == [3, 2, 1]
    assert {v["status"] for v in listed} == {"in_review"}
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
    missing = add_version(instructor, document_id, TXT + b"x", classification=None)
    assert missing.json()["detail"]["code"] == "classification_required"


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
        assert list(pool.map(go, range(4))) == [201] * 4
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
    assert response.json()["detail"]["code"] == "classified_material_rejected"
    assert count(upload_env, "documents") == 0 and blobs(upload_env) == []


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
    upload_env.settings.max_upload_bytes = 1000
    response = upload(instructor, b"a" * 2000)
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "file_too_large"
    assert count(upload_env, "documents") == 0


def test_doc01_a_huge_declared_body_is_refused_before_it_is_read(instructor, upload_env):
    upload_env.settings.max_upload_bytes = 1000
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
    assert upload(as_user(role)).status_code == 201


def test_sec01_you_cannot_upload_above_your_clearance(upload_env):
    low = as_user("instructor", clearance="internal")
    response = upload(low, classification="restricted")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "classification_above_clearance"
    assert upload(low, classification="internal").status_code == 201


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
