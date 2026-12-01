"""NFR-01, RAG-07, SEC-03 (#253): embeddings sit in a table per embedding configuration with a
fixed dimension and an approximate index; the dense statement uses the index; a low-clearance
caller still gets a full page; a command builds a new model's table and switches to it.
Synthetic text only (ADR-0008)."""

import random
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from app import embedding_store, search
from app.access import reach
from app.gateway import Embeddings, GatewayError, get_gateway
from app.identity import Principal
from app.main import app
from app.tools import embeddings as embeddings_tool
from tests import corpus, files
from tests.conftest import FakeGateway
from tests.corpus import BLEEDING, DEPLOYMENT, DUTY, as_user
from tests.corpus import search as search_api

# Many restricted chunks and few public ones: a filter applied after the index's limit would
# leave a public caller with a short page.
SEEDED = {"restricted": 1800, "internal": 100, "public": 100}
WORDS = 200
PER_CHUNK = 20


class SwappedGateway(FakeGateway):
    """The gateway after the operator points it at another embedding model."""

    DIMENSIONS = 128
    MODEL = "fake-embed-2"


def vocabulary(rng: random.Random) -> list[str]:
    letters = "abcdeghijklmnoprstuvz"
    return ["".join(rng.choice(letters) for _ in range(rng.randint(6, 9))) for _ in range(WORDS)]


def active(env) -> embedding_store.EmbeddingConfig:
    with env.engine.connect() as conn:
        config = embedding_store.active_config(conn)
    assert config is not None
    return config


def seed(env) -> list[str]:
    """Upload one document per classification, then add synthetic chunks with their vectors to
    each, as the published version's chunks. Returns the seeded texts."""
    rng = random.Random(253)
    words = vocabulary(rng)
    owners = {
        "public": corpus.upload(BLEEDING, "public", "Publisks")["version"],
        "internal": corpus.upload(DUTY, "internal", "Iekšējs")["version"],
        "restricted": corpus.upload(DEPLOYMENT, "restricted", "Ierobežots")["version"],
    }
    texts: list[str] = []
    with env.engine.begin() as conn:
        for classification, n in SEEDED.items():
            version = owners[classification]
            rows = []
            for i in range(n):
                body = " ".join(rng.sample(words, PER_CHUNK))
                rows.append(
                    {
                        "id": uuid.uuid4(),
                        "v": version["id"],
                        "d": version["document_id"],
                        "o": 1000 + i,
                        "t": body,
                        "c": classification,
                    }
                )
                texts.append(body)
            conn.execute(
                text(
                    "INSERT INTO chunks (id, version_id, document_id, ordinal, text,"
                    " section_index, heading_path, language, classification, source_sha256,"
                    " token_estimate)"
                    " VALUES (:id, :v, :d, :o, :t, 1, '{}', 'lv', :c, 'seed', 10)"
                ),
                rows,
            )
            embedding_store.store(
                conn,
                [row["id"] for row in rows],
                [FakeGateway.vector(row["t"]) for row in rows],
                FakeGateway.MODEL,
            )
        conn.execute(text(f"ANALYZE {embedding_store.active_config(conn).table}"))
    return texts


def query_vector(texts: list[str], number: int) -> list[float]:
    """A query near several seeded chunks: words of three of them."""
    rng = random.Random(number)
    picked = rng.sample(texts, 3)
    return FakeGateway.vector(" ".join(" ".join(t.split()[:6]) for t in picked))


def plan(conn, sql: str, params: dict) -> str:
    return "\n".join(conn.execute(text("EXPLAIN " + sql), params).scalars())


# --- NFR-01: the dense statement uses the index ---


