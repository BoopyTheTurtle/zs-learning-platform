"""SEC-09, NFR-10: every search writes a `search.query` event with no query text; searches and
answers are limited per person per minute, over it 429 with Retry-After."""

import pytest

from app.config import Settings, get_settings
from app.main import app
from app.ratelimit import RateLimiter
from tests import corpus
from tests.conftest import SECRET
from tests.corpus import BLEEDING
from tests.test_answer import ask


@pytest.fixture
def bleeding(index_env):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    index_env.sink.events.clear()
    return index_env


def limits(search=30, answer=10):
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, search_rate_per_minute=search, answer_rate_per_minute=answer
    )


def searches(env):
    return [e for e in env.sink.events if e.action == "search.query"]


def test_sec09_a_search_writes_one_event_with_the_count_and_no_query_text(bleeding):
    query = "asiņošana žņaugs"
    response = corpus.search(query)
    assert response.status_code == 200
    (event,) = searches(bleeding)
    assert event.actor == event.target == "learner1"
    assert event.detail == {"results": len(response.json()["results"]), "mode": "hybrid"}
    assert "asiņ" not in repr(event) and "žņaug" not in repr(event)


def test_sec09_a_search_below_clearance_is_audited_with_the_count_it_returned(bleeding):
    response = corpus.search("asiņošana", clearance="public", top_k=1)
    (event,) = searches(bleeding)
    assert event.detail["results"] == len(response.json()["results"]) == 1


def test_nfr10_the_search_over_the_limit_answers_429_with_retry_after(bleeding):
    limits(search=2)
    assert corpus.search("asiņošana").status_code == 200
    assert corpus.search("asiņošana").status_code == 200
    response = corpus.search("asiņošana")
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "rate_limited"
    assert 1 <= int(response.headers["Retry-After"]) <= 60
    assert len(searches(bleeding)) == 2  # the refused call retrieved and audited nothing


def test_nfr10_the_limit_counts_per_person(bleeding):
    limits(search=1)
    assert corpus.search("asiņošana").status_code == 200
    assert corpus.search("asiņošana").status_code == 429
    other = corpus.as_user("learner", clearance="restricted", sub="learner2")
    assert other.post("/v1/search", json={"query": "asiņošana"}).status_code == 200


def test_nfr10_an_answer_over_the_limit_answers_429_before_any_model_call(bleeding):
    limits(answer=1)
    bleeding.gateway.replies = ["NO_ANSWER"]
    assert ask("Kā apturēt asiņošanu?").status_code == 200
    calls = len(bleeding.gateway.chat_calls)
    response = ask("Kā apturēt asiņošanu?")
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1
    assert len(bleeding.gateway.chat_calls) == calls


def test_nfr10_searches_and_answers_have_separate_limits(bleeding):
    limits(search=1, answer=1)
    bleeding.gateway.replies = ["NO_ANSWER"]
    assert corpus.search("asiņošana").status_code == 200
    assert ask("Kā apturēt asiņošanu?").status_code == 200


def test_nfr10_the_window_slides():
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    assert limiter.check("search", "u", 2) is None
    now[0] = 10
    assert limiter.check("search", "u", 2) is None
    assert limiter.check("search", "u", 2) == 50
    now[0] = 60
    assert limiter.check("search", "u", 2) is None
    assert limiter.check("search", "u", 2) == 10


def test_nfr10_the_limits_default_to_30_searches_and_10_answers_a_minute(monkeypatch):
    monkeypatch.delenv("KNOWLEDGE_SEARCH_RATE_PER_MINUTE")
    monkeypatch.delenv("KNOWLEDGE_ANSWER_RATE_PER_MINUTE")
    settings = Settings(jwt_secret=SECRET)
    assert (settings.search_rate_per_minute, settings.answer_rate_per_minute) == (30, 10)
