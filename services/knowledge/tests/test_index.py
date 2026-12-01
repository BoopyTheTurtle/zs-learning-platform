"""DOC-07, RAG-01, RAG-03, RAG-04, AST-01, PRN-07, ticket 33: publication embeds and indexes a
version, search returns only published passages the caller may read, and the AI read path sees a
view. The deprecated approve call publishes a version left in review from before upload published."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError

from app.gateway import GatewayError, GatewayPolicyError
from tests import corpus, files
from tests.corpus import (
    BLEEDING,
    DEPLOYMENT,
    DUTY,
    approve,
    as_user,
    leave_in_review,
    search,
    texts,
    upload,
)


def count(env, sql: str) -> int:
    with env.engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


# --- RAG-01: only published versions reach the index ---


def test_rag01_a_version_left_in_review_is_not_retrievable_until_approved(index_env):
    result = upload(BLEEDING)
    leave_in_review(index_env, result["version"]["id"])  # from before upload published
    assert texts(search("žņaugs")) == []
    assert count(index_env, "SELECT count(*) FROM active_embeddings") == 0

    approved = approve(result["version"]["id"])
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "published"
    assert approved.json()["published_by"] == "owner1"
    assert any("Žņaugu uzliek" in t for t in texts(search("žņaugs")))


def test_rag01_publication_embeds_every_chunk_through_the_gateway(index_env):
    upload(BLEEDING)
    chunks = count(index_env, "SELECT count(*) FROM chunks")
    assert chunks >= 2
    assert count(index_env, "SELECT count(*) FROM active_embeddings") == chunks
    with index_env.engine.connect() as conn:
        row = conn.execute(
            text("SELECT model_id, dimensions FROM embedding_configs WHERE status = 'active'")
        ).one()
    assert (row.model_id, row.dimensions) == ("fake-embed-1", 256)


def test_rag01_the_gateway_sees_each_chunk_with_its_documents_classification(index_env):
    upload(DUTY, classification="internal")
    texts_sent, classification = index_env.gateway.embed_calls[0]
    assert classification == "internal"
    assert any("Sardzes maiņa" in t for t in texts_sent)


def test_rag01_a_second_approval_of_the_same_version_changes_nothing(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    again = approve(version_id)
    assert again.status_code == 200
    assert again.json()["status"] == "published"
    assert len(index_env.gateway.embed_calls) == 1


def test_rag01_an_unknown_version_is_404(index_env):
    response = approve(corpus.new_id())
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "version_not_found"
    assert approve("not-a-uuid").status_code == 404


def test_rag01_a_failing_embedding_model_leaves_a_version_in_review_unchanged(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    leave_in_review(index_env, version_id)
    index_env.sink.events.clear()
    index_env.gateway.fail_embeddings = GatewayError("down")
    response = approve(version_id)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "embedding_unavailable"
    assert count(index_env, "SELECT count(*) FROM active_embeddings") == 0
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='processed'") == 1
    assert index_env.sink.events == []


def test_rag01_a_gateway_policy_refusal_on_approve_is_a_refusal_not_a_server_error(index_env):
    version_id = upload(DUTY, classification="internal")["version"]["id"]
    leave_in_review(index_env, version_id)
    index_env.gateway.fail_embeddings = GatewayPolicyError("no")
    response = approve(version_id)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "embedding_policy_refused"
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='published'") == 0


# --- ADR-0003 / PRN-09: the AI principal reads, humans write ---


@pytest.mark.parametrize(
    "client",
    [
        as_user("ai_service", sub="service:ai"),
        as_user("content_owner", "admin", sub="service:ai"),  # a service never curates
        as_user("learner"),
        as_user("instructor"),
    ],
)
def test_prn07_only_a_human_curator_can_approve(index_env, client):
    version_id = upload(BLEEDING)["version"]["id"]
    response = client.post(f"/v1/versions/{version_id}/approve")
    assert response.status_code == 403
    assert count(index_env, "SELECT count(*) FROM document_versions WHERE status='approved'") == 0


def test_prn07_the_ai_principal_may_search_what_its_clearance_allows(index_env):
    corpus.upload_and_approve(BLEEDING)
    response = search("žņaugs", roles=("ai_service",), clearance="public").status_code
    assert response == 200
    ai = as_user("ai_service", clearance="public", sub="service:ai")
    assert ai.post("/v1/search", json={"query": "žņaugs"}).status_code == 200


def test_prn07_a_curator_below_a_documents_clearance_cannot_see_its_version(index_env):
    version_id = upload(DEPLOYMENT, classification="restricted")["version"]["id"]
    response = approve(version_id, as_user("content_owner", clearance="internal"))
    assert response.status_code == 404


# --- RAG-04: access-aware retrieval across all three levels ---


@pytest.fixture
def three_levels(index_env):
    corpus.upload_and_approve(BLEEDING, "public", "Atklāts")
    corpus.upload_and_approve(DUTY, "internal", "Iekšējs")
    corpus.upload_and_approve(DEPLOYMENT, "restricted", "Ierobežots")
    return index_env


QUERY = "žņaugs sardzes maiņa nometnes"


@pytest.mark.parametrize(
    ("clearance", "visible", "hidden"),
    [
        ("public", {"Atklāts"}, {"Iekšējs", "Ierobežots"}),
        ("internal", {"Atklāts", "Iekšējs"}, {"Ierobežots"}),
        ("restricted", {"Atklāts", "Iekšējs", "Ierobežots"}, set()),
    ],
)
def test_rag04_search_returns_only_what_the_clearance_allows(
    three_levels, clearance, visible, hidden
):
    response = search(QUERY, clearance=clearance, top_k=20)
    assert response.status_code == 200
    titles = {r["document_title"] for r in response.json()["results"]}
    assert titles == visible
    assert not titles & hidden


def test_rag04_keyword_only_search_respects_clearance_too(three_levels):
    three_levels.gateway.fail_embeddings = GatewayError("down")
    body = search(QUERY, clearance="public", top_k=20).json()
    assert body["mode"] == "keyword"
    assert {r["document_title"] for r in body["results"]} == {"Atklāts"}


def test_rag04_a_document_filter_stays_inside_the_clearance(three_levels):
    with three_levels.engine.connect() as conn:
        restricted = conn.execute(
            text("SELECT id FROM documents WHERE classification='restricted'")
        ).scalar_one()
    assert texts(search("nometnes", clearance="public", document_id=str(restricted))) == []
    assert texts(search("nometnes", clearance="restricted", document_id=str(restricted)))


def test_rag04_raising_a_documents_classification_hides_it_at_once(three_levels):
    with three_levels.engine.begin() as conn:
        conn.execute(text("UPDATE documents SET classification='restricted' WHERE title='Atklāts'"))
    assert texts(search("žņaugs", clearance="public", top_k=20)) == []


def test_rag04_the_query_is_classed_for_the_gateway_as_configured(three_levels):
    search("žņaugs")
    assert three_levels.gateway.embed_calls[-1][1] == "restricted"


# --- RAG-03: hybrid retrieval ---


def test_rag03_dense_search_finds_a_passage_by_shared_meaning_words(index_env):
    corpus.upload_and_approve(BLEEDING)
    body = search("kā uzlikt pārsēju uz brūces").json()
    assert body["mode"] == "hybrid"
    assert "Spiedošo pārsēju" in body["results"][0]["text"]
    assert body["results"][0]["dense_similarity"] is not None


def test_rag03_keyword_search_matches_inflected_word_forms_by_prefix(index_env):
    corpus.upload_and_approve(BLEEDING)
    index_env.gateway.fail_embeddings = GatewayError("down")
    body = search("žņaugu").json()  # the document says "Žņaugu" and "Žņaugs"
    assert body["mode"] == "keyword"
    assert body["results"][0]["keyword_match"] is True
    assert body["results"][0]["dense_similarity"] is None


def test_rag03_a_passage_carries_what_a_citation_needs(index_env):
    document_id, version_id = corpus.upload_and_approve(BLEEDING, title="Asiņošana")
    hit = search("žņaugs").json()["results"][0]
    assert hit["document_id"] == document_id
    assert hit["version_id"] == version_id
    assert hit["version_number"] == 1
    assert hit["document_title"] == "Asiņošana"
    assert hit["classification"] == "public"
    assert hit["heading_path"]


def test_rag03_search_validates_its_input(index_env):
    for body in (
        {"query": ""},
        {"query": "   "},
        {"query": "x" * 1001},
        {"query": "a", "top_k": 0},
    ):
        assert as_user("learner").post("/v1/search", json=body).status_code == 422
    assert (
        as_user("learner").post("/v1/search", json={"query": "a", "top_k": 21}).status_code == 422
    )


def test_rag03_punctuation_in_a_query_cannot_break_the_keyword_query(index_env):
    corpus.upload_and_approve(BLEEDING)
    for query in ("žņaugs & | ! ( ) :* '", "'; DROP TABLE chunks; --", "\\ <-> žņaugs"):
        assert search(query).status_code == 200


# --- DOC-07: supersession ---


def test_doc07_publishing_a_new_version_removes_the_old_one_from_the_index(index_env):
    document_id, first = corpus.upload_and_approve(BLEEDING)
    revised = [*BLEEDING[:-1], ("p", "Spiedošo pārsēju maina reizi dienā, ja tas samirkst.")]
    second = upload(revised, document_id=document_id)["version"]["id"]

    found = texts(search("pārsēju", top_k=20))
    assert any("reizi dienā" in t for t in found)
    assert not any("cieši pārsien" in t for t in found)
    with index_env.engine.connect() as conn:
        statuses = dict(conn.execute(text("SELECT id::text, status FROM document_versions")).all())
    assert statuses == {first: "superseded", second: "published"}
    old_chunks = f"SELECT count(*) FROM chunks WHERE version_id = '{first}'"
    assert count(index_env, old_chunks) == 0
    assert count(index_env, "SELECT count(*) FROM active_embeddings") == count(
        index_env, "SELECT count(*) FROM chunks WHERE version_id = '" + second + "'"
    )


def test_doc07_a_document_never_holds_two_published_versions(index_env):
    document_id, first = corpus.upload_and_approve(BLEEDING)
    second = upload([*BLEEDING, ("p", "Vēl viens.")], document_id=document_id)["version"]["id"]
    with pytest.raises(Exception, match="uq_versions_one_published"):
        with index_env.engine.begin() as conn:
            conn.execute(
                text(f"UPDATE document_versions SET status='published' WHERE id='{first}'")
            )
    assert second != first


# --- ticket 33: the AI role reads one view and nothing else ---


@pytest.mark.parametrize("table", ["documents", "document_versions", "chunks", "alembic_version"])
def test_ticket33_the_ai_role_has_no_grant_on_the_base_tables(index_env, table):
    with pytest.raises(ProgrammingError, match="permission denied"):
        with index_env.ro_engine.begin() as conn:
            conn.execute(text(f"SELECT count(*) FROM {table}"))


def test_ticket33_the_ai_role_cannot_read_chunks_of_a_version_left_in_review(index_env):
    version_id = upload(BLEEDING)["version"]["id"]
    leave_in_review(index_env, version_id)
    assert count(index_env, "SELECT count(*) FROM chunks") >= 2
    with index_env.ro_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM published_chunks")).scalar_one() == 0
    approve(version_id)
    with index_env.ro_engine.connect() as conn:
        seen = conn.execute(text("SELECT count(*) FROM published_chunks")).scalar_one()
    assert seen == count(index_env, "SELECT count(*) FROM chunks")


def test_ticket33_the_view_cannot_be_written_by_the_ai_role(index_env):
    corpus.upload_and_approve(BLEEDING)
    for statement in (
        "DELETE FROM published_chunks",
        "UPDATE published_chunks SET text = 'x'",
        "INSERT INTO published_chunks (chunk_id) VALUES (gen_random_uuid())",
    ):
        with pytest.raises((ProgrammingError, OperationalError)):
            with index_env.ro_engine.begin() as conn:
                conn.execute(text(statement))


def test_ticket33_a_new_table_stays_closed_to_the_ai_role_until_granted(index_env):
    with index_env.engine.begin() as conn:
        conn.execute(text("CREATE TABLE probe_future (id int)"))
    try:
        with pytest.raises(ProgrammingError, match="permission denied"):
            with index_env.ro_engine.begin() as conn:
                conn.execute(text("SELECT * FROM probe_future"))
    finally:
        with index_env.engine.begin() as conn:
            conn.execute(text("DROP TABLE probe_future"))


# --- the search result carries a page, a snippet, and a page image URL (AST-07) ---

LONG = (
    "Pirmā rindkopa par citu tēmu. " * 40 + "Žņaugu uzliek virs brūces. " + "Beigu teikums. " * 40
)


def test_ast07_a_result_carries_page_snippet_and_the_image_url_of_that_page(index_env):
    _, version_id = corpus.upload_and_approve(BLEEDING)
    hit = search("žņaugs").json()["results"][0]
    assert hit["page"] == 1  # a text file has no pages; the field still holds a valid one
    assert "Žņaugu uzliek virs brūces" in hit["snippet"]
    assert hit["page_image_url"] == f"/v1/versions/{version_id}/pages/1/image"


def test_ast07_a_snippet_is_a_short_excerpt_around_the_match_with_no_markup(index_env):
    corpus.upload_and_approve([("h1", "Garš teksts"), ("p", LONG)])
    hit = search("žņaugu virs brūces").json()["results"][0]
    assert 0 < len(hit["snippet"]) <= 400
    assert "Žņaugu uzliek virs brūces" in hit["snippet"]
    assert hit["snippet"].startswith("…") and hit["snippet"].endswith("…")
    assert "<" not in hit["snippet"]


def test_ast07_a_result_found_by_meaning_alone_still_has_a_snippet(index_env):
    corpus.upload_and_approve(BLEEDING)
    hit = search("pilnīgi cits vārds").json()["results"]
    assert all(r["snippet"] and r["page"] >= 1 for r in hit)


def test_ast07_page_image_url_of_a_search_result_opens_through_the_image_route(index_env):
    from tests.test_render import PDF_PAGES, SOFFICE, upload_file

    index_env.settings.render_enabled = True
    index_env.settings.render_soffice = SOFFICE or "soffice"
    upload_file("lapas.pdf", files.make_pdf(PDF_PAGES))
    hit = search("Otrā lapa", clearance="public").json()["results"][0]
    assert hit["page_start"] <= hit["page"] <= hit["page_end"]
    image = as_user("learner", clearance="public").get(hit["page_image_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"


def test_rag04_a_page_image_url_gives_nothing_above_the_callers_clearance(index_env):
    corpus.upload_and_approve(BLEEDING, classification="restricted")
    hit = search("žņaugs", clearance="restricted").json()["results"][0]
    assert search("žņaugs", clearance="public").json()["results"] == []
    low = as_user("learner", clearance="public").get(hit["page_image_url"])
    assert low.status_code == 404
