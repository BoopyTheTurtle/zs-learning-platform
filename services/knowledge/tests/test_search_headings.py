"""AST-07, RAG-03, SEC-03 (#221): headings count in search, a title or heading match ranks first,
diacritics are optional, and a command indexes and embeds published versions again."""

import pytest
from sqlalchemy import text

from app.gateway import GatewayError
from app.search import keyword_query, written_keyword_query
from app.tools import reindex
from tests import corpus, files
from tests.corpus import as_user, search
from tests.pptx_files import a_para, make_pptx, shape, title
from tests.test_answer import ask, quoting

# The body never repeats the heading: only the heading says what the section is about.
SECTION = [
    ("h1", "Asiņošanas kontrole"),
    ("h2", "Žņaugs"),
    ("p", "Uzliek virs brūces un pievelk, līdz asinis vairs netek."),
]
# The word sits in the body, many times, under a heading about something else.
BODY_MENTIONS = [
    ("h1", "Ekipējums"),
    ("h2", "Soma"),
    (
        "p",
        "Somā ir žņaugs. Otrs žņaugs ir kabatā. Trešais žņaugs ir rezervē, un žņaugs ir arī auto.",
    ),
]
NO_DIACRITICS = [
    ("h1", "Piezimes"),
    ("p", "Znaugu uzliek virs bruces un pievelk, lidz asinis vairs netek."),
]

FORMATS = {
    "a.txt": lambda: files.make_txt(SECTION),
    "a.html": lambda: files.make_html(SECTION),
    "a.docx": lambda: files.make_docx(SECTION),
    "a.pdf": lambda: files.make_pdf(
        [["ASIŅOŠANAS KONTROLE", "", "1.2 Žņaugs", "", "Uzliek virs brūces un pievelk."]]
    ),
    "a.pptx": lambda: make_pptx(
        [[title("Žņaugs"), shape(a_para("Uzliek virs brūces", bullet=True))]]
    ),
}


def upload_file(name: str, data: bytes, doc_title: str, classification: str = "public") -> dict:
    response = as_user("instructor", sub="instr1").post(
        "/v1/documents",
        data={"classification": classification, "title": doc_title},
        files={"file": (name, data)},
    )
    assert response.status_code == 201, response.text
    return response.json()


def titles(response) -> list[str]:
    return [r["document_title"] for r in response.json()["results"]]


def chunk_rows(env, columns: str = "index_text, heading_path, text") -> list:
    with env.engine.connect() as conn:
        return list(conn.execute(text(f"SELECT {columns} FROM chunks ORDER BY ordinal")))


def index_state(env) -> list:
    """Everything the re-index command writes, as text, in a stable order."""
    with env.engine.connect() as conn:
        return list(
            conn.execute(
                text(
                    "SELECT c.id, c.index_text, c.tsv_index::text, c.tsv_folded::text,"
                    " c.tsv_stem::text, e.model_id, e.dimensions, e.embedding::text"
                    " FROM chunks c LEFT JOIN chunk_embeddings e ON e.chunk_id = c.id"
                    " ORDER BY c.id"
                )
            )
        )


def forget_the_index(env) -> None:
    """Empty the index of every chunk and embed its text alone, as before this change."""
    with env.engine.begin() as conn:
        rows = list(conn.execute(text("SELECT id, text FROM chunks")))
        conn.execute(
            text(
                "UPDATE chunks SET index_text = NULL, tsv_index = NULL, tsv_folded = NULL,"
                " tsv_stem = NULL"
            )
        )
        for row in rows:
            vector = "[" + ",".join(f"{x:.8g}" for x in env.gateway.vector(row.text)) + "]"
            conn.execute(
                text(
                    "UPDATE chunk_embeddings SET embedding = CAST(:e AS public.vector)"
                    " WHERE chunk_id = :id"
                ),
                {"e": vector, "id": row.id},
            )


# --- the heading path is indexed and embedded ---


@pytest.mark.parametrize("name", FORMATS)
def test_rag03_indexed_and_embedded_text_starts_with_the_title_and_heading_path(index_env, name):
    upload_file(name, FORMATS[name](), "Pirmā palīdzība")
    rows = chunk_rows(index_env)
    assert rows
    for row in rows:
        head = "Pirmā palīdzība\n" + " > ".join(row.heading_path) + "\n\n"
        assert row.heading_path and row.index_text == head + row.text
    embedded, _ = index_env.gateway.embed_calls[0]
    assert embedded == [row.index_text for row in rows]


