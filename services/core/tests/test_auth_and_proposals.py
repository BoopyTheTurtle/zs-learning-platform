"""PRN-07, PRN-08, PRN-09, AUT-07: AI may draft proposals; only humans decide on them."""

from uuid import uuid4

import pytest

# Every route reads the caller's access stamp from the database (#251).
pytestmark = pytest.mark.usefixtures("db_app")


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


def test_ai_service_may_create_a_draft(db_app, client_as):
    body = {"kind": "question", "module_id": str(uuid4()), "question": {}, "generation": {}}
    response = client_as("service:ai", "ai_service").post("/v1/proposals", json=body)
    assert response.status_code == 501  # authorized; the question kind is built with #102


def test_content_owner_may_approve(db_app, client_as):
    response = client_as("owner1", "content_owner").post(f"/v1/proposals/{uuid4()}/approve")
    assert response.status_code == 404  # authorized; no such proposal
