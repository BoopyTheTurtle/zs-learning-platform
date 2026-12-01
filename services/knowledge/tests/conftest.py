import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.core_client import get_ai_switch
from app.identity import get_access_stamps
from app.main import app
from tests import pg as pg_helper

SECRET = "test-secret-test-secret-test-secret-0123"

# Tests that build Settings from the environment run as a dev deployment.
os.environ.setdefault("KNOWLEDGE_ENV", "dev")
# Rendering needs LibreOffice and takes seconds per file; the render tests switch it on.
os.environ.setdefault("KNOWLEDGE_RENDER_ENABLED", "false")
# The size of the fake gateway's vectors (FakeGateway.DIMENSIONS).
os.environ.setdefault("KNOWLEDGE_EMBEDDING_DIMENSIONS", "256")
# Tests ask far more than 30 questions a minute as one user; the limit tests set their own.
os.environ.setdefault("KNOWLEDGE_SEARCH_RATE_PER_MINUTE", "100000")
os.environ.setdefault("KNOWLEDGE_ANSWER_RATE_PER_MINUTE", "100000")


def make_token(sub: str, *roles: str, **claims) -> str:
    """A valid token: signed with the test secret, with iat and exp."""
    now = int(time.time())
    # Parametrized clients are built at import, long before the last test runs.
    payload = {"sub": sub, "roles": list(roles), "iat": now, "exp": now + 3600, **claims}
    return jwt.encode(payload, SECRET, algorithm="HS256")


class FakeAiSwitch:
    """Core's AI switch, set by the test. On unless a test turns it off."""

    def __init__(self, on: bool = True):
        self.on = on

    def enabled(self) -> bool:
        return self.on


@pytest.fixture(autouse=True)
def ai_switch():
    switch = FakeAiSwitch()
    app.dependency_overrides[get_ai_switch] = lambda: switch
    return switch


class FakeAccessStamps:
    """Core's access-changed stamps, set by the test. Every token is fresh until a test stamps a
    user (`stamps[sub] = epoch seconds`), deactivates one, or takes core away."""

    def __init__(self):
        self.stamps: dict[str, float] = {}
        self.inactive: set[str] = set()
        self.unreachable = False
        self.asked: list[str] = []

    def refuse_stale(self, sub, issued_at):
        from fastapi import HTTPException

        from app.errors import error

        self.asked.append(sub)
        if self.unreachable:
            raise error(503, "access_check_unavailable", "core unreachable")
        if sub in self.inactive:
            raise HTTPException(status_code=401, detail="invalid token")
        if sub in self.stamps and issued_at < self.stamps[sub]:
            raise error(401, "token_stale", "stale")


@pytest.fixture(autouse=True)
def access_stamps():
    stamps = FakeAccessStamps()
    app.dependency_overrides[get_access_stamps] = lambda: stamps
    return stamps


@pytest.fixture(autouse=True)
def fresh_rate_limiter():
    from app.ratelimit import get_rate_limiter

    get_rate_limiter().reset()
    yield


@pytest.fixture(autouse=True)
def settings_override():
    app.dependency_overrides[get_settings] = lambda: Settings(jwt_secret=SECRET)
    yield
    app.dependency_overrides.clear()


@pytest.fixture(scope="session")
def pg():
    """A provisioned Postgres with the real schemas and roles; shared by database tests."""
    with pg_helper.server_url() as admin_url:
        database = pg_helper.provision(admin_url)
        try:
            yield database
        finally:
            pg_helper.teardown(admin_url)


@pytest.fixture
def client_as():
    def factory(sub: str, *roles: str) -> TestClient:
        return TestClient(app, headers={"Authorization": f"Bearer {make_token(sub, *roles)}"})

    return factory


