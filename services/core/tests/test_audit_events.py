"""SEC-10, SEC-25, PRN-11, NFR-09: a service reports audit events; nobody else may, and the log
stays clean and chained."""

import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from app import audit
from tests.conftest import SECRET, make_token

URL = "/v1/audit/events"
KNOWLEDGE = "service:knowledge"
DOC, VER = str(uuid.uuid4()), str(uuid.uuid4())

REVOKE = {
    "document_id": DOC,
    "version_number": 2,
    "classification": "public",
    "chunks_removed": 14,
}
APPROVE = {
    "document_id": DOC,
    "version_number": 1,
    "classification": "internal",
    "chunks": 9,
    "embedding_model": "embed-default",
}
ANSWER = {
    "outcome": "answered",
    "model": "ministral-3:3b",
    "model_version": "dev-1",
    "locality": "local",
    "showcase": False,
    "document_ids": [DOC],
    "version_ids": [VER],
}


def service_token(sub=KNOWLEDGE, *, roles=("service",), aud="core.audit", ttl=300, secret=SECRET):
    now = int(time.time())
    claims = {"sub": sub, "roles": list(roles), "iat": now, "exp": now + ttl}
    if aud is not None:
        claims["aud"] = aud
    return jwt.encode(claims, secret, algorithm="HS256")


def post(db_app, body, token=None):
    headers = {"Authorization": f"Bearer {token or service_token()}"}
    return TestClient(db_app).post(URL, json=body, headers=headers)


def event(action="version.revoke", detail=None, **fields):
    return {
        "event_id": str(uuid.uuid4()),
        "action": action,
        "actor": "zs-owner0001",
        "target": VER,
        "detail": REVOKE if detail is None else detail,
        **fields,
    }


def entries(engine):
    with engine.connect() as conn:
        total = audit.verify(conn).entries
        return total, audit.read(conn, after=max(total - 5, 0), limit=500)


# --- who may call ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sub", "roles"),
    [
        ("zs-learner001", ["learner"]),
        ("zs-instruct01", ["instructor"]),
        ("zs-owner0001", ["content_owner"]),
        ("zs-admin0001", ["admin"]),
        ("service:ai", ["ai_service"]),
        ("service:ai", ["service"]),  # a service that core does not list
        (KNOWLEDGE, ["admin"]),  # the right name without the service role
        ("zs-admin0001", ["admin", "service"]),  # the role without a service name
    ],
)
def test_sec10_only_the_reporting_service_may_append(db_app, core_engine, sub, roles):
    before, _ = entries(core_engine)
    response = post(db_app, event(), make_token(sub, *roles, aud="core.audit"))
    assert response.status_code == 403
    assert entries(core_engine)[0] == before


@pytest.mark.parametrize(
    "token",
    [
        service_token(aud=None),  # a gateway-style token cannot append events
        service_token(aud="gateway"),
        service_token(ttl=3600),
        service_token(secret="x" * 40),
        "not-a-token",
    ],
)
def test_sec10_a_service_token_must_name_the_audit_audience_live_briefly_and_verify(db_app, token):
    assert post(db_app, event(), token).status_code == 401


def test_sec10_no_token_is_401(db_app):
    assert TestClient(db_app).post(URL, json=event()).status_code == 401


def test_sec10_an_audience_token_works_nowhere_else_in_core(db_app):
    headers = {"Authorization": f"Bearer {service_token()}"}
    assert TestClient(db_app).get("/v1/ai/status", headers=headers).status_code == 401
    assert TestClient(db_app).get("/v1/audit", headers=headers).status_code == 401


def test_sec10_the_status_check_takes_a_service_token_without_audience(db_app):
    headers = {"Authorization": f"Bearer {service_token(aud=None)}"}
    assert TestClient(db_app).get("/v1/ai/status", headers=headers).status_code == 200


# --- what it records -------------------------------------------------------------------------


