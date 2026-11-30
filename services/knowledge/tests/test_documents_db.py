"""PRN-07, ADR-0003, DOC-05: the document tables exist, the AI read path can read but not write
them, and the migration history keeps one head."""

import uuid

import pytest
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app import db, tables  # noqa: F401  (tables registers on the shared metadata)
from tests.test_db import alembic_config


def test_the_migration_history_has_one_head_chained_from_the_baseline(pg):
    script = ScriptDirectory.from_config(alembic_config(pg.url_for("knowledge_rw")))
    assert len(script.get_heads()) == 1  # two branches mean two sessions added a migration
    chain = [(rev.revision, rev.down_revision) for rev in script.walk_revisions()]
    assert chain[-1] == ("0001", None)
    assert all(isinstance(down, str) for _, down in chain[:-1])  # linear: one parent each


def test_migrations_match_the_table_definitions(migrated):
    """Same tables, columns, and nullability in the database as in app/tables.py."""
    engine = db.make_engine(migrated.url_for("knowledge_rw"))
    try:
        inspector = inspect(engine)
        for table in db.metadata.tables.values():
            reflected = {
                c["name"]: c["nullable"] for c in inspector.get_columns(table.name, db.SCHEMA)
            }
            declared = {c.name: c.nullable for c in table.columns}
            assert reflected == declared, table.name
    finally:
        engine.dispose()


def seed(engine) -> uuid.UUID:
    document, version = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE chunks, document_versions, documents CASCADE"))
        conn.execute(
            text(
                "INSERT INTO documents (id, title, classification, language, created_by)"
                " VALUES (:d, 'Izdomāts', 'public', 'lv', 'u1')"
            ),
            {"d": document},
        )
        conn.execute(
            text(
                "INSERT INTO document_versions (id, document_id, version_number, status, filename,"
                " format, size_bytes, sha256, language, chunk_count, scanner, blob_key,"
                " stage_times, created_by) VALUES (:v, :d, 1, 'processed', 'a.txt', 'txt', 1,"
                " 'abc', 'lv', 1, 'eicar-stub', 'k', '{}', 'u1')"
            ),
            {"v": version, "d": document},
        )
        conn.execute(
            text(
                "INSERT INTO chunks (id, version_id, document_id, ordinal, text, section_index,"
                " heading_path, language, classification, source_sha256, token_estimate)"
                " VALUES (gen_random_uuid(), :v, :d, 0, 'žņaugs', 1, '{}', 'lv', 'public',"
                " 'abc', 2)"
            ),
            {"v": version, "d": document},
        )
    return document


@pytest.mark.parametrize("table", ["documents", "document_versions", "chunks"])
def test_the_read_only_role_cannot_select_the_document_tables(migrated, table):
    """Ticket 33: the AI role reads the view of published chunks and nothing else."""
    rw = db.make_engine(migrated.url_for("knowledge_rw"))
    ro = db.make_engine(migrated.url_for("knowledge_ai_ro"))
    try:
        seed(rw)
        with pytest.raises(ProgrammingError, match="permission denied"):
            with ro.connect() as conn:
                conn.execute(text(f"SELECT count(*) FROM {table}"))
    finally:
        rw.dispose()
        ro.dispose()


def test_doc07_the_view_shows_a_chunk_only_while_its_version_is_published(migrated):
    rw = db.make_engine(migrated.url_for("knowledge_rw"))
    ro = db.make_engine(migrated.url_for("knowledge_ai_ro"))
    try:
        seed(rw)
        count = text("SELECT count(*) FROM published_chunks")
        with ro.connect() as conn:
            assert conn.execute(count).scalar_one() == 0
        for status in ("published", "superseded", "withdrawn", "processed", "uploaded"):
            with rw.begin() as conn:
                conn.execute(text("UPDATE document_versions SET status = :s"), {"s": status})
            with ro.connect() as conn:
                assert conn.execute(count).scalar_one() == (1 if status == "published" else 0)
    finally:
        rw.dispose()
        ro.dispose()


def test_migration_0003_downgrades_and_upgrades_again(pg):
    """A downgrade restores the grants of 0002 and drops what 0003 added; an upgrade redoes it."""
    from alembic import command

    config = alembic_config(pg.url_for("knowledge_rw"))
    command.upgrade(config, "head")
    command.downgrade(config, "0002")
    rw = db.make_engine(pg.url_for("knowledge_rw"))
    ro = db.make_engine(pg.url_for("knowledge_ai_ro"))
    try:
        with ro.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM chunks")).scalar_one() >= 0
        inspector = inspect(rw)
        assert "chunk_embeddings" not in inspector.get_table_names(db.SCHEMA)
        assert "tsv" not in {c["name"] for c in inspector.get_columns("chunks", db.SCHEMA)}
    finally:
        rw.dispose()
        ro.dispose()
    command.upgrade(config, "head")
    ro = db.make_engine(pg.url_for("knowledge_ai_ro"))
    try:
        with pytest.raises(ProgrammingError, match="permission denied"):
            with ro.connect() as conn:
                conn.execute(text("SELECT count(*) FROM chunks"))
        with ro.connect() as conn:
            conn.execute(text("SELECT count(*) FROM published_chunks"))
    finally:
        ro.dispose()


