"""DOC-10, RAG-01 (#312): a version shows its coverage, and the reindex command chunks the
published versions again from the stored original. Synthetic text only (ADR-0008)."""

import pytest
from sqlalchemy import text

from app import repo
from app.tools import reindex
from tests import corpus, files
from tests.corpus import as_user

PAGES = [
    [
        "14. Soļa apmācība notiek šādi",
        "ar komandu Solo zemessargi sak solot, un komandieris novertē sola garumu.",
        "",
        "15. Pagriezieni notiek šādi",
        "ar komandu Pa labi zemessargi pagriežas uz vietas.",
    ],
    [
        "16. Apmācības beigas",
        "komandieris noslēdz apmācību un sastāda atskaiti.",
    ],
]


def upload_pdf(pages=PAGES, title="Rikojums", classification="internal") -> dict:
    response = as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"classification": classification, "title": title},
        files={"file": ("a.pdf", files.make_pdf(pages))},
    )
    assert response.status_code == 201, response.text
    return response.json()


def shape(env, version_id) -> list:
    with env.engine.connect() as conn:
        return repo.chunk_shape(conn, version_id)


def chunk_ids(env, version_id) -> list:
    with env.engine.connect() as conn:
        return list(
            conn.execute(
                text("SELECT id FROM chunks WHERE version_id = :v ORDER BY ordinal"),
                {"v": version_id},
            ).scalars()
        )


def as_stored_before_268(env, version_id) -> None:
    """What a version uploaded before unit chunking holds: whole-paragraph chunks with no unit
    id, no count, and the numbered points cut from their sentences."""
    with env.engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE chunks SET unit_id = NULL, text = left(text, 12), page_start = NULL,"
                " page_end = NULL WHERE version_id = :v"
            ),
            {"v": version_id},
        )
        conn.execute(
            text(
                "UPDATE document_versions SET sections = NULL, chars_extracted = NULL,"
                " chars_indexed = NULL, empty_pages = NULL WHERE id = :v"
            ),
            {"v": version_id},
        )


def test_doc10_the_upload_result_carries_the_coverage(index_env):
    result = upload_pdf([["Pirmā lapa ar tekstu."], [], ["Trešā lapa ar tekstu."]])
    coverage = result["version"]["coverage"]
    assert coverage["empty_pages"] == [2]
    assert coverage["warnings"] == ["empty_pages"]
    assert coverage["sections"] >= 1
    assert coverage["chars_extracted"] == coverage["chars_indexed"] > 0


def test_doc10_the_version_reads_carry_the_coverage_and_a_clean_one_has_no_warning(index_env):
    result = upload_pdf()
    document_id, version_id = result["document"]["id"], result["version"]["id"]
    expected = result["version"]["coverage"]
    assert expected["warnings"] == [] and expected["empty_pages"] == []
    client = as_user("instructor", sub="instr1")
    listed = client.get(f"/v1/documents/{document_id}/versions").json()
    assert listed[0]["coverage"] == expected
    assert client.get("/v1/documents").json()[0]["latest_version"]["coverage"] == expected
    detail = as_user("content_owner", sub="owner1").get(f"/v1/versions/{version_id}")
    assert detail.status_code == 200
    assert detail.json()["coverage"] == expected


def test_doc10_a_shortfall_raises_the_warning(index_env):
    result = upload_pdf()
    version_id = result["version"]["id"]
    with index_env.engine.begin() as conn:
        conn.execute(
            text("UPDATE document_versions SET chars_indexed = chars_extracted / 2 WHERE id = :v"),
            {"v": version_id},
        )
    listed = as_user("instructor", sub="instr1").get(
        f"/v1/documents/{result['document']['id']}/versions"
    )
    assert listed.json()[0]["coverage"]["warnings"] == ["shortfall"]


def test_doc10_a_version_from_before_the_count_has_no_coverage(index_env):
    result = upload_pdf()
    as_stored_before_268(index_env, result["version"]["id"])
    listed = as_user("instructor", sub="instr1").get(
        f"/v1/documents/{result['document']['id']}/versions"
    )
    assert listed.json()[0]["coverage"] is None


def test_rag01_reindex_chunks_a_stored_version_again_and_keeps_what_citations_rely_on(index_env):
    result = upload_pdf()
    version_id, document_id = result["version"]["id"], result["document"]["id"]
    fresh = shape(index_env, version_id)
    assert any(row[1].startswith("14. Soļa apmācība notiek šādi ar komandu") for row in fresh)
    safety_before = as_user("instructor", sub="instr1").get("/v1/documents").json()[0]
    as_stored_before_268(index_env, version_id)
    assert shape(index_env, version_id) != fresh

    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)

    assert (report.versions, report.rechunked, report.unchunked, report.failed) == (1, 1, 0, 0)
    assert shape(index_env, version_id) == fresh  # texts, pages, headings, units: as at upload
    assert {(row[2], row[3]) for row in fresh} == {(1, 2)}  # the pages come back from the original
    with index_env.engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT status, document_id::text AS document, chunk_count, sections,"
                " chars_extracted, chars_indexed, empty_pages FROM document_versions"
                " WHERE id = :v"
            ),
            {"v": version_id},
        ).one()
        classes = set(conn.execute(text("SELECT DISTINCT classification FROM chunks")).scalars())
        embedded = conn.execute(text("SELECT count(*) FROM active_embeddings")).scalar_one()
    assert (row.status, row.document) == ("published", document_id)
    assert row.chunk_count == len(fresh) == embedded
    assert row.sections >= 1 and row.chars_extracted == row.chars_indexed > 0
    assert row.empty_pages == []
    assert classes == {"internal"}
    again = as_user("instructor", sub="instr1").get("/v1/documents").json()[0]
    assert again["classification"] == safety_before["classification"] == "internal"
    assert again["safety_critical"] == safety_before["safety_critical"]
    assert again["latest_version"]["coverage"] == result["version"]["coverage"]


