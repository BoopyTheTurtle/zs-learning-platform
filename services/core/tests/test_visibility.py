"""SEC-03, SEC-19, ADR-0012: the server scopes data by role and group, and ID tampering fails."""

import re
from dataclasses import dataclass

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import app
from app.seed import ALPHA, BRAVO, DEMO_USERS
from app.visibility import instructed_group, visible_learner

ID = {u.username: u.id for u in DEMO_USERS}
LEARNERS = [u.id for u in DEMO_USERS if "learner" in u.roles]
ENDPOINTS = ["/v1/groups", f"/v1/groups/{ALPHA}/learners", f"/v1/learners/{ID['learner1']}"]


def ids(response) -> list[str]:
    return [item["id"] for item in response.json()]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_sec03_endpoints_need_a_token(db_app, path):
    assert TestClient(db_app).get(path).status_code == 401


def test_sec03_a_forged_token_is_rejected(db_app):
    client = TestClient(db_app, headers={"Authorization": "Bearer not.a.token"})
    assert client.get("/v1/groups").status_code == 401


# --- learners ------------------------------------------------------------------------------


def test_sec19_a_learner_reads_their_own_record(login_as):
    body = login_as("learner4").get(f"/v1/learners/{ID['learner4']}").json()
    assert body["id"] == ID["learner4"]
    assert [g["id"] for g in body["groups"]] == [ALPHA, BRAVO]


@pytest.mark.parametrize("me", ["learner1", "learner2", "learner3", "learner4"])
def test_sec19_a_learner_cannot_read_another_learner_by_changing_the_id(login_as, me):
    client = login_as(me)
    for other in LEARNERS:
        response = client.get(f"/v1/learners/{other}")
        assert response.status_code == (200 if other == ID[me] else 404), (me, other)


def test_sec19_tampered_ids_leave_no_trace_of_what_exists(login_as):
    client = login_as("learner1")
    real_but_off_limits = client.get(f"/v1/learners/{ID['learner3']}")
    never_existed = client.get("/v1/learners/zs-00000000")
    assert real_but_off_limits.status_code == never_existed.status_code == 404
    assert real_but_off_limits.json() == never_existed.json()


@pytest.mark.parametrize(
    "target", ["instructor1", "owner1", "admin1"], ids=["instructor", "owner", "admin"]
)
def test_sec19_a_learner_cannot_read_a_non_learner_record(login_as, target):
    assert login_as("learner1").get(f"/v1/learners/{ID[target]}").status_code == 404


def test_sec19_a_learner_cannot_list_a_groups_roster(login_as):
    client = login_as("learner1")
    assert client.get(f"/v1/groups/{ALPHA}/learners").status_code == 403
    assert client.get(f"/v1/groups/{BRAVO}/learners").status_code == 403


def test_sec19_a_learner_lists_only_their_own_groups(login_as):
    groups = login_as("learner3").get("/v1/groups").json()
    assert [(g["id"], g["member_role"]) for g in groups] == [(BRAVO, "learner")]


def test_sec19_a_learner_in_two_groups_lists_both(login_as):
    assert ids(login_as("learner4").get("/v1/groups")) == [ALPHA, BRAVO]


# --- instructors ---------------------------------------------------------------------------


def test_sec19_an_instructor_sees_only_their_own_groups(login_as):
    first = login_as("instructor1").get("/v1/groups").json()
    second = login_as("instructor2").get("/v1/groups").json()
    assert [(g["id"], g["member_role"]) for g in first] == [(ALPHA, "instructor")]
    assert [(g["id"], g["member_role"]) for g in second] == [(BRAVO, "instructor")]


def test_sec19_an_instructor_lists_the_learners_of_their_own_group(login_as):
    response = login_as("instructor1").get(f"/v1/groups/{ALPHA}/learners")
    assert response.status_code == 200
    assert ids(response) == sorted([ID["learner1"], ID["learner2"], ID["learner4"]])


def test_sec19_an_instructor_cannot_list_another_instructors_group(login_as):
    assert login_as("instructor1").get(f"/v1/groups/{BRAVO}/learners").status_code == 404
    assert login_as("instructor2").get(f"/v1/groups/{ALPHA}/learners").status_code == 404


def test_sec19_a_foreign_group_looks_the_same_as_a_missing_one(login_as):
    client = login_as("instructor1")
    foreign = client.get(f"/v1/groups/{BRAVO}/learners")
    missing = client.get("/v1/groups/grp-000000/learners")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


def test_sec19_an_instructor_reads_learners_of_their_groups_only(login_as):
    client = login_as("instructor1")
    assert client.get(f"/v1/learners/{ID['learner1']}").status_code == 200
    assert client.get(f"/v1/learners/{ID['learner3']}").status_code == 404  # Bravo only


def test_sec19_an_instructor_sees_only_their_groups_on_a_shared_learner(login_as):
    body = login_as("instructor1").get(f"/v1/learners/{ID['learner4']}").json()
    assert [g["id"] for g in body["groups"]] == [ALPHA]  # learner4 is also in Bravo
    body = login_as("instructor2").get(f"/v1/learners/{ID['learner4']}").json()
    assert [g["id"] for g in body["groups"]] == [BRAVO]