@pytest.mark.parametrize("name", [n for n in FORMATS if n != "a.pptx"])
def test_ast07_a_section_is_found_by_a_heading_its_text_never_repeats(index_env, name):
    upload_file(name, FORMATS[name](), "Pirmā palīdzība")
    corpus.upload_and_approve(corpus.DUTY, "public", "Dienests")
    index_env.gateway.fail_embeddings = GatewayError("down")  # keyword search alone
    found = search("žņaugs").json()
    assert titles(search("žņaugs")) == ["Pirmā palīdzība"]
    assert "žņaug" not in found["results"][0]["text"].lower()
    assert found["results"][0]["heading_path"][-1].endswith("Žņaugs")


def test_ast07_the_stored_chunk_text_stays_as_it_was_so_quotes_still_validate(index_env):
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    (row,) = chunk_rows(index_env)
    assert row.text == "Uzliek virs brūces un pievelk, līdz asinis vairs netek."
    index_env.gateway.replies = [quoting("Uzliek")]
    body = ask("kas ir žņaugs?").json()
    assert body["status"] == "answered", body
    assert body["citations"][0]["quote"] == row.text


# --- a title or heading match ranks first ---


def test_rag03_a_heading_match_outranks_a_body_match(index_env):
    corpus.upload_and_approve(BODY_MENTIONS, "public", "Ekipējums")
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    assert titles(search("žņaugs")) == ["Pirmā palīdzība", "Ekipējums"]
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("žņaugs")) == ["Pirmā palīdzība", "Ekipējums"]


def test_rag03_a_document_title_match_outranks_a_body_match(index_env):
    corpus.upload_and_approve(BODY_MENTIONS, "public", "Ekipējums")
    plain = [("h1", "Ievads"), ("p", "Uzliek virs brūces un pievelk, līdz asinis vairs netek.")]
    corpus.upload_and_approve(plain, "public", "Žņaugs")
    assert titles(search("žņaugs")) == ["Žņaugs", "Ekipējums"]
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("žņaugs")) == ["Žņaugs", "Ekipējums"]


def test_rag03_a_heading_outweighs_a_title_and_a_title_outweighs_the_body(index_env):
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    with index_env.engine.connect() as conn:
        vector = conn.execute(text("SELECT tsv_index::text FROM chunks")).scalar_one()
    assert "'žņaugs':" in vector and "'pirmā':" in vector and "'uzliek':" in vector
    weights = {
        word: found
        for word, found in (
            (part.split(":")[0].strip("'"), part.split(":")[1]) for part in vector.split(" ")
        )
    }
    assert weights["žņaugs"].endswith("A") and weights["pirmā"].endswith("B")
    assert weights["uzliek"][-1].isdigit()  # the body carries the default weight


# --- diacritics are optional ---


def test_ast07_a_query_without_diacritics_finds_text_with_them(index_env):
    corpus.upload_and_approve(corpus.BLEEDING, "public", "Asiņošanas kontrole")
    corpus.upload_and_approve(corpus.DUTY, "public", "Dienests")
    index_env.gateway.fail_embeddings = GatewayError("down")
    found = search("znaugs").json()["results"]
    assert found and "Žņaugu uzliek" in found[0]["text"]
    assert "Žņaugu" in found[0]["snippet"]
    assert set(titles(search("asinosanas kontrole"))) == {"Asiņošanas kontrole"}


def test_ast07_a_query_with_diacritics_finds_text_typed_without_them(index_env):
    corpus.upload_and_approve(NO_DIACRITICS, "public", "Piezīmes")
    corpus.upload_and_approve(corpus.DUTY, "public", "Dienests")
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("žņaugs")) == ["Piezīmes"]


def test_rag03_text_as_written_ranks_above_text_that_matches_only_when_folded(index_env):
    corpus.upload_and_approve(NO_DIACRITICS, "public", "Bez garumzīmēm")
    corpus.upload_and_approve(corpus.BLEEDING, "public", "Ar garumzīmēm")
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("žņaugu uzliek"))[0] == "Ar garumzīmēm"