def test_nfr01_the_dense_statement_uses_the_approximate_index_on_a_seeded_corpus(index_env):
    texts = seed(index_env)
    table = active(index_env).table
    vector = embedding_store.vector_literal(query_vector(texts, 1))
    allowed = reach(Principal("learner1", frozenset({"learner"}), "public"))
    with index_env.ro_engine.connect() as conn:
        # On 2,000 rows a sequential scan costs about as little as the index, and pgvector
        # versions weigh the two differently. Taking the sequential scan off the table shows
        # what matters on every version: the index serves the statement as written.
        conn.execute(text("SET LOCAL enable_seqscan = off"))
        nearest = plan(conn, search.NEAREST_SQL, {"q": vector, "m": 80})
        exact = plan(
            conn,
            search.exact_sql(allowed),
            {**allowed.params, "q": vector, "doc": None, "n": 20},
        )
    assert f"Index Scan using ix_{table}_hnsw" in nearest, nearest
    assert "hnsw" not in exact  # the comparison below is against a true exact scan


# --- RAG-07, SEC-03: the index gives the exact scan's results, at every clearance ---


@pytest.mark.parametrize("clearance", ["public", "restricted"])
def test_rag07_sec03_the_index_returns_the_exact_scans_top_results(
    index_env, clearance, monkeypatch
):
    texts = seed(index_env)
    exact_ranking = search.exact_ranking
    # The answer must come from the index, not from the exact scan it falls back to.
    monkeypatch.setattr(search, "exact_ranking", lambda *a, **k: pytest.fail("exact scan used"))
    allowed = reach(Principal("learner1", frozenset({"learner"}), clearance))
    limit = 20
    with index_env.ro_engine.connect() as conn:
        for number in range(3):
            query = query_vector(texts, number)
            found = search.dense_ranking(
                conn, Embeddings(FakeGateway.MODEL, [query]), allowed=allowed, limit=limit
            )
            exact = exact_ranking(
                conn, embedding_store.vector_literal(query), allowed=allowed, limit=limit
            )
            assert len(found) == limit  # a full page, also for the public caller
            assert [round(s, 6) for _, s in found] == [round(s, 6) for _, s in exact]
            # Chunks tied at the last place may differ; every chunk above it is the same.
            last = round(exact[-1][1], 6)
            assert {c for c, s in found if round(s, 6) > last} == {
                c for c, s in exact if round(s, 6) > last
            }


def test_sec03_a_public_caller_gets_a_full_page_of_public_passages_through_search(index_env):
    texts = seed(index_env)
    index_env.gateway.vector = lambda _text: query_vector(texts, 7)  # the query lands near seeds
    response = search_api("vārdi, kas neatbilst nevienam", clearance="public", top_k=10)
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert len(results) == 10
    assert {r["classification"] for r in results} == {"public"}


def test_sec03_the_ai_role_reads_the_alias_and_the_registry_but_no_embedding_table(index_env):
    corpus.upload(BLEEDING)
    table = active(index_env).table
    with index_env.ro_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM active_embeddings")).scalar_one() >= 1
        assert conn.execute(text("SELECT count(*) FROM embedding_configs")).scalar_one() >= 1
    with pytest.raises(ProgrammingError, match="permission denied"):
        with index_env.ro_engine.connect() as conn:
            conn.execute(text(f"SELECT count(*) FROM {table}"))
    for statement in (
        "DELETE FROM active_embeddings",
        "UPDATE embedding_configs SET status = 'retired'",
    ):
        with pytest.raises(ProgrammingError, match="permission denied"):
            with index_env.ro_engine.begin() as conn:
                conn.execute(text(statement))


# --- RAG-07: a fixed dimension, from configuration ---


def test_rag07_the_table_has_the_configured_fixed_dimension(index_env):
    corpus.upload(BLEEDING)
    config = active(index_env)
    assert (config.model_id, config.dimensions) == (FakeGateway.MODEL, 256)
    with index_env.engine.connect() as conn:
        column = conn.execute(
            text(
                "SELECT format_type(atttypid, atttypmod) FROM pg_attribute"
                " WHERE attrelid = CAST(:t AS regclass) AND attname = 'embedding'"
            ),
            {"t": f"knowledge.{config.table}"},
        ).scalar_one()
    assert column == "public.vector(256)"


def failed_code(response) -> str:
    """The code of the stage that failed in the ingestion an upload started (#254)."""
    ingestion = response.json()["version"]["ingestion"]
    assert ingestion["state"] == "failed", ingestion
    stage = next(s for s in ingestion["stages"] if s["status"] == "failed")
    assert stage["stage"] == "index"
    return stage["error"]["code"]