def test_prn11_the_service_event_lands_in_the_chain_and_the_chain_stays_valid(db_app, core_engine):
    before, _ = entries(core_engine)
    body = event()
    response = post(db_app, body)
    assert response.status_code == 201
    total, rows = entries(core_engine)
    assert total == before + 1 and response.json()["seq"] == total
    last = rows[-1]
    assert last["action"] == "version.revoke" and last["actor"] == "zs-owner0001"
    assert last["target"] == VER
    assert last["detail"]["reported_by"] == KNOWLEDGE  # core sets it, the sender cannot
    assert last["detail"]["event_id"] == body["event_id"]
    assert last["detail"]["chunks_removed"] == 14
    with core_engine.connect() as conn:
        assert audit.verify(conn).valid


def test_nfr09_the_chain_holds_across_core_and_service_entries(db_app, core_engine, login_as):
    admin = login_as("admin1")
    admin.put("/v1/admin/ai", json={"enabled": True})
    post(db_app, event())
    admin.put("/v1/admin/ai", json={"enabled": True})
    post(db_app, event())
    with core_engine.connect() as conn:
        assert audit.verify(conn).valid


def test_sec25_a_retry_with_the_same_event_id_records_nothing_new(db_app, core_engine):
    body = event()
    first = post(db_app, body)
    before, _ = entries(core_engine)
    again = post(db_app, body)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert entries(core_engine)[0] == before


ACCEPTED = [
    ("version.approve", APPROVE),
    (
        "version.supersede",
        {
            "document_id": DOC,
            "version_number": 1,
            "classification": "internal",
            "superseded_by": VER,
        },
    ),
    ("version.revoke", REVOKE),
    (
        "version.classify",
        {"document_id": DOC, "version_number": 1, "from": "public", "to": "internal"},
    ),
    (
        "version.reject",
        {"document_id": DOC, "version_number": 1, "classification": "public", "reason": "outdated"},
    ),
    ("ai.answer", ANSWER),
    ("ai.answer", {"outcome": "refused", "reason": "off_topic"}),
    ("ai.answer", {**ANSWER, "mode": "explanation", "prompt_version": "answer-explain-1"}),
    ("ai.answer", {"outcome": "refused", "reason": "medic_level", "mode": "quotes"}),
    ("document.safety_critical", {"from": True, "to": False}),
    (
        "version.upload",
        {
            "document_id": DOC,
            "version_number": 1,
            "classification": "internal",
            "chunks": 12,
            "embedding_model": "embed-x",
        },
    ),
    (
        "version.upload",
        {
            "document_id": DOC,
            "version_number": 2,
            "classification": "public",
            "chunks": 12,
            "embedding_model": "embed-x",
            "via": "approve",
        },
    ),
    (
        "version.withdraw",
        {
            "document_id": DOC,
            "version_number": 1,
            "classification": "internal",
            "chunks_removed": 12,
            "by_uploader": True,
        },
    ),
]


@pytest.mark.parametrize(("action", "detail"), ACCEPTED)
def test_prn11_each_allowed_action_is_recorded(db_app, action, detail):
    assert post(db_app, event(action, detail)).status_code == 201


def test_sec25_an_answer_event_carries_model_name_and_version(db_app, core_engine):
    body = event("ai.answer", ANSWER, actor="zs-learner001", target="zs-learner001")
    assert post(db_app, body).status_code == 201
    _, rows = entries(core_engine)
    detail = rows[-1]["detail"]
    assert (detail["model"], detail["model_version"]) == ("ministral-3:3b", "dev-1")


def test_sec25_an_answer_event_carries_its_mode_and_prompt_version(db_app, core_engine):
    detail = {**ANSWER, "mode": "quotes", "prompt_version": "answer-quotes-2"}
    assert post(db_app, event("ai.answer", detail)).status_code == 201
    _, rows = entries(core_engine)
    logged = rows[-1]["detail"]
    assert (logged["mode"], logged["prompt_version"]) == ("quotes", "answer-quotes-2")