def test_ast07_function_words_typed_without_diacritics_are_still_dropped():
    assert keyword_query("kada ir znauga krasa") == "znaug | kras"
    assert keyword_query("Kāda ir žņauga krāsa?") == "znaug | kras"
    assert keyword_query("Kas ir ZS?") == "zs"
    assert written_keyword_query("Kāda ir žņauga krāsa?") == "žņaug:* | krās:*"


def test_ast07_a_question_without_diacritics_is_answered(index_env):
    corpus.upload_and_approve(corpus.BLEEDING, "public", "Asiņošanas kontrole")
    index_env.gateway.fail_embeddings = GatewayError("down")
    index_env.gateway.replies = [quoting("žņaugu")]
    body = ask("ka lietot znaugu?").json()
    assert body["status"] == "answered", body


# --- SEC-03: better ranking never widens access ---


@pytest.mark.parametrize("query", ["žņaugs", "znaugs", "Slepenais plāns", "slepenais plans"])
def test_sec03_a_restricted_heading_or_title_never_reaches_a_public_caller(index_env, query):
    corpus.upload_and_approve(SECTION, "restricted", "Slepenais plāns")
    corpus.upload_and_approve(corpus.DUTY, "public", "Dienests")
    low = search(query, clearance="public").json()["results"]
    assert "Slepenais plāns" not in [r["document_title"] for r in low]
    assert not any(r["keyword_match"] for r in low)
    high = search(query, clearance="restricted").json()["results"]
    assert high[0]["document_title"] == "Slepenais plāns"
    index_env.gateway.replies = [quoting("Uzliek")]
    refused = ask("kas ir žņaugs?", clearance="public").json()
    assert refused["status"] == "refused" and index_env.gateway.chat_calls == []


def test_sec03_raising_a_documents_level_hides_its_headings_at_once(index_env):
    document_id, _ = corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("žņaugs", clearance="public")) == ["Pirmā palīdzība"]
    with index_env.engine.begin() as conn:  # the document's level alone, as the view reads it
        conn.execute(
            text("UPDATE documents SET classification = 'restricted' WHERE id = :d"),
            {"d": document_id},
        )
    assert titles(search("žņaugs", clearance="public")) == []


# --- the re-index command ---


def test_rag03_reindex_gives_documents_already_uploaded_the_new_index(index_env):
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    corpus.upload_and_approve(corpus.DUTY, "internal", "Dienests")
    forget_the_index(index_env)
    index_env.gateway.embed_calls.clear()
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("žņaugs")) == []  # nothing is indexed
    index_env.gateway.fail_embeddings = None

    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    assert (report.versions, report.chunks, report.failed) == (2, 2, 0)
    for row in chunk_rows(index_env, "index_text, text"):
        assert row.index_text.endswith("\n\n" + row.text) and row.index_text != row.text
    # Each version is embedded as its document's class, from the index text.
    sent = {classification: texts for texts, classification in index_env.gateway.embed_calls}
    assert sent["public"][0].startswith("Pirmā palīdzība\n")
    assert sent["internal"][0].startswith("Dienests\n")
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("žņaugs")) == ["Pirmā palīdzība"]
    assert titles(search("znaugs")) == ["Pirmā palīdzība"]


def test_rag03_reindex_is_safe_to_run_twice(index_env):
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    upload_file("a.pptx", FORMATS["a.pptx"](), "TCCC modulis")
    fresh = index_state(index_env)
    forget_the_index(index_env)
    reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    once = index_state(index_env)
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    assert index_state(index_env) == once == fresh  # the same index an upload builds
    assert (report.versions, report.chunks, report.failed) == (2, len(once), 0)


def test_rag03_reindex_touches_published_versions_only(index_env):
    first = corpus.upload(SECTION, "public", "Pirmā palīdzība")["version"]["id"]
    _, withdrawn = corpus.upload_and_approve(corpus.DUTY, "public", "Dienests")
    assert corpus.owner().post(f"/v1/versions/{withdrawn}/withdraw").status_code == 200
    waiting = corpus.upload(corpus.DEPLOYMENT, "public", "Izvietojums")["version"]["id"]
    corpus.leave_in_review(index_env, waiting)
    with index_env.engine.begin() as conn:
        conn.execute(text("DELETE FROM chunk_embeddings"))
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    assert (report.versions, report.failed) == (1, 0)
    with index_env.engine.connect() as conn:
        embedded = conn.execute(
            text(
                "SELECT DISTINCT c.version_id::text FROM chunk_embeddings e"
                " JOIN chunks c ON c.id = e.chunk_id"
            )
        ).scalars()
        assert list(embedded) == [first]
        statuses = dict(conn.execute(text("SELECT id::text, status FROM document_versions")).all())
    assert statuses == {first: "published", withdrawn: "withdrawn", waiting: "processed"}


