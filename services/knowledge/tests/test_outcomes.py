"""ANA-03, SEC-09, SEC-23 (#247): every answer and search leaves an outcome with no user ID, an
answer is rated once by whoever holds its `answer_id`, and content owners read the gaps as counts."""

import time
import uuid

import jwt
import pytest
from sqlalchemy import text

from app.config import Settings, get_settings
from app.main import app
from tests import corpus
from tests.conftest import SECRET
from tests.corpus import BLEEDING, as_user
from tests.test_answer import ask, quoting
from tests.test_safety_critical import put


def rows(env, sql="SELECT * FROM answer_outcomes ORDER BY at"):
    with env.engine.connect() as conn:
        return conn.execute(text(sql)).mappings().all()


def rate(answer_id, rating="helpful", client=None):
    client = client or as_user("learner", sub="learner1")
    return client.post(f"/v1/answers/{answer_id}/rating", json={"rating": rating})


def owner():
    return as_user("content_owner", sub="owner1")


@pytest.fixture
def bleeding(index_env):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    return index_env


def refuse_many(env, question, times):
    env.gateway.replies = ["NO_ANSWER"]
    for _ in range(times):
        assert ask(question).json()["status"] == "refused"


# --- ANA-03, SEC-09: an outcome holds no user ID ---


def test_ana03_an_answer_stores_one_outcome_and_returns_its_answer_id(bleeding):
    bleeding.gateway.replies = [quoting("žņaugu")]
    body = ask("Kā lietot žņaugu?").json()
    assert body["status"] == "answered"
    [row] = rows(bleeding)
    assert str(row["answer_id"]) == body["answer_id"]
    assert (row["status"], row["reason"], row["mode"]) == ("answered", None, body["mode"])
    assert (row["asker_role"], row["language"]) == ("learner", "lv")
    assert row["stems"] and row["topic"] == " ".join(row["stems"])
    assert row["retrieved_classification"] == "public"


def test_sec09_an_outcome_holds_no_user_id_and_no_answer_text(bleeding):
    bleeding.gateway.replies = [quoting("žņaugu")]
    body = ask("Kā lietot žņaugu?").json()
    [row] = rows(bleeding)
    columns = set(row.keys())
    assert not {c for c in columns if "user" in c or c in {"sub", "actor", "asker"}}
    stored = " ".join(str(v) for v in row.values())
    assert "learner1" not in stored
    assert body["citations"][0]["quote"] not in stored


def test_ana03_a_refusal_is_an_outcome_with_its_reason(bleeding):
    bleeding.gateway.replies = ["NO_ANSWER"]
    body = ask("Kā lietot žņaugu?").json()
    assert body["status"] == "refused"
    [row] = rows(bleeding)
    assert (row["status"], row["reason"]) == ("refused", "no_source")
    assert str(row["answer_id"]) == body["answer_id"]


def test_ana03_a_question_with_no_passage_is_an_off_topic_outcome(bleeding):
    body = ask("Kāda ir šodienas laika prognoze Rēzeknē?").json()
    assert body["refusal"]["reason"] == "off_topic"
    [row] = rows(bleeding)
    assert row["reason"] == "off_topic"


def test_ana03_the_outcome_keeps_the_scope_and_the_highest_role(bleeding):
    document_id = corpus.upload_and_approve(BLEEDING, "internal", "Iekšējais")[0]
    assert put(document_id, False).status_code == 200
    bleeding.gateway.replies = ["NO_ANSWER"]
    client = as_user("instructor", "content_owner", clearance="internal", sub="o1")
    client.post(
        "/v1/answer",
        json={"question": "Kā lietot žņaugu?", "scope": {"document_id": document_id, "page": 2}},
    )
    row = rows(bleeding)[-1]
    assert str(row["scope_document_id"]) == document_id
    assert (row["scope_page"], row["asker_role"]) == (2, "content_owner")
    assert row["retrieved_classification"] in ("public", "internal")


def test_ana03_a_switched_off_assistant_stores_nothing(bleeding, ai_switch):
    ai_switch.on = False
    assert ask("Kā lietot žņaugu?").status_code == 503
    assert rows(bleeding) == []


# --- SEC-23: the question text stays in a closed deployment or for a demo account ---


def test_sec23_a_closed_deployment_keeps_the_question_text(bleeding):
    bleeding.gateway.replies = ["NO_ANSWER"]
    ask("Kā lietot žņaugu?")
    assert rows(bleeding)[0]["question"] == "Kā lietot žņaugu?"


