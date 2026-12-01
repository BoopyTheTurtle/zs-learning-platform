"""Shared fixtures and helpers for the course, module, proposal, and progress tests."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.knowledge_client import (
    KnowledgeUnavailable,
    UnknownDocument,
    get_knowledge_catalog,
    pick_version,
)
from app.seed import ALPHA, DEMO_USERS

ID = {u.username: u.id for u in DEMO_USERS}
DOC = uuid4()
OLD_VERSION, CURRENT_VERSION = uuid4(), uuid4()
OTHER_DOC, OTHER_VERSION = uuid4(), uuid4()
PAGES = 3


def version(doc: UUID, version_id: UUID, status: str, pages: int = PAGES) -> dict:
    return {
        "id": str(version_id),
        "document_id": str(doc),
        "status": status,
        "page_count": pages,
    }


class FakeCatalog:
    """Stands in for the knowledge service: DOC has a superseded and a current version."""

    def __init__(self) -> None:
        self.unavailable = False
        self.calls: list[tuple[str, UUID, UUID | None]] = []
        self.documents = {
            DOC: [
                version(DOC, CURRENT_VERSION, "published"),
                version(DOC, OLD_VERSION, "superseded"),
            ],
            OTHER_DOC: [version(OTHER_DOC, OTHER_VERSION, "published", pages=5)],
        }

    def resolve(self, token, document_id, version_id):
        self.calls.append((token, document_id, version_id))
        if self.unavailable:
            raise KnowledgeUnavailable
        if document_id not in self.documents:
            raise UnknownDocument
        return pick_version(self.documents[document_id], document_id, version_id)


@pytest.fixture
def catalog(db_app):
    fake = FakeCatalog()
    db_app.dependency_overrides[get_knowledge_catalog] = lambda: fake
    return fake


@pytest.fixture(autouse=True)
def empty_courses(core_engine):
    """Each test starts with no courses; the cascade clears modules, progress, and proposals."""
    with core_engine.begin() as conn:
        conn.execute(text("DELETE FROM core.learning_courses"))
    yield


def make_course(client, groups=(ALPHA,), **fields):
    body = {
        "title": {"lv": "Pirmā palīdzība", "en": "First aid"},
        "safety_critical": False,
        "group_ids": list(groups),
        **fields,
    }
    response = client.post("/v1/courses", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def add_module(client, course_id, document_id=DOC, **fields):
    body = {"title": {"lv": "Modulis", "en": "Module"}, "document_id": str(document_id), **fields}
    response = client.post(f"/v1/courses/{course_id}/modules", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def approve_a_question(instructor, owner, module):
    """Publication needs an approved question in every module; write and approve one."""
    source = {"document_id": module["document_id"], "version_id": module["version_id"]}
    source["page"] = module.get("first_page") or 1
    body = {
        "type": "free_text",
        "text": {"lv": "Jautājums"},
        "explanation": {"lv": "Skaidrojums"},
        "expected_points": [{"lv": "Punkts"}],
        "source": source,
    }
    written = instructor.post(f"/v1/modules/{module['id']}/questions", json=body)
    assert written.status_code == 201, written.text
    approved = owner.post(f"/v1/proposals/{written.json()['proposal_id']}/approve")
    assert approved.status_code == 200, approved.text


def publish(instructor, owner, course_id, questions=True):
    if questions:
        for module in instructor.get(f"/v1/courses/{course_id}").json()["modules"]:
            approve_a_question(instructor, owner, module)
    proposal = instructor.post(
        "/v1/proposals", json={"kind": "course_publication", "course_id": course_id}
    )
    assert proposal.status_code == 201, proposal.text
    approved = owner.post(f"/v1/proposals/{proposal.json()['id']}/approve")
    assert approved.status_code == 200, approved.text
    return approved.json()


def audit_entries(engine, action, target):
    with engine.begin() as conn:
        rows = conn.execute(
            text("SELECT actor, detail FROM core.audit_log WHERE action = :a AND target = :t"),
            {"a": action, "t": target},
        )
        return [{"actor": r.actor, "detail": r.detail} for r in rows]
