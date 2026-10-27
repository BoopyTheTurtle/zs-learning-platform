import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from tests import pg as pg_helper

SECRET = "test-secret-test-secret-test-secret-0123"

# Tests that build Settings from the environment run as a dev deployment.
os.environ.setdefault("KNOWLEDGE_ENV", "dev")


def make_token(sub: str, *roles: str, **claims) -> str:
    """A valid token: signed with the test secret, with iat and exp."""
    now = int(time.time())
    payload = {"sub": sub, "roles": list(roles), "iat": now, "exp": now + 300, **claims}
    return jwt.encode(payload, SECRET, algorithm="HS256")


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
    """The app wired to the migrated database and a temporary blob directory. Tables start empty."""
    from types import SimpleNamespace

    from sqlalchemy import text

    from app.db import make_engine
    from app.routes_documents import get_engine

    engine = make_engine(migrated.url_for("knowledge_rw"))
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE chunks, document_versions, documents CASCADE"))
    settings = Settings(jwt_secret=SECRET, blob_dir=str(tmp_path / "blobs"))
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_engine] = lambda: engine
    yield SimpleNamespace(engine=engine, settings=settings, blob_dir=tmp_path / "blobs")
    engine.dispose()


@pytest.fixture
def stuck_worker(monkeypatch):
    """Swap the extraction worker for one that sleeps far longer than any test timeout. The
    supervisor must kill it; whether a real worker would have finished in time never matters."""
    from app.ingestion import isolated
    from tests import files

    monkeypatch.setattr(isolated, "worker_argv", lambda fmt, arguments: files.NEVER_FINISHES)