def test_sec23_an_open_deployment_keeps_only_stems_of_a_real_learner(bleeding):
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, query_classification="public"
    )
    bleeding.gateway.replies = ["NO_ANSWER"]
    ask("Kā lietot žņaugu?")
    [row] = rows(bleeding)
    assert row["question"] is None
    assert row["stems"]


def test_sec23_an_open_deployment_keeps_the_text_of_a_demo_account(bleeding):
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, query_classification="public"
    )
    bleeding.gateway.replies = ["NO_ANSWER"]
    now = int(time.time())
    token = jwt.encode(
        {"sub": "demo1", "roles": ["learner"], "demo": True, "iat": now, "exp": now + 600},
        SECRET,
        algorithm="HS256",
    )
    from fastapi.testclient import TestClient

    client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert client.post("/v1/answer", json={"question": "Kā lietot žņaugu?"}).status_code == 200
    assert rows(bleeding)[0]["question"] == "Kā lietot žņaugu?"


def test_sec23_rows_older_than_the_retention_are_deleted_at_the_next_write(bleeding):
    bleeding.gateway.replies = ["NO_ANSWER"]
    ask("Kā lietot žņaugu?")
    with bleeding.engine.begin() as conn:
        conn.execute(text("UPDATE answer_outcomes SET at = now() - interval '91 days'"))
    ask("Spiedošais pārsējs?")
    assert len(rows(bleeding)) == 1


# --- ANA-03: a rating is stored once per answer by its asker ---


def test_ana03_the_asker_rates_an_answer_and_the_rating_is_stored(bleeding):
    bleeding.gateway.replies = [quoting("žņaugu")]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    response = rate(answer_id, "not_helpful")
    assert response.status_code == 201
    assert response.json() == {"rating": "not_helpful"}
    assert rows(bleeding)[0]["rating"] == "not_helpful"


def test_ana03_a_refusal_can_be_rated(bleeding):
    bleeding.gateway.replies = ["NO_ANSWER"]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    assert rate(answer_id, "not_helpful").status_code == 201


def test_ana03_a_second_rating_is_409_and_the_first_stays(bleeding):
    bleeding.gateway.replies = [quoting("žņaugu")]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    assert rate(answer_id, "helpful").status_code == 201
    again = rate(answer_id, "not_helpful")
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "already_rated"
    assert rows(bleeding)[0]["rating"] == "helpful"


def test_ana03_two_ratings_at_once_store_one(bleeding):
    from concurrent.futures import ThreadPoolExecutor

    bleeding.gateway.replies = [quoting("žņaugu")]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: rate(answer_id), range(2)))
    assert codes == [201, 409]


def test_ana03_an_unknown_or_malformed_answer_id_is_404(bleeding):
    for answer_id in (str(uuid.uuid4()), "not-a-uuid"):
        response = rate(answer_id)
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "answer_not_found"


def test_ana03_an_outcome_older_than_the_rating_window_is_404(bleeding):
    bleeding.gateway.replies = [quoting("žņaugu")]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    with bleeding.engine.begin() as conn:
        conn.execute(text("UPDATE answer_outcomes SET at = now() - interval '8 days'"))
    assert rate(answer_id).status_code == 404


def test_ana03_a_value_outside_the_two_is_422(bleeding):
    bleeding.gateway.replies = [quoting("žņaugu")]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    client = as_user("learner", sub="learner1")
    for body in ({}, {"rating": "great"}, {"rating": "helpful", "user": "x"}):
        assert client.post(f"/v1/answers/{answer_id}/rating", json=body).status_code == 422
    assert rows(bleeding)[0]["rating"] is None


def test_sec09_a_service_principal_cannot_rate(bleeding):
    bleeding.gateway.replies = [quoting("žņaugu")]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    response = rate(answer_id, client=as_user("service", sub="service:ai"))
    assert response.status_code == 403
    assert rate(answer_id, client=None).status_code == 201


def test_sec09_rating_needs_a_token(bleeding):
    from fastapi.testclient import TestClient

    response = TestClient(app).post(
        f"/v1/answers/{uuid.uuid4()}/rating", json={"rating": "helpful"}
    )
    assert response.status_code == 401


# --- ANA-03: the gaps page lists refused topics and empty searches as counts ---


