"""SEC-03, SEC-19, ADR-0012: the server scopes data by role and group, and ID tampering fails."""

import pytest
from fastapi.testclient import TestClient

from app.seed import ALPHA, BRAVO, DEMO_USERS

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


def test_sec03_an_admin_sees_every_group_and_learner(login_as):
    client = login_as("admin1")
    groups = client.get("/v1/groups").json()
    assert [(g["id"], g["member_role"]) for g in groups] == [(ALPHA, None), (BRAVO, None)]
    assert ids(client.get(f"/v1/groups/{BRAVO}/learners")) == sorted(
        [ID["learner3"], ID["learner4"]]
    )
    body = client.get(f"/v1/learners/{ID['learner4']}").json()
    assert [g["id"] for g in body["groups"]] == [ALPHA, BRAVO]


def test_sec03_a_content_owner_has_no_group_or_learner_access(login_as):
    client = login_as("owner1")
    assert client.get("/v1/groups").json() == []
    assert client.get(f"/v1/groups/{ALPHA}/learners").status_code == 403
    assert client.get(f"/v1/learners/{ID['learner1']}").status_code == 403


def test_sec03_the_ai_service_principal_has_no_learner_access(db_app, client_as):
    client = client_as("service:ai", "ai_service")
    assert client.get(f"/v1/learners/{ID['learner1']}").status_code == 403
    assert client.get(f"/v1/groups/{ALPHA}/learners").status_code == 403


def test_sec19_a_role_claim_without_a_membership_grants_nothing(db_app, client_as):
    """The token says instructor; the database says the user instructs no group."""
    client = client_as(ID["learner1"], "learner", "instructor")
    assert client.get(f"/v1/learners/{ID['learner1']}").status_code == 200  # their own
    assert client.get(f"/v1/learners/{ID['learner2']}").status_code == 404
    assert client.get(f"/v1/groups/{BRAVO}/learners").status_code == 404
    assert [g["id"] for g in client.get("/v1/groups").json()] == [ALPHA]