def test_rag03_reindex_leaves_a_version_as_it_was_when_the_gateway_fails(index_env):
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    before = index_state(index_env)
    index_env.gateway.fail_embeddings = GatewayError("down")
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings)
    assert (report.versions, report.failed) == (0, 1)
    assert index_state(index_env) == before
    assert reindex.exit_code(report) == 1


def test_rag03_the_command_reports_what_it_did_and_exits_zero(index_env, monkeypatch, capsys):
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    monkeypatch.setattr(reindex, "get_settings", lambda: index_env.settings)
    monkeypatch.setattr(reindex, "get_rw_engine", lambda: index_env.engine)
    monkeypatch.setattr(reindex, "HttpGateway", lambda settings: index_env.gateway)
    assert reindex.main(["--dry-run"]) == 0
    assert (
        "would index 1 versions (1 chunks); chunked again 0; not chunked again 0; skipped 0; failed 0"
        in capsys.readouterr().out
    )
    assert reindex.main([]) == 0
    out = capsys.readouterr().out
    assert (
        "indexed 1 versions (1 chunks); chunked again 0; not chunked again 0; skipped 0; failed 0"
        in out
    )
    assert "embedding model fake-embed-1" in out and "Pirmā" not in out  # ids only, no titles


def test_rag03_the_dry_run_counts_and_changes_nothing(index_env):
    corpus.upload_and_approve(SECTION, "public", "Pirmā palīdzība")
    forget_the_index(index_env)
    before = index_state(index_env)
    index_env.gateway.embed_calls.clear()
    report = reindex.run(index_env.engine, index_env.gateway, index_env.settings, dry_run=True)
    assert (report.versions, report.chunks) == (1, 1)
    assert index_state(index_env) == before and index_env.gateway.embed_calls == []


# --- the migration ---


def test_rag03_the_migration_fills_the_index_of_chunks_that_exist_and_downgrades(pg):
    from alembic import command

    from app import db
    from tests.test_db import alembic_config
    from tests.test_documents_db import seed

    config = alembic_config(pg.url_for("knowledge_rw"))
    command.upgrade(config, "head")
    command.downgrade(config, "publish_lifecycle")
    rw = db.make_engine(pg.url_for("knowledge_rw"))
    ro = db.make_engine(pg.url_for("knowledge_ai_ro"))
    try:
        seed(rw)  # one chunk, text `žņaugs`, in a document titled `Izdomāts`
        with rw.begin() as conn:
            conn.execute(text("UPDATE chunks SET heading_path = '{Asiņošana,Pārsējs}'"))
            columns = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns"
                    " WHERE table_schema = 'knowledge' AND table_name = 'chunks'"
                )
            ).scalars()
            assert not {"index_text", "tsv_index", "tsv_folded", "tsv_stem"} & set(columns)
        command.upgrade(config, "head")
        with rw.connect() as conn:
            row = conn.execute(
                text("SELECT index_text, tsv_index::text AS i, tsv_folded::text AS f FROM chunks")
            ).one()
        assert row.index_text == "Izdomāts\nAsiņošana > Pārsējs\n\nžņaugs"
        assert "'izdomāts':1B" in row.i and "'pārsējs':3A" in row.i and "'žņaugs':4" in row.i
        assert "'izdomats':1B" in row.f and "'parsejs':3A" in row.f and "'znaugs':4" in row.f
        with rw.begin() as conn:
            conn.execute(text("UPDATE document_versions SET status = 'published'"))
        with ro.connect() as conn:  # the AI role still reads the view, and only the view
            assert (
                conn.execute(text("SELECT count(tsv_folded) FROM published_chunks")).scalar() == 1
            )
    finally:
        with rw.begin() as conn:
            conn.execute(text("TRUNCATE chunks, document_versions, documents CASCADE"))
        rw.dispose()
        ro.dispose()
