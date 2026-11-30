"""INT-04, PRN-02, CNT-03: the routes of the retired lesson model are gone (ADR-0015, #171).

Core holds one course model. A caller of a retired route gets 404, with or without a token: no
route is left to authenticate against. `GET /v1/courses` answers 405, because `POST /v1/courses`
(create a course) keeps the path.
"""

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import config
from app.main import app

ATTEMPT = "00000000-0000-0000-0000-000000000000"
RETIRED = [
    ("get", "/v1/lessons/1.4"),
    ("post", "/v1/lessons/1.4/attempts"),
    ("get", f"/v1/attempts/{ATTEMPT}"),
    ("post", f"/v1/attempts/{ATTEMPT}/submit"),
    ("get", "/v1/me/progress"),
    ("get", "/v1/content/images/module-01/leg-wound.png"),
]


@pytest.mark.parametrize(("method", "path"), RETIRED)
def test_int04_a_retired_lesson_route_answers_404(login_as, method, path):
    for username in ("learner1", "instructor1", "owner1", "admin1"):
        assert getattr(login_as(username), method)(path).status_code == 404, username


@pytest.mark.parametrize(("method", "path"), RETIRED)
def test_int04_a_retired_lesson_route_answers_404_without_a_token(db_app, method, path):
    assert getattr(TestClient(db_app), method)(path).status_code == 404


def test_int04_the_file_based_course_list_is_gone_and_the_path_only_creates(login_as):
    for username in ("learner1", "instructor1", "owner1", "admin1"):
        response = login_as(username).get("/v1/courses")
        assert response.status_code == 405, username
        assert response.headers["allow"] == "POST"


def test_prn02_the_app_serves_no_lesson_or_content_path():
    paths = {route.path for route in app.routes if isinstance(route, APIRoute)}
    retired = ("/v1/lessons", "/v1/attempts", "/v1/content", "/v1/me/progress")
    assert not [path for path in paths if path.startswith(retired)]


def test_cnt03_core_has_no_setting_for_course_files_or_lesson_rules():
    fields = set(config.Settings.model_fields)
    assert "content_dir" not in fields
    assert not [name for name in fields if name.startswith("quiz_")]
