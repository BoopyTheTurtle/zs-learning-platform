"""PRN-07, PRN-08, PRN-09, AUT-07: AI may draft proposals; only humans decide on them."""

import jwt
import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import PASSWORD, SECRET


def test_login_issues_token_with_roles_and_clearance():
    response = TestClient(app).post(
        "/v1/auth/login", json={"username": "owner1", "password": PASSWORD}
    )
    claims = jwt.decode(response.json()["access_token"], SECRET, algorithms=["HS256"])
    assert claims["roles"] == ["content_owner"]
    assert claims["clearance"] == "restricted"


def test_login_rejects_bad_password():
    response = TestClient(app).post("/v1/auth/login", json={"username": "owner1", "password": "x"})
    assert response.status_code == 401


def test_me_returns_principal(client_as):
    body = client_as("learner1", "learner").get("/v1/me").json()
    assert body["sub"] == "learner1"
    assert body["roles"] == ["learner"]


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_ai_service_cannot_decide_on_proposals(client_as, action):
    client = client_as("service:ai", "ai_service")
    assert client.post(f"/v1/proposals/p1/{action}").status_code == 403


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_learner_cannot_decide_on_proposals(client_as, action):
    assert client_as("learner1", "learner").post(f"/v1/proposals/p1/{action}").status_code == 403


def test_ai_service_may_create_a_draft(client_as):
    response = client_as("service:ai", "ai_service").post("/v1/proposals")
    assert response.status_code == 501  # authorized; logic not built yet


def test_content_owner_may_approve(client_as):
    response = client_as("owner1", "content_owner").post("/v1/proposals/p1/approve")
    assert response.status_code == 501  # authorized; logic not built yet