def test_adr0011_a_safety_critical_change_is_recorded_with_both_positions(db_app, core_engine):
    body = event("document.safety_critical", {"from": True, "to": False}, target=DOC)
    assert post(db_app, body).status_code == 201
    _, rows = entries(core_engine)
    assert rows[-1]["action"] == "document.safety_critical"
    assert rows[-1]["target"] == DOC
    assert (rows[-1]["detail"]["from"], rows[-1]["detail"]["to"]) == (True, False)


@pytest.mark.parametrize(
    ("action", "detail"),
    [
        ("ai.answer", {"outcome": "answered", "mode": "summary"}),
        ("ai.answer", {"outcome": "answered", "mode": "a free sentence"}),
        ("ai.answer", {"outcome": "answered", "prompt_version": "a prompt with spaces"}),
        ("ai.answer", {"outcome": "answered", "prompt_version": "x" * 101}),
        ("document.safety_critical", {"from": "yes", "to": False}),
        ("document.safety_critical", {"from": True, "to": 0}),
        ("document.safety_critical", {"from": True, "to": False, "note": "legal text"}),
        ("document.safety_critical", {"from": True, "to": False, "document_id": DOC}),
    ],
)
def test_sec25_the_new_keys_take_codes_and_flags_only(db_app, core_engine, action, detail):
    before, _ = entries(core_engine)
    assert post(db_app, event(action, detail)).status_code == 422
    assert entries(core_engine)[0] == before


# --- what it refuses -------------------------------------------------------------------------


@pytest.mark.parametrize("action", ["ai.switch", "user.access", "content.approve", "x.y", ""])
def test_prn11_core_decisions_and_unknown_codes_cannot_be_reported(db_app, core_engine, action):
    before, _ = entries(core_engine)
    assert post(db_app, event(action=action)).status_code == 422
    assert entries(core_engine)[0] == before


@pytest.mark.parametrize(
    "detail",
    [
        {"question": "Ka uzlikt znaugu?"},  # the question never reaches the log
        {"text": "free text"},
        {"outcome": "answered", "question": "q"},
        {"outcome": "answered", "answer": "quoted text"},
        {"outcome": "answered", "name": "Janis"},
        {"outcome": "answered", "email": "a@b.lv"},
        {"outcome": "Janis Berzins"},  # free text where a code belongs
        {"outcome": "answered", "model": "jane@example.org"},
        {"outcome": "answered", "model": "a model name with spaces"},
        {"outcome": "answered", "model": "x" * 101},
        {"outcome": "refused", "reason": "because I said so"},
        {"outcome": "answered", "document_ids": ["not-a-uuid"]},
        {"outcome": "answered", "document_ids": [DOC] * 21},
        {"outcome": "answered", "showcase": "yes"},
        {"outcome": "answered", "reported_by": "service:other"},
        {"outcome": "answered", "event_id": VER},
        {"outcome": "answered", "unknown_key": 1},
        {"outcome": "answered", "model": {"nested": "x"}},
    ],
)
def test_sec25_personal_data_free_text_and_unknown_keys_are_refused(db_app, core_engine, detail):
    before, _ = entries(core_engine)
    response = post(db_app, event("ai.answer", detail))
    assert response.status_code == 422
    for secret in ("Janis", "znaugu", "jane@example.org", "free text", "because"):
        assert secret not in response.text  # the refusal never echoes the value back
    assert entries(core_engine)[0] == before


@pytest.mark.parametrize(
    "fields",
    [
        {"actor": "jane@example.org"},
        {"actor": "Janis Berzins"},
        {"target": "a" * 65},
        {"actor": ""},
        {"extra_field": 1},
    ],
)
def test_sec25_actor_and_target_must_be_ids(db_app, core_engine, fields):
    before, _ = entries(core_engine)
    assert post(db_app, event(**fields)).status_code == 422
    assert entries(core_engine)[0] == before


def test_sec25_a_malformed_body_is_422_not_500(db_app):
    assert post(db_app, {"event_id": "nope"}).status_code == 422
    assert post(db_app, {}).status_code == 422