@pytest.fixture(scope="session")
def migrated(pg):
    """The provisioned database with every migration applied, as the stack runs them."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "migrations"))
    config.set_main_option("sqlalchemy.url", pg.url_for("knowledge_rw").replace("%", "%%"))
    command.upgrade(config, "head")
    return pg


@pytest.fixture
def upload_env(migrated, tmp_path):
    """The app wired to the migrated database, a temporary blob directory, a fake gateway, and an
    audit list. An upload embeds its chunks and publishes, so it needs the gateway. Tables start
    empty."""
    from types import SimpleNamespace

    from sqlalchemy import text

    from app.audit import get_audit_sink
    from app.db import make_engine
    from app.gateway import get_gateway
    from app.ingest_jobs import get_kick
    from app.routes_documents import get_engine

    engine = make_engine(migrated.url_for("knowledge_rw"))
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE chunks, document_versions, documents, answer_outcomes, search_events CASCADE"
            )
        )
    settings = Settings(jwt_secret=SECRET, blob_dir=str(tmp_path / "blobs"))
    gateway, sink = FakeGateway(), ListSink()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_gateway] = lambda: gateway
    app.dependency_overrides[get_audit_sink] = lambda: sink
    # An upload wakes the worker. Here the wake runs every queued job to its end in the same call,
    # so a test sees the finished version after its upload (#254). A test of the background
    # itself replaces `get_kick`.
    app.dependency_overrides[get_kick] = lambda: run_queue
    yield SimpleNamespace(
        engine=engine,
        settings=settings,
        blob_dir=tmp_path / "blobs",
        gateway=gateway,
        sink=sink,
    )
    engine.dispose()


def processor_for_overrides():
    """A processor wired to what the test's overrides name: its engine, settings, gateway, and
    audit sink, and the stack's scanner and blob store built from those settings."""
    from app.audit import get_audit_sink
    from app.gateway import get_gateway
    from app.ingest_jobs import Processor
    from app.ingestion.blobstore import build_blob_store
    from app.ingestion.scanner import build_scanner
    from app.routes_documents import get_engine

    found = app.dependency_overrides
    settings = found[get_settings]()
    return Processor(
        found[get_engine](),
        build_scanner(settings),
        build_blob_store(settings),
        found[get_gateway](),
        found[get_audit_sink](),
        settings,
    )


def run_queue(version_id=None) -> None:
    """Run every queued ingestion job now."""
    processor_for_overrides().drain()


@pytest.fixture
def stuck_worker(monkeypatch):
    """Swap the extraction worker for one that sleeps far longer than any test timeout. The
    supervisor must kill it; whether a real worker would have finished in time never matters."""
    from app.ingestion import isolated
    from tests import files

    monkeypatch.setattr(isolated, "worker_argv", lambda fmt, arguments: files.NEVER_FINISHES)


class FakeGateway:
    """A stand-in for the ai-gateway. Embeddings are hashed bags of word stems, so texts that
    share words are close, which is enough to tell dense ranking from keyword ranking."""

    DIMENSIONS = 256
    MODEL = "fake-embed-1"

    def __init__(self):
        self.embed_calls: list[tuple[list[str], str]] = []
        self.chat_calls: list[dict] = []
        self.fail_embeddings: Exception | None = None
        self.replies: list[str] = []  # chat replies, consumed in order; the last repeats
        self.finish_reason = "stop"
        self.chat_error: Exception | None = None
        self.locality = "local"
        self.showcase = False
        self.model = "fake-chat-1"
        self.model_version = "cfg-test"

    def embed(self, texts, classification):
        from app.gateway import Embeddings

        self.embed_calls.append((list(texts), classification))
        if self.fail_embeddings is not None:
            raise self.fail_embeddings
        return Embeddings(self.MODEL, [self.vector(t) for t in texts])

    @classmethod
    def vector(cls, text: str) -> list[float]:
        import hashlib
        import math
        import re

        vec = [0.0] * cls.DIMENSIONS
        for word in re.findall(r"[^\W_]+", text.lower()):
            if len(word) < 4:
                continue
            vec[int(hashlib.sha256(word[:5].encode()).hexdigest(), 16) % cls.DIMENSIONS] += 1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    def chat(self, messages, classification, *, max_tokens, reasoning_effort=None, temperature=0.0):
        from app.gateway import Completion

        self.chat_calls.append(
            {
                "messages": messages,
                "classification": classification,
                "max_tokens": max_tokens,
                "reasoning_effort": reasoning_effort,
            }
        )
        if self.chat_error is not None:
            raise self.chat_error
        reply = self.replies.pop(0) if len(self.replies) > 1 else (self.replies or [""])[0]
        if callable(reply):
            reply = reply(messages)
        return Completion(
            reply,
            self.finish_reason,
            self.locality,
            self.showcase,
            self.model,
            self.model_version,
        )


class ListSink:
    def __init__(self):
        self.events = []

    def emit(self, event):
        self.events.append(event)

    def actions(self) -> list[str]:
        """The version and answer events. Searches (`search.query`) are read from `events`: the
        lifecycle tests search to check the index, and their count is not what they assert."""
        return [e.action for e in self.events if e.action != "search.query"]


@pytest.fixture
def index_env(upload_env, migrated):
    """The upload environment plus a read-only engine for search."""
    from types import SimpleNamespace

    from app.db import make_engine
    from app.routes_index import get_engine as index_engine
    from app.routes_index import get_ro_engine

    ro_engine = make_engine(migrated.url_for("knowledge_ai_ro"))
    app.dependency_overrides[index_engine] = lambda: upload_env.engine
    app.dependency_overrides[get_ro_engine] = lambda: ro_engine
    yield SimpleNamespace(
        engine=upload_env.engine,
        ro_engine=ro_engine,
        gateway=upload_env.gateway,
        sink=upload_env.sink,
        settings=upload_env.settings,
        blob_dir=upload_env.blob_dir,
    )
    ro_engine.dispose()