def test_rag07_a_vector_of_another_size_is_refused_not_cut(index_env):
    index_env.settings.embedding_dimensions = 128  # the gateway's model returns 256
    response = as_user("instructor").post(
        "/v1/documents",
        data={"classification": "public", "title": "Dokuments"},
        files={"file": ("a.txt", files.make_txt(DUTY))},
    )
    assert response.status_code == 202
    assert failed_code(response) == "embedding_unavailable"
    with index_env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM chunks")).scalar_one() == 0


def test_rag07_a_table_refuses_a_vector_of_another_size(index_env):
    corpus.upload(BLEEDING)
    with pytest.raises(Exception, match="dimensions"):
        with index_env.engine.begin() as conn:
            chunk = conn.execute(text("SELECT id FROM chunks LIMIT 1")).scalar_one()
            config = embedding_store.write_target(conn, FakeGateway.MODEL, 256)
            conn.execute(
                text(
                    f"UPDATE {config.table} SET embedding = CAST(:e AS public.vector)"
                    " WHERE chunk_id = :id"
                ),
                {"e": embedding_store.vector_literal([0.5] * 128), "id": chunk},
            )


# --- RAG-07: a model swap builds a new table and switches the alias ---


@pytest.fixture
def swap(index_env):
    """A function that points the gateway at another model and size, as the operator does;
    afterwards, back to the fake model's table, so later tests find it active."""
    swapped = SwappedGateway()

    def do_swap() -> SwappedGateway:
        app.dependency_overrides[get_gateway] = lambda: swapped
        index_env.settings.embedding_dimensions = SwappedGateway.DIMENSIONS
        return swapped

    yield do_swap
    app.dependency_overrides[get_gateway] = lambda: index_env.gateway
    index_env.settings.embedding_dimensions = FakeGateway.DIMENSIONS
    embeddings_tool.run(index_env.engine, index_env.gateway, index_env.settings)
    assert active(index_env).model_id == FakeGateway.MODEL


def test_rag07_after_a_model_swap_uploads_wait_for_the_new_table_and_search_uses_keywords(
    index_env, swap
):
    corpus.upload(BLEEDING, title="Pirmā palīdzība")
    swap()
    refused = as_user("instructor").post(
        "/v1/documents",
        data={"classification": "public", "title": "Cits"},
        files={"file": ("b.txt", files.make_txt(DUTY))},
    )
    assert refused.status_code == 202
    assert failed_code(refused) == "embedding_unavailable"
    found = search_api("žņaugs")
    assert found.status_code == 200
    assert found.json()["mode"] == "hybrid"  # the query was embedded, by the new model
    assert any("Žņaugu" in r["text"] for r in found.json()["results"])
    assert all(r["dense_similarity"] is None for r in found.json()["results"])


def test_rag07_the_command_builds_the_new_models_table_and_switches_to_it(index_env, swap):
    corpus.upload(BLEEDING, title="Pirmā palīdzība")
    corpus.upload(DUTY, "internal", "Dienests")
    old = active(index_env)
    with index_env.engine.connect() as conn:
        chunks = conn.execute(text("SELECT count(*) FROM chunks")).scalar_one()
    gateway = swap()

    dry = embeddings_tool.run(index_env.engine, gateway, index_env.settings, dry_run=True)
    assert (dry.chunks, dry.versions, dry.switched) == (chunks, 2, False)
    assert active(index_env) == old

    report = embeddings_tool.run(index_env.engine, gateway, index_env.settings)
    assert (report.model, report.dimensions) == (SwappedGateway.MODEL, 128)
    assert (report.chunks, report.failed, report.switched) == (chunks, 0, True)
    new = active(index_env)
    assert (new.model_id, new.dimensions) == (SwappedGateway.MODEL, 128)
    with index_env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM active_embeddings")).scalar_one() == chunks
        assert conn.execute(text("SELECT to_regclass(:t)"), {"t": old.table}).scalar() is None
        status = conn.execute(
            text("SELECT status FROM embedding_configs WHERE id = :id"), {"id": old.id}
        ).scalar_one()
    assert status == "retired"
    # Each version went to the gateway under its own classification.
    assert {c for _, c in gateway.embed_calls} == {"public", "internal"}

    results = search_api("žņaugs").json()["results"]
    assert any(r["dense_similarity"] is not None for r in results)
    uploaded = corpus.upload(DEPLOYMENT, "restricted", "Izvietojums")
    assert uploaded["version"]["status"] == "published"

    again = embeddings_tool.run(index_env.engine, gateway, index_env.settings)
    assert (again.chunks, again.switched) == (0, False)  # safe to repeat


