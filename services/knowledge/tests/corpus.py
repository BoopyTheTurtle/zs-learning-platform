"""A small invented Latvian corpus and helpers to upload, approve, and search it through the API.
Synthetic text only (ADR-0008)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from tests import files
from tests.conftest import make_token

BLEEDING = [
    ("h1", "Asiņošanas kontrole"),
    ("h2", "Žņaugs"),
    ("p", "Žņaugu uzliek virs brūces un pievelk, līdz asiņošana apstājas."),
    ("h2", "Spiedošais pārsējs"),
    ("p", "Spiedošo pārsēju uzliek uz brūces un cieši pārsien."),
]
DUTY = [
    ("h1", "Dienesta kārtība"),
    ("h2", "Sardzes maiņa"),
    ("p", "Sardzes maiņa notiek sešos no rīta, un maiņas pieņemšanas aktu paraksta abi sargi."),
]
DEPLOYMENT = [
    ("h1", "Izvietojums"),
    ("h2", "Nometnes"),
    ("p", "Izdomātajā plānā ir četras nometnes kalnos, un katrai ir sava radiosakaru frekvence."),
]


def as_user(*roles, clearance="restricted", sub="u1") -> TestClient:
    token = make_token(sub, *roles, clearance=clearance)
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def upload(items, classification="public", title="Dokuments", document_id=None, name="a.txt"):
    client = as_user("instructor", sub="instr1")
    data = files.make_txt(items)
    form = {"classification": classification}
    if document_id is None:
        response = client.post(
            "/v1/documents", data={**form, "title": title}, files={"file": (name, data)}
        )
    else:
        response = client.post(
            f"/v1/documents/{document_id}/versions", data=form, files={"file": (name, data)}
        )
    assert response.status_code == 202, response.text
    return response.json()


def owner(clearance="restricted") -> TestClient:
    return as_user("content_owner", clearance=clearance, sub="owner1")


def approve(version_id, client=None):
    return (client or owner()).post(f"/v1/versions/{version_id}/approve")


def leave_in_review(env, version_id=None):
    """Put a published version (every one, when none is named) back to how it waited before upload
    published: `processed`, with its chunks and no embeddings. Only a version from before that
    change looks like this."""
    with env.engine.begin() as conn:
        conn.execute(text("DELETE FROM active_embeddings"))
        conn.execute(
            text(
                "UPDATE document_versions SET status = 'processed'"
                " WHERE CAST(:v AS uuid) IS NULL OR id = CAST(:v AS uuid)"
            ),
            {"v": version_id},
        )
        # A version from before background ingestion (#254) has no job.
        conn.execute(
            text(
                "DELETE FROM version_ingestion"
                " WHERE CAST(:v AS uuid) IS NULL OR version_id = CAST(:v AS uuid)"
            ),
            {"v": version_id},
        )


def upload_and_approve(items, classification="public", title="Dokuments", document_id=None):
    result = upload(items, classification, title, document_id)
    version_id = result["version"]["id"]
    response = approve(version_id)
    assert response.status_code == 200, response.text
    return result["document"]["id"], version_id


def search(query, clearance="restricted", top_k=5, roles=("learner",), **body):
    client = as_user(*roles, clearance=clearance, sub="learner1")
    return client.post("/v1/search", json={"query": query, "top_k": top_k, **body})


def texts(response) -> list[str]:
    return [r["text"] for r in response.json()["results"]]


def new_id() -> str:
    return str(uuid.uuid4())