def test_ana03_refusals_come_back_as_counts_by_topic_and_reason(bleeding):
    refuse_many(bleeding, "Kā lietot žņaugu?", 3)
    ask("Kāda ir šodienas laika prognoze Rēzeknē?")
    body = owner().get("/v1/gaps/refusals").json()
    assert body["total_answers"] == 4
    assert body["total_refusals"] == 4
    [topic] = body["topics"]  # the off-topic question was asked once: below min_count 2
    assert topic["refusals"] == 3
    assert topic["by_reason"] == [{"reason": "no_source", "count": 3}]
    assert topic["not_helpful"] == 0
    assert topic["documents"] == []
    assert set(body) == {"since", "until", "total_answers", "total_refusals", "topics"}


def test_ana03_questions_with_the_same_words_fall_into_one_topic(bleeding):
    bleeding.gateway.replies = ["NO_ANSWER"]
    ask("Kā lietot žņaugu?")
    ask("žņaugu lietot kā")
    [topic] = owner().get("/v1/gaps/refusals").json()["topics"]
    assert topic["refusals"] == 2


def test_ana03_the_gaps_hold_no_question_text_and_no_user_id(bleeding):
    refuse_many(bleeding, "Kā lietot žņaugu?", 2)
    raw = owner().get("/v1/gaps/refusals").text
    assert "Kā lietot žņaugu?" not in raw and "learner1" not in raw and "answer_id" not in raw


def test_ana03_min_count_reason_and_limit_filter_the_topics(bleeding):
    refuse_many(bleeding, "Kā lietot žņaugu?", 3)
    ask("Spiedošais pārsējs ir kas?")
    client = owner()
    assert len(client.get("/v1/gaps/refusals?min_count=1").json()["topics"]) == 2
    assert len(client.get("/v1/gaps/refusals?min_count=1&limit=1").json()["topics"]) == 1
    only = client.get("/v1/gaps/refusals?min_count=1&reason=medic_level").json()
    assert only["topics"] == [] and only["total_refusals"] == 0
    assert client.get("/v1/gaps/refusals?reason=bogus").status_code == 422
    assert client.get("/v1/gaps/refusals?min_count=0").status_code == 422
    assert client.get("/v1/gaps/refusals?limit=201").status_code == 422


def test_ana03_a_not_helpful_rating_counts_in_its_topic(bleeding):
    refuse_many(bleeding, "Kā lietot žņaugu?", 2)
    bleeding.gateway.replies = [quoting("žņaugu")]
    answer_id = ask("Kā lietot žņaugu?").json()["answer_id"]
    assert rate(answer_id, "not_helpful").status_code == 201
    [topic] = owner().get("/v1/gaps/refusals").json()["topics"]
    assert (topic["refusals"], topic["not_helpful"]) == (2, 1)


def test_sec03_a_scoped_refusal_names_its_document_only_within_the_readers_clearance(bleeding):
    internal = corpus.upload_and_approve(BLEEDING, "internal", "Iekšējais")[0]
    assert put(internal, False).status_code == 200
    bleeding.gateway.replies = ["NO_ANSWER"]
    asker = as_user("learner", clearance="internal", sub="learner2")
    for _ in range(2):
        asker.post(
            "/v1/answer",
            json={"question": "Kā lietot žņaugu?", "scope": {"document_id": internal, "page": 1}},
        )
    low = as_user("content_owner", clearance="public", sub="owner2")
    high = as_user("content_owner", clearance="internal", sub="owner3")
    assert low.get("/v1/gaps/refusals").json()["topics"][0]["documents"] == []
    [shown] = high.get("/v1/gaps/refusals").json()["topics"][0]["documents"]
    assert shown == {"document_id": internal, "page": 1, "count": 2}
    filtered = high.get(f"/v1/gaps/refusals?document_id={internal}").json()
    assert filtered["total_answers"] == 2


def test_sec09_who_reads_the_refusal_gaps(bleeding):
    for client in (
        as_user("learner"),
        as_user("instructor"),
        as_user("service", sub="service:ai"),
        as_user("content_owner", sub="service:ai"),
    ):
        assert client.get("/v1/gaps/refusals").status_code == 403
    assert as_user("admin").get("/v1/gaps/refusals").status_code == 200
    from fastapi.testclient import TestClient

    assert TestClient(app).get("/v1/gaps/refusals").status_code == 401


def gaps_token(sub="service:core", audience="knowledge.gaps", **extra):
    now = int(time.time())
    claims = {"sub": sub, "roles": ["service"], "iat": now, "exp": now + 300, **extra}
    if audience:
        claims["aud"] = audience
    return jwt.encode(claims, SECRET, algorithm="HS256")