def test_doc07_the_publish_lifecycle_migration_maps_the_old_statuses(pg):
    """Approved becomes published, revoked and rejected become withdrawn, a version that waited in
    review becomes processed, and a downgrade maps them back."""
    from alembic import command

    config = alembic_config(pg.url_for("knowledge_rw"))
    command.upgrade(config, "head")
    command.downgrade(config, "0005")
    rw = db.make_engine(pg.url_for("knowledge_rw"))
    try:
        document = uuid.uuid4()
        with rw.begin() as conn:
            conn.execute(text("TRUNCATE chunks, document_versions, documents CASCADE"))
            conn.execute(
                text(
                    "INSERT INTO documents (id, title, classification, language, created_by)"
                    " VALUES (:d, 'Izdomāts', 'public', 'lv', 'u1')"
                ),
                {"d": document},
            )
            for number, status in enumerate(
                ("approved", "revoked", "rejected", "in_review", "extracted", "superseded"), 1
            ):
                rejected = (
                    ", now(), 'u2', 'duplicate'" if status == "rejected" else ", NULL, NULL, NULL"
                )
                conn.execute(
                    text(
                        "INSERT INTO document_versions (id, document_id, version_number, status,"
                        " filename, format, size_bytes, sha256, language, chunk_count, scanner,"
                        " blob_key, stage_times, created_by, approved_by, revoked_by, rejected_at,"
                        " rejected_by, reject_reason) SELECT gen_random_uuid(), :d, :n, :s, 'a',"
                        " 'txt', 1, :h, 'lv', 1, 's', 'k', '{}', 'u1', 'owner', 'owner'"
                        f"{rejected}"
                    ),
                    {"d": document, "n": number, "s": status, "h": f"h{number}"},
                )
        command.upgrade(config, "head")
        with rw.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT version_number, status, published_by, withdrawn_by"
                    " FROM document_versions ORDER BY version_number"
                )
            ).all()
        assert [(r.status) for r in rows] == [
            "published",
            "withdrawn",
            "withdrawn",
            "processed",
            "processed",
            "superseded",
        ]
        assert rows[0].published_by == "owner" and rows[1].withdrawn_by == "owner"
        assert rows[2].withdrawn_by == "u2"
        command.downgrade(config, "0005")
        with rw.connect() as conn:
            old = (
                conn.execute(text("SELECT status FROM document_versions ORDER BY version_number"))
                .scalars()
                .all()
            )
        assert old == ["approved", "revoked", "rejected", "in_review", "in_review", "superseded"]
    finally:
        command.upgrade(config, "head")
        rw.dispose()


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO documents (id, title, classification, language, created_by)"
        " VALUES (gen_random_uuid(), 'x', 'public', 'lv', 'ai')",
        "UPDATE document_versions SET status = 'published'",
        "UPDATE chunks SET classification = 'public'",
        "DELETE FROM chunks",
        "TRUNCATE document_versions CASCADE",
    ],
)
def test_the_read_only_role_cannot_change_the_document_tables(migrated, statement):
    rw = db.make_engine(migrated.url_for("knowledge_rw"))
    ro = db.make_engine(migrated.url_for("knowledge_ai_ro"))
    try:
        seed(rw)
        with pytest.raises(ProgrammingError, match="permission denied"):
            with ro.begin() as conn:
                conn.execute(text(statement))
        with rw.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM chunks")).scalar_one() == 1
            status = conn.execute(text("SELECT status FROM document_versions")).scalar_one()
            assert status == "processed"
    finally:
        rw.dispose()
        ro.dispose()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE documents SET classification = 'secret'",
        "UPDATE document_versions SET status = 'searchable'",
        "UPDATE document_versions SET format = 'exe'",
        "UPDATE document_versions SET version_number = 0",
        "UPDATE document_versions SET text_source = 'guess'",
        "UPDATE document_versions SET text_source = 'ocr'",  # OCR text names its engine
        "UPDATE document_versions SET ocr_engine = 'x'",  # and only OCR text does
        "UPDATE chunks SET classification = 'classified'",
        "INSERT INTO document_versions (id, document_id, version_number, status, filename,"
        " format, size_bytes, sha256, language, chunk_count, scanner, blob_key, stage_times,"
        " created_by) SELECT gen_random_uuid(), document_id, 2, 'processed', 'a', 'txt', 1,"
        " sha256, 'lv', 1, 's', 'k', '{}', 'u' FROM document_versions",
    ],
)
def test_the_database_enforces_its_own_rules(migrated, statement):
    rw = db.make_engine(migrated.url_for("knowledge_rw"))
    try:
        seed(rw)
        with pytest.raises(IntegrityError):
            with rw.begin() as conn:
                conn.execute(text(statement))
    finally:
        rw.dispose()


def test_deleting_a_version_removes_its_chunks(migrated):
    rw = db.make_engine(migrated.url_for("knowledge_rw"))
    try:
        seed(rw)
        with rw.begin() as conn:
            conn.execute(text("DELETE FROM document_versions"))
            assert conn.execute(text("SELECT count(*) FROM chunks")).scalar_one() == 0
    finally:
        rw.dispose()
