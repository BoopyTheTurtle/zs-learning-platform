"""LRN-10, CNT-03, CNT-05, LNG-01: learners read approved lessons in Latvian or English."""

import pytest
from fastapi.testclient import TestClient

from app.content_loader import load_content
from app.deps import get_conn
from app.main import app
from tests.content_db import copy_fixtures


@pytest.fixture
def api(content_engine, tmp_path, client_as):
    load_content(content_engine, copy_fixtures(tmp_path), on_approved=lambda e: None)

    def conn():
        with content_engine.connect() as c:
            yield c

    app.dependency_overrides[get_conn] = conn
    yield client_as("learner1", "learner")


def test_content_routes_need_a_token(content_engine):
    app.dependency_overrides[get_conn] = lambda: None
    client = TestClient(app)
    assert client.get("/v1/courses").status_code == 401
    assert client.get("/v1/lessons/9.1").status_code == 401


@pytest.mark.parametrize("role", ["learner", "instructor", "content_owner", "admin", "ai_service"])
def test_any_authenticated_principal_may_read_approved_content(api, client_as, role):
    client = client_as("someone", role)
    assert client.get("/v1/lessons/9.1?lang=en").status_code == 200
    assert client.get("/v1/courses").status_code == 200


def test_a_valid_token_gets_the_approved_lesson_and_no_token_gets_401(api, content_engine):
    """Approved content only: the same routes never return a draft, whoever asks."""
    anonymous = TestClient(app)
    assert anonymous.get("/v1/lessons/9.1?lang=en").status_code == 401
    assert api.get("/v1/lessons/9.1?lang=en").json()["title"] == "FIXTURE lesson"
    assert api.get("/v1/lessons/9.2?lang=en").status_code == 404


def test_lesson_in_english_has_seven_blocks_and_its_source(api):
    body = api.get("/v1/lessons/9.1?lang=en").json()
    assert body["id"] == "9.1"
    assert body["version"] == 1
    assert body["lang"] == "en"
    assert body["title"] == "FIXTURE lesson"
    assert body["blocks"] == {
        "key_point": "FIXTURE key point.",
        "explanation": "FIXTURE explanation. This text is invented.",
        "steps": ["FIXTURE step one.", "FIXTURE step two."],
        "picture": {"path": "module-09/images/fixture.svg", "alt": "FIXTURE picture"},
        "common_mistake": "FIXTURE common mistake.",
        "remember": "FIXTURE remember.",
    }
    assert body["source"] == {
        "doc": "Fixture Document",
        "date": "2026-01-01",
        "section": "Fixture 1-7",
    }
    assert body["course"] == {"id": "fixture-course", "title": "FIXTURE course"}
    assert body["module"] == {"id": "module-09", "title": "FIXTURE module"}
    assert body["topic"] == {"id": "fixture-topic", "title": "FIXTURE topic"}
    assert body["tier"] == "CLS"


def test_lesson_in_latvian(api):
    body = api.get("/v1/lessons/9.1?lang=lv").json()
    assert body["lang"] == "lv"
    assert body["title"] == "TESTA stunda"
    assert body["blocks"]["key_point"] == "TESTA atslēgas doma."
    assert body["blocks"]["steps"] == ["TESTA solis viens.", "TESTA solis divi."]
    assert body["source"]["doc"] == "Fixture Document"


def test_latvian_is_the_default_language(api):
    assert api.get("/v1/lessons/9.1").json()["lang"] == "lv"


def test_unsupported_language_is_rejected(api):
    assert api.get("/v1/lessons/9.1?lang=de").status_code == 422


def test_draft_lesson_is_not_found(api):
    """CNT-03: a draft looks the same as a lesson that does not exist."""
    draft = api.get("/v1/lessons/9.2?lang=en")
    missing = api.get("/v1/lessons/9.9?lang=en")
    assert draft.status_code == missing.status_code == 404
    assert draft.json() == missing.json()


def test_course_list_holds_approved_items_only(api):
    courses = api.get("/v1/courses").json()["courses"]
    assert [c["id"] for c in courses] == ["fixture-course"]
    course = courses[0]
    assert course["title"] == {"lv": "TESTA kurss", "en": "FIXTURE course"}
    assert course["safety_critical"] is False
    topic = course["modules"][0]["topics"][0]
    assert topic["id"] == "fixture-topic"
    assert topic["lessons"] == [
        {"id": "9.1", "version": 1, "title": {"lv": "TESTA stunda", "en": "FIXTURE lesson"}}
    ]


def test_answers_can_name_the_version_they_saw(api, content_engine, tmp_path):
    """CNT-05: the lesson response carries the version, and it moves when the file changes."""
    assert api.get("/v1/lessons/9.1?lang=en").json()["version"] == 1
    root = tmp_path / "content"
    path = root / "module-09/lessons/9.1-fixture-lesson.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("FIXTURE key point.", "FIXTURE key point 2."),
        encoding="utf-8",
    )
    load_content(content_engine, root, on_approved=lambda e: None)
    body = api.get("/v1/lessons/9.1?lang=en").json()
    assert body["version"] == 2
    assert body["blocks"]["key_point"] == "FIXTURE key point 2."