def test_rag01_the_new_chunks_are_searchable_under_the_classification_filter(index_env):
    upload_pdf()
    as_stored_before_268(
        index_env,
        as_user("instructor", sub="instr1").get("/v1/documents").json()[0]["latest_version"]["id"],
    )
    reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    found = corpus.search("zemessargi sak solot", clearance="internal")
    assert found.status_code == 200
    assert any("14. Soļa apmācība" in passage for passage in corpus.texts(found))
    hidden = corpus.search("zemessargi sak solot", clearance="public")
    assert corpus.texts(hidden) == []


def test_rag01_reindex_is_safe_to_repeat_and_the_second_run_changes_no_chunk(index_env):
    result = upload_pdf()
    version_id = result["version"]["id"]
    as_stored_before_268(index_env, version_id)
    reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    ids, state = chunk_ids(index_env, version_id), shape(index_env, version_id)
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    assert (report.versions, report.rechunked, report.failed) == (1, 0, 0)
    assert chunk_ids(index_env, version_id) == ids
    assert shape(index_env, version_id) == state


def test_rag01_the_dry_run_counts_the_new_chunks_and_changes_nothing(index_env):
    result = upload_pdf()
    version_id = result["version"]["id"]
    fresh = shape(index_env, version_id)
    as_stored_before_268(index_env, version_id)
    before, ids = shape(index_env, version_id), chunk_ids(index_env, version_id)
    index_env.gateway.embed_calls.clear()
    lines: list[str] = []
    report = reindex.run(
        index_env.engine, index_env.gateway, index_env.settings, dry_run=True, say=lines.append
    )
    assert (report.versions, report.rechunked, report.chunks) == (1, 1, len(fresh))
    assert any(line.startswith("would chunk") for line in lines)
    assert shape(index_env, version_id) == before
    assert chunk_ids(index_env, version_id) == ids
    assert index_env.gateway.embed_calls == []
    with index_env.engine.connect() as conn:
        sections = conn.execute(text("SELECT sections FROM document_versions")).scalar_one()
    assert sections is None


def test_rag01_a_version_whose_original_is_gone_is_indexed_as_stored(index_env):
    result = upload_pdf()
    version_id = result["version"]["id"]
    as_stored_before_268(index_env, version_id)
    before = shape(index_env, version_id)
    for path in index_env.blob_dir.rglob("*"):
        if path.is_file():
            path.unlink()
    lines: list[str] = []
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings, say=lines.append)
    assert (report.versions, report.unchunked, report.rechunked, report.failed) == (1, 1, 0, 0)
    assert shape(index_env, version_id) == before
    assert any("not chunked again" in line for line in lines)
    assert reindex.exit_code(report) == 0


def test_rag01_a_version_the_gateway_cannot_embed_keeps_its_old_chunks(index_env):
    from app.gateway import GatewayError

    result = upload_pdf()
    version_id = result["version"]["id"]
    as_stored_before_268(index_env, version_id)
    before, ids = shape(index_env, version_id), chunk_ids(index_env, version_id)
    index_env.gateway.fail_embeddings = GatewayError("down")
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    assert (report.versions, report.failed) == (0, 1)
    assert shape(index_env, version_id) == before
    assert chunk_ids(index_env, version_id) == ids
    assert reindex.exit_code(report) == 1


@pytest.mark.parametrize("name", ["a.txt", "a.html", "a.docx"])
def test_rag01_reindex_chunks_a_version_without_pages_again(index_env, name):
    items = [("h1", "Noteikumi"), ("p", "1. Zemessargs ierodas laikā uz apmācību.")]
    data = {
        "a.txt": files.make_txt,
        "a.html": files.make_html,
        "a.docx": files.make_docx,
    }[name](items)
    response = as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"classification": "public", "title": "Noteikumi"},
        files={"file": (name, data)},
    )
    assert response.status_code == 201, response.text
    version_id = response.json()["version"]["id"]
    fresh = shape(index_env, version_id)
    as_stored_before_268(index_env, version_id)
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    assert (report.rechunked, report.unchunked, report.failed) == (1, 0, 0)
    assert shape(index_env, version_id) == fresh
