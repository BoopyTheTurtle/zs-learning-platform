"""DOC-05, DOC-06, PRN-11, RAG-01, ADR-0003: a content owner reads what they approve. Version
detail, the extracted chunks, the original file, a classification change, and rejection are for
curators only, and nothing a curator reads here reaches search or answers before approval."""

from urllib.parse import unquote

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.ingestion.blobstore import BlobError, LocalBlobStore
from app.routes_review import pages_uncovered
from tests import corpus, files
from tests.corpus import BLEEDING, DUTY, approve, as_user, new_id, search, upload
from tests.test_answer import ask

PDF_PAGES = [
    ["Asiņošanas kontrole", "", "Žņaugu uzliek virs brūces un pievelk, līdz asiņošana apstājas."],
    [],
    ["Spiedošo pārsēju uzliek uz brūces un cieši pārsien."],
]


def owner(clearance="restricted"):
    return corpus.owner(clearance)


def upload_pdf(pages=PDF_PAGES, name="atskaite.pdf", classification="public"):
    client = as_user("instructor", sub="instr1")
    response = client.post(
        "/v1/documents",
        data={"classification": classification, "title": "PDF dokuments"},
        files={"file": (name, files.make_pdf(pages), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def long_items(paragraphs=8):
    items = [("h1", "Garš dokuments")]
    for n in range(paragraphs):
        items += [("h2", f"Nodaļa {n}"), ("p", f"Nodaļas {n} teksts. " + "Vārds " * 120)]
    return items


def reject(version_id, reason="content_wrong", client=None):
    return (client or owner()).post(f"/v1/versions/{version_id}/reject", json={"reason": reason})


def classify(version_id, level, client=None):
    return (client or owner()).put(
        f"/v1/versions/{version_id}/classification", json={"classification": level}
    )


def count(env, sql: str) -> int:
    with env.engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


# --- the version, in detail ---


def test_doc05_detail_shows_the_file_the_scan_the_extraction_and_the_uploader(index_env):
    version = upload(BLEEDING, "internal", "Asiņošana")["version"]
    response = owner().get(f"/v1/versions/{version['id']}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "in_review"
    assert body["document_title"] == "Asiņošana"
    assert body["classification"] == "internal"
    assert body["created_by"] == "instr1"
    assert (body["filename"], body["format"]) == ("a.txt", "txt")
    assert body["scan"] == {
        "scanner": version["scanner"],
        "verdict": "clean",
        "scanned_at": body["scan"]["scanned_at"],
    }
    assert body["scan"]["scanned_at"]
    extraction = body["extraction"]
    assert extraction["chunk_count"] == version["chunk_count"] >= 2
    assert extraction["token_estimate"] > 0
    assert extraction["extracted_at"]
    assert extraction["pages_uncovered"] is None  # a text file has no pages
    assert body["reject_reason"] is None


def test_doc05_detail_names_the_pdf_pages_no_chunk_reaches(index_env):
    version = upload_pdf([PDF_PAGES[0], [], []])["version"]
    body = owner().get(f"/v1/versions/{version['id']}").json()
    assert body["page_count"] == 3
    assert body["extraction"]["pages_uncovered"] == [2, 3]


def test_doc05_pages_uncovered_handles_ranges_and_missing_pages():
    assert pages_uncovered(None, [(1, 2)]) is None
    assert pages_uncovered(5, [(1, 2), (4, 4)]) == [3, 5]
    assert pages_uncovered(2, [(1, 9)]) == []
    assert pages_uncovered(3, []) == [1, 2, 3]


# --- the chunks ---


def test_doc05_chunks_come_in_order_with_their_pages_and_headings(index_env):
    version = upload_pdf()["version"]
    body = owner().get(f"/v1/versions/{version['id']}/chunks").json()
    assert body["total"] == version["chunk_count"]
    assert body["next_after"] is None
    ordinals = [c["ordinal"] for c in body["items"]]
    assert ordinals == sorted(ordinals) and ordinals[0] == 0
    first = body["items"][0]
    assert set(first) == {
        "id",
        "ordinal",
        "page_start",
        "page_end",
        "heading_path",
        "text",
        "token_estimate",
    }
    assert first["page_start"] == 1
    assert "Žņaugu uzliek" in " ".join(c["text"] for c in body["items"])
    assert body["items"][-1]["page_end"] == 3


def test_doc05_chunks_page_by_ordinal(index_env):
    version = upload(long_items())["version"]
    client = owner()
    path = f"/v1/versions/{version['id']}/chunks"
    seen: list[int] = []
    after = None
    pages = 0
    while True:
        params = {"limit": 3, **({"after": after} if after is not None else {})}
        body = client.get(path, params=params).json()
        pages += 1
        assert len(body["items"]) <= 3
        seen += [c["ordinal"] for c in body["items"]]
        after = body["next_after"]
        if after is None:
            break
        assert after == body["items"][-1]["ordinal"]
    assert pages > 1
    assert seen == list(range(version["chunk_count"]))


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 201}, {"after": -1}, {"limit": "x"}])
def test_doc05_chunk_paging_rejects_out_of_range_values(index_env, params):
    version = upload(BLEEDING)["version"]
    response = owner().get(f"/v1/versions/{version['id']}/chunks", params=params)
    assert response.status_code == 422


# --- who may read ---


ENDPOINTS = [
    ("get", "/v1/versions/{id}", None),
    ("get", "/v1/versions/{id}/chunks", None),
    ("get", "/v1/versions/{id}/original", None),
    ("put", "/v1/versions/{id}/classification", {"classification": "public"}),
    ("post", "/v1/versions/{id}/reject", {"reason": "other"}),
]


@pytest.mark.parametrize("method,path,body", ENDPOINTS)
def test_prn07_learners_and_instructors_cannot_use_the_review_endpoints(
    index_env, method, path, body
):
    version_id = upload(BLEEDING)["version"]["id"]
    for roles in (("learner",), ("instructor",)):
        client = as_user(*roles, sub="someone")
        response = client.request(method, path.format(id=version_id), json=body)
        assert response.status_code == 403, (roles, response.text)
        assert response.json()["detail"]["code"] == "role_not_permitted"


@pytest.mark.parametrize("method,path,body", ENDPOINTS)
def test_prn07_the_ai_service_principal_gets_403_whatever_roles_it_carries(
    index_env, method, path, body
):
    version_id = upload(BLEEDING)["version"]["id"]
    client = as_user("content_owner", "admin", sub="service:ai")
    response = client.request(method, path.format(id=version_id), json=body)
    assert response.status_code == 403
    assert index_env.sink.events == []
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='in_review'") == 1


@pytest.mark.parametrize("method,path,body", ENDPOINTS)
def test_doc06_a_document_above_the_curators_clearance_looks_like_no_version(
    index_env, method, path, body
):
    version_id = upload(DUTY, "internal")["version"]["id"]
    response = as_user("content_owner", clearance="public").request(
        method, path.format(id=version_id), json=body
    )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "version_not_found"


@pytest.mark.parametrize("method,path,body", ENDPOINTS)
def test_doc05_an_unknown_or_malformed_version_id_is_404(index_env, method, path, body):
    for bad in (new_id(), "not-a-uuid"):
        response = owner().request(method, path.format(id=bad), json=body)
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "version_not_found"


@pytest.mark.parametrize("method,path,body", ENDPOINTS)
def test_sec01_the_review_endpoints_need_a_token(index_env, method, path, body):
    from fastapi.testclient import TestClient

    from app.main import app

    response = TestClient(app).request(method, path.format(id=new_id()), json=body)
    assert response.status_code == 401


# --- RAG-01: reading is not indexing ---


def test_rag01_chunks_of_a_version_in_review_never_reach_search_or_answers(index_env):
    version = upload(BLEEDING, "public")["version"]
    assert owner().get(f"/v1/versions/{version['id']}/chunks").json()["total"] >= 2

    assert search("žņaugs").json()["results"] == []
    assert search("spiedošais pārsējs").json()["results"] == []
    index_env.gateway.replies = ["[1] «Žņaugu uzliek virs brūces»"]
    answer = ask("Kā lietot žņaugu?").json()
    assert answer["status"] == "refused" and answer["citations"] == []
    assert index_env.gateway.chat_calls == []  # no passage, so the model was never asked
    with index_env.ro_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM approved_chunks")).scalar_one() == 0
    assert count(index_env, "SELECT count(*) FROM chunk_embeddings") == 0


def test_rag01_the_read_only_ai_role_cannot_read_the_review_tables(index_env):
    upload(BLEEDING)
    for table in ("chunks", "document_versions", "documents"):
        with index_env.ro_engine.connect() as conn, pytest.raises(ProgrammingError):
            conn.execute(text(f"SELECT 1 FROM {table} LIMIT 1"))


def test_rag01_reading_does_not_change_the_version(index_env):
    version = upload(BLEEDING)["version"]
    client = owner()
    client.get(f"/v1/versions/{version['id']}")
    client.get(f"/v1/versions/{version['id']}/chunks")
    client.get(f"/v1/versions/{version['id']}/original")
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='in_review'") == 1
    assert index_env.sink.events == []


# --- the original ---


def test_doc05_a_pdf_original_streams_inline_byte_for_byte(index_env):
    data = files.make_pdf(PDF_PAGES)
    version = upload_pdf()["version"]
    response = owner().get(f"/v1/versions/{version['id']}/original")
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-length"] == str(len(data))
    assert response.headers["content-disposition"].startswith("inline;")
    assert 'filename="atskaite.pdf"' in response.headers["content-disposition"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"


def test_doc05_a_text_original_downloads_as_an_attachment(index_env):
    version = upload(BLEEDING)["version"]
    response = owner().get(f"/v1/versions/{version['id']}/original")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["content-disposition"].startswith("attachment;")
    assert "sandbox" in response.headers["content-security-policy"]
    assert response.content == files.make_txt(BLEEDING)


def test_sec04_an_html_original_never_renders_in_the_service_origin(index_env):
    client = as_user("instructor", sub="instr1")
    page = files.make_html(files.lv_document())
    created = client.post(
        "/v1/documents",
        data={"classification": "public", "title": "Lapa"},
        files={"file": ("lapa.html", page, "text/html")},
    ).json()
    response = owner().get(f"/v1/versions/{created['version']['id']}/original")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "default-src 'none'; sandbox"


def test_sec04_a_filename_with_quotes_and_diacritics_cannot_break_the_header(index_env):
    version = upload_pdf(name='ž"ņaugs; x.pdf')["version"]
    response = owner().get(f"/v1/versions/{version['id']}/original")
    disposition = response.headers["content-disposition"]
    stored = owner().get(f"/v1/versions/{version['id']}").json()["filename"]
    assert 'filename="_' in disposition and "filename*=UTF-8''" in disposition
    assert disposition.count('"') == 2  # only the delimiters of the ASCII fallback
    assert "ž" not in disposition and ";" not in disposition.split("filename=")[1].split(";")[0]
    assert unquote(disposition.split("UTF-8''")[1]) == stored


def test_sec04_a_tampered_blob_key_cannot_leave_the_store(index_env):
    version = upload(BLEEDING)["version"]
    secret = index_env.blob_dir.parent / "outside.txt"
    secret.write_bytes(b"not for you")
    with index_env.engine.begin() as conn:
        conn.execute(
            text("UPDATE document_versions SET blob_key = :key WHERE id = :id"),
            {"key": "../outside.txt", "id": version["id"]},
        )
    response = owner().get(f"/v1/versions/{version['id']}/original")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "storage_unavailable"
    assert b"not for you" not in response.content


def test_doc05_a_missing_original_is_a_clear_error_not_a_crash(index_env):
    version = upload(BLEEDING)["version"]
    for path in index_env.blob_dir.rglob("*"):
        if path.is_file():
            path.unlink()
    response = owner().get(f"/v1/versions/{version['id']}/original")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "storage_unavailable"


def test_sec04_the_blob_store_streams_in_pieces_and_refuses_a_key_outside_its_root(tmp_path):
    store = LocalBlobStore(tmp_path / "blobs")
    store.put("a/b", b"x" * (200 * 1024))
    size, pieces = store.stream("a/b")
    chunks = list(pieces)
    assert size == 200 * 1024
    assert len(chunks) > 1 and max(map(len, chunks)) <= 64 * 1024
    assert b"".join(chunks) == b"x" * size
    for key in ("../x", "a/../../x", "/etc/passwd", ""):
        with pytest.raises(BlobError):
            store.stream(key)
    with pytest.raises(BlobError):
        store.stream("missing")


# --- classification ---


def test_doc06_a_curator_raises_the_classification_of_a_version_in_review(index_env):
    created = upload(BLEEDING, "public", "Asiņošana")
    version_id = created["version"]["id"]
    response = classify(version_id, "internal")
    assert response.status_code == 200, response.text
    assert response.json()["classification"] == "internal"
    assert count(index_env, "SELECT count(*) FROM documents WHERE classification='internal'") == 1
    assert count(index_env, "SELECT count(*) FROM chunks WHERE classification='internal'") >= 2
    assert count(index_env, "SELECT count(*) FROM chunks WHERE classification='public'") == 0
    listed = owner().get("/v1/documents").json()
    assert listed[0]["classification"] == "internal"


def test_prn11_classifying_writes_an_audit_event_with_coded_details_only(index_env):
    version_id = upload(BLEEDING, "public")["version"]["id"]
    classify(version_id, "restricted")
    [event] = index_env.sink.events
    assert (event.action, event.actor, event.target) == (
        "version.classify",
        "owner1",
        version_id,
    )
    assert set(event.detail) == {"document_id", "version_number", "from", "to"}
    assert (event.detail["from"], event.detail["to"]) == ("public", "restricted")


def test_doc06_setting_the_level_it_already_has_changes_nothing_and_logs_nothing(index_env):
    version_id = upload(BLEEDING, "internal")["version"]["id"]
    response = classify(version_id, "internal")
    assert response.status_code == 200
    assert index_env.sink.events == []


def test_sec01_a_curator_cannot_classify_above_their_own_clearance(index_env):
    version_id = upload(BLEEDING, "public")["version"]["id"]
    response = classify(version_id, "restricted", owner("internal"))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "classification_above_clearance"
    assert count(index_env, "SELECT count(*) FROM documents WHERE classification='public'") == 1
    assert index_env.sink.events == []


def test_sec01_a_curator_can_lower_a_level_they_are_cleared_for(index_env):
    version_id = upload(BLEEDING, "internal")["version"]["id"]
    assert classify(version_id, "public", owner("internal")).json()["classification"] == "public"


@pytest.mark.parametrize("level", ["secret", "", "PUBLIC", "classified", "государство"])
def test_sec01_an_unknown_level_is_refused(index_env, level):
    version_id = upload(BLEEDING)["version"]["id"]
    response = classify(version_id, level)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "classification_invalid"


def test_doc06_the_classification_body_takes_the_level_and_nothing_else(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    client = owner()
    path = f"/v1/versions/{version_id}/classification"
    assert client.put(path, json={}).status_code == 422
    assert (
        client.put(path, json={"classification": "internal", "note": "free text"}).status_code
        == 422
    )


def test_doc06_only_a_version_in_review_can_be_reclassified(index_env):
    _, version_id = corpus.upload_and_approve(BLEEDING)
    response = classify(version_id, "internal")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "version_not_in_review"
    rejected = upload(DUTY)["version"]["id"]
    reject(rejected)
    assert classify(rejected, "internal").status_code == 409


def test_doc06_the_classification_stays_while_another_version_is_approved(index_env):
    document_id, first = corpus.upload_and_approve(BLEEDING, "public")
    second = upload(DUTY, "public", document_id=document_id)["version"]["id"]
    response = classify(second, "restricted")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "classification_locked"
    assert any("Žņaugu" in t for t in corpus.texts(search("žņaugs")))


def test_doc06_a_reclassified_version_is_searchable_only_at_its_new_level(index_env):
    version_id = upload(BLEEDING, "public")["version"]["id"]
    classify(version_id, "internal")
    assert approve(version_id).status_code == 200
    assert corpus.texts(search("žņaugs", clearance="public")) == []
    assert any("Žņaugu" in t for t in corpus.texts(search("žņaugs", clearance="internal")))
    assert index_env.gateway.embed_calls[0][1] == "internal"


def test_doc06_approval_stops_when_the_classification_changed_during_embedding(index_env):
    version_id = upload(BLEEDING, "public")["version"]["id"]
    real_embed = index_env.gateway.embed

    def embed_then_reclassify(texts, classification):
        result = real_embed(texts, classification)
        assert classify(version_id, "restricted").status_code == 200
        return result

    index_env.gateway.embed = embed_then_reclassify
    response = approve(version_id)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "classification_changed"
    assert count(index_env, "SELECT count(*) FROM chunk_embeddings") == 0
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='in_review'") == 1


# --- rejection ---


def test_prn11_a_curator_rejects_a_version_with_a_coded_reason(index_env):
    version_id = upload(BLEEDING, "internal")["version"]["id"]
    response = reject(version_id, "extraction_poor")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "rejected"
    assert (body["rejected_by"], body["reject_reason"]) == ("owner1", "extraction_poor")
    assert body["rejected_at"] and body["approved_at"] is None
    [event] = index_env.sink.events
    assert (event.action, event.actor, event.target) == ("version.reject", "owner1", version_id)
    assert event.detail == {
        "document_id": body["document_id"],
        "version_number": 1,
        "classification": "internal",
        "reason": "extraction_poor",
    }


def test_rag01_a_rejected_version_never_reaches_search_and_keeps_its_text_for_the_record(
    index_env,
):
    version_id = upload(BLEEDING)["version"]["id"]
    reject(version_id)
    assert search("žņaugs").json()["results"] == []
    assert approve(version_id).status_code == 409
    assert count(index_env, "SELECT count(*) FROM chunk_embeddings") == 0
    assert count(index_env, "SELECT count(*) FROM chunks") >= 2
    chunks = owner().get(f"/v1/versions/{version_id}/chunks").json()
    assert chunks["total"] >= 2
    detail = owner().get(f"/v1/versions/{version_id}").json()
    assert (detail["status"], detail["reject_reason"]) == ("rejected", "content_wrong")


def test_prn11_only_a_version_in_review_can_be_rejected(index_env):
    _, approved = corpus.upload_and_approve(BLEEDING)
    for version_id in (approved,):
        response = reject(version_id)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "version_not_in_review"
    pending = upload(DUTY)["version"]["id"]
    assert reject(pending).status_code == 200
    assert reject(pending).status_code == 409
    assert len(index_env.sink.events) == 2  # approve + the one reject


@pytest.mark.parametrize("reason", ["", "bad", "CONTENT_WRONG", "Neder, jo satur kļūdas"])
def test_adr0012_a_reason_outside_the_list_is_refused(index_env, reason):
    version_id = upload(BLEEDING)["version"]["id"]
    response = reject(version_id, reason)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "reject_reason_invalid"
    assert index_env.sink.events == []


def test_adr0012_rejection_takes_a_reason_code_and_no_free_text(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    client = owner()
    path = f"/v1/versions/{version_id}/reject"
    assert client.post(path, json={}).status_code == 422
    assert client.post(path, json={"reason": "other", "comment": "teksts"}).status_code == 422
    assert client.post(path).status_code == 422
    assert index_env.sink.events == []


def test_doc05_the_same_file_cannot_be_uploaded_again_after_rejection(index_env):
    created = upload(BLEEDING)
    reject(created["version"]["id"])
    client = as_user("instructor", sub="instr1")
    again = client.post(
        f"/v1/documents/{created['document']['id']}/versions",
        data={"classification": "public"},
        files={"file": ("a.txt", files.make_txt(BLEEDING))},
    )
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "duplicate_version"


def test_doc05_a_rejected_version_shows_in_the_version_list(index_env):
    created = upload(BLEEDING)
    reject(created["version"]["id"], "duplicate")
    versions = owner().get(f"/v1/documents/{created['document']['id']}/versions").json()
    assert versions[0]["status"] == "rejected"
    assert versions[0]["reject_reason"] == "duplicate"


def test_prn11_the_database_refuses_a_rejected_version_without_who_and_why(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    with pytest.raises(IntegrityError), index_env.engine.begin() as conn:
        conn.execute(
            text("UPDATE document_versions SET status='rejected' WHERE id = :id"),
            {"id": version_id},
        )
    with pytest.raises(IntegrityError), index_env.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE document_versions SET status='in_review', reject_reason='unknown' "
                "WHERE id = :id"
            ),
            {"id": version_id},
        )
