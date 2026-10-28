"""PRN-07 / PRN-09: the AI service principal can read but never curate the knowledge base."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_health_is_open():
    assert TestClient(app).get("/health").json() == {"status": "ok"}


def test_protected_routes_need_a_token():
    assert TestClient(app).post("/v1/search", json={"query": "x"}).status_code == 401


@pytest.mark.parametrize("path", ["/v1/versions/v1/approve", "/v1/versions/v1/revoke"])
def test_ai_service_cannot_approve_or_revoke(client_as, path):
    assert client_as("service:ai", "ai_service").post(path).status_code == 403


@pytest.mark.parametrize("path", ["/v1/versions/v1/approve", "/v1/versions/v1/revoke"])
def test_learner_cannot_approve_or_revoke(client_as, path):
    assert client_as("learner1", "learner").post(path).status_code == 403


def test_a_service_principal_cannot_curate_even_with_a_curator_role(client_as):
    for path in ("approve", "revoke"):
        response = client_as("service:ai", "content_owner").post(f"/v1/versions/v1/{path}")
        assert response.status_code == 403