def test_sec09_core_reads_the_refusal_gaps_at_internal_with_its_audience_token(bleeding):
    from fastapi.testclient import TestClient

    internal = corpus.upload_and_approve(BLEEDING, "internal", "Iekšējais")[0]
    assert put(internal, False).status_code == 200
    bleeding.gateway.replies = ["NO_ANSWER"]
    asker = as_user("learner", clearance="internal", sub="learner2")
    for _ in range(2):
        asker.post(
            "/v1/answer",
            json={"question": "Kā lietot žņaugu?", "scope": {"document_id": internal}},
        )

    def core(token):
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})

    body = core(gaps_token()).get("/v1/gaps/refusals")
    assert body.status_code == 200
    assert body.json()["topics"][0]["documents"][0]["document_id"] == internal
    assert core(gaps_token(sub="service:ai")).get("/v1/gaps/refusals").status_code == 403
    assert core(gaps_token(audience="core.audit")).get("/v1/gaps/refusals").status_code == 401
    assert core(gaps_token(audience=None)).get("/v1/gaps/refusals").status_code == 403
    # The audience token works nowhere else.
    assert core(gaps_token()).get("/v1/gaps/empty-searches").status_code == 401
    assert core(gaps_token()).post("/v1/search", json={"query": "žņaugs"}).status_code == 401


# --- ANA-03: a search leaves its result count and its normalized terms ---


def search(query, client=None, empty=False):
    """A search over the corpus; `empty` aims it at a document that does not exist, so nothing
    matches (dense ranking alone returns something for any query)."""
    client = client or as_user("learner", sub="learner1")
    body = {"query": query, **({"document_id": str(uuid.uuid4())} if empty else {})}
    response = client.post("/v1/search", json=body)
    assert response.status_code == 200
    return response.json()


def test_ana03_a_search_stores_its_count_and_terms_with_no_user_id_and_no_raw_query(bleeding):
    found = search("žņaugs")
    assert found["results"]
    search("Kosmosa kuģu ražošana", empty=True)
    stored = rows(bleeding, "SELECT * FROM search_events ORDER BY at")
    assert [r["result_count"] > 0 for r in stored] == [True, False]
    assert set(stored[0].keys()) == {"id", "at", "result_count", "terms"}
    assert "Kosmosa kuģu ražošana" not in " ".join(str(v) for v in stored[1].values())
    assert stored[1]["terms"] == sorted(stored[1]["terms"])


def test_ana03_empty_searches_are_counted_by_their_term_set(bleeding):
    search("kosmosa kuģu ražošana", empty=True)
    search("Ražošana kosmosa kuģu", empty=True)
    search("zemūdens ostas", empty=True)
    search("žņaugs")
    client = owner()
    body = client.get("/v1/gaps/empty-searches").json()
    assert (body["total_searches"], body["total_empty"]) == (4, 3)
    [row] = body["terms"]  # the single empty search is below min_count 2
    assert row["searches"] == 2 and row["terms"] == sorted(row["terms"])
    every = client.get("/v1/gaps/empty-searches?min_count=1").json()["terms"]
    assert [r["searches"] for r in every] == [2, 1]
    assert len(client.get("/v1/gaps/empty-searches?min_count=1&limit=1").json()["terms"]) == 1
    assert client.get("/v1/gaps/empty-searches?limit=0").status_code == 422


def test_sec09_only_content_owners_and_admins_read_the_empty_searches(bleeding):
    for client in (
        as_user("learner"),
        as_user("instructor"),
        as_user("service", sub="service:ai"),
        as_user("content_owner", sub="service:core"),
    ):
        assert client.get("/v1/gaps/empty-searches").status_code == 403
    assert as_user("admin").get("/v1/gaps/empty-searches").status_code == 200
    assert owner().get("/v1/gaps/empty-searches").status_code == 200


def test_sec23_search_rows_older_than_the_retention_are_deleted_at_the_next_write(bleeding):
    search("kosmosa kuģu ražošana", empty=True)
    with bleeding.engine.begin() as conn:
        conn.execute(text("UPDATE search_events SET at = now() - interval '91 days'"))
    search("zemūdens ostas", empty=True)
    assert len(rows(bleeding, "SELECT * FROM search_events")) == 1


def test_ana03_the_answer_route_does_not_log_its_inner_search_as_a_search(bleeding):
    bleeding.gateway.replies = ["NO_ANSWER"]
    ask("Kā lietot žņaugu?")
    assert rows(bleeding, "SELECT * FROM search_events") == []