def test_sec19_an_instructor_cannot_read_a_non_learner_record(login_as):
    client = login_as("instructor1")
    assert client.get(f"/v1/learners/{ID['instructor2']}").status_code == 404
    assert client.get(f"/v1/learners/{ID['admin1']}").status_code == 404


# --- other roles ---------------------------------------------------------------------------


def test_prn09_an_admin_lists_groups_but_reads_no_learner_data(login_as):
    client = login_as("admin1")
    groups = client.get("/v1/groups").json()
    assert [(g["id"], g["member_role"]) for g in groups] == [(ALPHA, None), (BRAVO, None)]
    assert client.get(f"/v1/groups/{BRAVO}/learners").status_code == 403
    assert client.get(f"/v1/groups/{ALPHA}/learners").status_code == 403
    for learner in LEARNERS:
        assert client.get(f"/v1/learners/{learner}").status_code == 403


def test_sec19_an_admin_answer_is_the_same_for_a_real_and_an_unknown_learner(login_as):
    client = login_as("admin1")
    real = client.get(f"/v1/learners/{ID['learner1']}")
    unknown = client.get("/v1/learners/zs-00000000")
    assert real.status_code == unknown.status_code == 403
    assert real.json() == unknown.json()


def test_sec03_a_content_owner_has_no_group_or_learner_access(login_as):
    client = login_as("owner1")
    assert client.get("/v1/groups").json() == []
    assert client.get(f"/v1/groups/{ALPHA}/learners").status_code == 403
    assert client.get(f"/v1/learners/{ID['learner1']}").status_code == 403


@dataclass(frozen=True)
class IdRoute:
    path: str
    methods: frozenset[str]
    guards: frozenset  # every dependency callable on the route, including router-level ones


def dependency_calls(dependant) -> set:
    found = set()
    for child in dependant.dependencies:
        found.add(child.call)
        found |= dependency_calls(child)
    return found


def walk_routes(routes, prefix="", inherited=frozenset()):
    """Yield (path, route, inherited dependency calls), through nested and included routers.

    FastAPI wraps included routers in a private class in recent versions, so this reads the
    `original_router` and `include_context` attributes when present and falls back to plain
    APIRoutes otherwise.
    """
    for route in routes:
        if isinstance(route, APIRoute):
            yield prefix + route.path, route, inherited
        elif hasattr(route, "original_router"):
            context = route.include_context
            extra = frozenset(dep.dependency for dep in context.dependencies)
            yield from walk_routes(
                route.original_router.routes, prefix + context.prefix, inherited | extra
            )


def id_routes() -> list[IdRoute]:
    """Every route whose path carries a learner or group ID, found by walking the app."""
    return [
        IdRoute(
            path, frozenset(route.methods), frozenset(dependency_calls(route.dependant)) | extra
        )
        for path, route, extra in walk_routes(app.routes)
        if re.search(r"\{(learner|group)_id\}", path)
    ]


def sample_url(route: IdRoute) -> str:
    samples = {"learner_id": ID["learner1"], "group_id": ALPHA}
    return re.sub(r"\{(\w+)\}", lambda m: samples.get(m.group(1), "x"), route.path)


def test_sec19_the_route_walk_finds_the_id_routes():
    paths = {route.path for route in id_routes()}
    assert {
        "/v1/learners/{learner_id}",
        "/v1/learners/{learner_id}/recommendations",
        "/v1/groups/{group_id}/learners",
    } <= paths


@pytest.mark.parametrize("route", id_routes(), ids=lambda r: r.path)
def test_sec19_every_route_with_an_id_parameter_applies_a_visibility_dependency(route):
    """A route that takes a learner or group ID from the URL must scope it on the server."""
    guards = {visible_learner, instructed_group}
    assert guards & route.guards, (
        f"{route.path} takes an ID but uses neither visible_learner nor instructed_group"
    )


@pytest.mark.parametrize("route", id_routes(), ids=lambda r: r.path)
def test_sec03_the_ai_service_principal_has_no_learner_access(db_app, client_as, route):
    client = client_as("service:ai", "ai_service")
    for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
        response = client.request(method, sample_url(route))
        assert response.status_code == 403, (method, route.path)


def test_sec19_recommendations_follow_the_learner_record_rules(login_as):
    path = lambda who: f"/v1/learners/{ID[who]}/recommendations"  # noqa: E731
    # The instructor's output: a learner reads their own through /v1/me/recommendations instead.
    assert login_as("learner1").get(path("learner1")).status_code == 403
    assert login_as("learner1").get(path("learner2")).status_code == 404
    assert login_as("instructor1").get(path("learner1")).status_code == 200
    assert login_as("instructor1").get(path("learner3")).status_code == 404
    assert login_as("owner1").get(path("learner1")).status_code == 403


def test_sec19_a_role_claim_without_a_membership_grants_nothing(db_app, client_as):
    """The token says instructor; the database says the user instructs no group."""
    client = client_as(ID["learner1"], "learner", "instructor")
    assert client.get(f"/v1/learners/{ID['learner1']}").status_code == 200  # their own
    assert client.get(f"/v1/learners/{ID['learner2']}").status_code == 404
    assert client.get(f"/v1/groups/{BRAVO}/learners").status_code == 404
    assert [g["id"] for g in client.get("/v1/groups").json()] == [ALPHA]