def test_rag07_the_command_refuses_a_model_of_another_size_than_configured(index_env, swap):
    corpus.upload(BLEEDING)
    gateway = swap()
    index_env.settings.embedding_dimensions = 64
    report = embeddings_tool.run(index_env.engine, gateway, index_env.settings)
    assert "64" in report.error and "128" in report.error
    assert embeddings_tool.exit_code(report) == 1
    assert active(index_env).model_id == FakeGateway.MODEL
    index_env.settings.embedding_dimensions = SwappedGateway.DIMENSIONS


def test_rag07_a_failed_version_stops_the_switch(index_env, swap):
    corpus.upload(BLEEDING)
    gateway = swap()

    def refuse_after_probe(texts, classification):
        if classification != "public" or texts != [embeddings_tool.PROBE]:
            raise GatewayError("down")
        return FakeGateway.embed(gateway, texts, classification)

    gateway.embed = refuse_after_probe
    report = embeddings_tool.run(index_env.engine, gateway, index_env.settings)
    assert (report.failed, report.switched) == (1, False)
    assert embeddings_tool.exit_code(report) == 1
    assert active(index_env).model_id == FakeGateway.MODEL


# --- RAG-07: the migration on a populated database ---


def test_rag07_the_migration_keeps_the_vectors_search_used_on_a_populated_database(
    index_env, migrated, capsys
):
    from alembic import command

    from tests.test_db import alembic_config

    corpus.upload(BLEEDING, title="Pirmā palīdzība")
    corpus.upload(DUTY, "internal", "Dienests")
    config = alembic_config(migrated.url_for("knowledge_rw"))
    command.downgrade(config, "audience")
    # As before #253: one table holds every model's vectors, of no fixed size.
    with index_env.engine.begin() as conn:
        total = conn.execute(text("SELECT count(*) FROM chunk_embeddings")).scalar_one()
        other = conn.execute(text("SELECT chunk_id FROM chunk_embeddings LIMIT 1")).scalar_one()
        conn.execute(
            text(
                "UPDATE chunk_embeddings SET model_id = 'old-embed', dimensions = 3,"
                " embedding = CAST('[1,0,0]' AS public.vector) WHERE chunk_id = :c"
            ),
            {"c": other},
        )
    capsys.readouterr()
    command.upgrade(config, "head")
    printed = capsys.readouterr().out
    index_env.engine.dispose()
    index_env.ro_engine.dispose()

    assert f"kept {total - 1} embeddings of 'fake-embed-1' (256 dimensions)" in printed
    assert "dropped 1 of other models" in printed
    kept = active(index_env)
    assert (kept.model_id, kept.dimensions) == (FakeGateway.MODEL, 256)
    with index_env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM active_embeddings")).scalar_one() == (
            total - 1
        )
        indexes = conn.execute(
            text("SELECT indexdef FROM pg_indexes WHERE tablename = :t"), {"t": kept.table}
        ).scalars()
        assert any("USING hnsw" in d for d in indexes)
    results = search_api("žņaugs").json()["results"]
    assert any(r["dense_similarity"] is not None for r in results)

    # The command fills the one gap and switches nothing: the model is the active one.
    report = embeddings_tool.run(index_env.engine, index_env.gateway, index_env.settings)
    assert (report.chunks, report.failed, report.switched) == (1, 0, False)
    with index_env.engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM active_embeddings")).scalar_one() == total
