"""SEC-23, ADR-0014: a learner's free text goes only to a local model and never into a log.

Core marks a real learner's answer `restricted` and a demo account's `public`. The classification
policy then decides who may receive it: a hosted provider takes public data only.
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings, get_settings
from app.providers.openai_compatible import OpenAICompatibleProvider
from tests.conftest import SECRET, make_token
from tests.test_showcase import REPLY, settings

ANSWER = "Atbilde-ar-unikālu-tekstu-4f7k2q: aplej ar ūdeni"
GRADING = {
    "messages": [
        {"role": "system", "content": "Grade the answer."},
        {"role": "user", "content": f"<answer>{ANSWER}</answer>"},
    ]
}


def serve(config: Settings, handler) -> TestClient:
    main.app.dependency_overrides[get_settings] = lambda: config
    main._provider = OpenAICompatibleProvider(
        base_url=config.base_url,
        api_key=config.api_key,
        timeout_s=5,
        transport=httpx.MockTransport(handler),
    )
    return TestClient(main.app, headers={"Authorization": f"Bearer {make_token()}"})


@pytest.fixture(autouse=True)
def reset():
    yield
    main.app.dependency_overrides.clear()
    main._provider = None


def test_a_real_learners_answer_is_refused_by_a_hosted_gateway_and_never_sent():
    seen = []
    client = serve(
        settings(), lambda request: seen.append(request) or httpx.Response(200, json=REPLY)
    )
    response = client.post(
        "/v1/chat/completions", json=GRADING, headers={"X-Data-Classification": "restricted"}
    )
    assert response.status_code == 403
    assert seen == []
    assert ANSWER not in response.text


def test_a_demo_answer_may_reach_the_hosted_gateway_and_the_reply_is_labeled():
    seen = []
    client = serve(
        settings(), lambda request: seen.append(request) or httpx.Response(200, json=REPLY)
    )
    response = client.post(
        "/v1/chat/completions", json=GRADING, headers={"X-Data-Classification": "public"}
    )
    assert response.status_code == 200
    assert response.headers["X-AI-Showcase"] == "true"
    assert len(seen) == 1


def test_a_real_learners_answer_reaches_a_local_provider():
    seen = []
    local = Settings(
        jwt_secret=SECRET,
        provider="openai_compatible",
        base_url="http://ollama:11434/v1",
        provider_locality="local",
        env="dev",
    )
    client = serve(local, lambda request: seen.append(request) or httpx.Response(200, json=REPLY))
    response = client.post(
        "/v1/chat/completions", json=GRADING, headers={"X-Data-Classification": "restricted"}
    )
    assert response.status_code == 200
    assert response.headers["X-AI-Showcase"] == "false"
    assert ANSWER in seen[0].content.decode()  # unstripped


@pytest.mark.parametrize("outcome", ["ok", "provider_error", "timeout", "no_text"])
def test_the_answer_text_appears_in_no_log_line(outcome, caplog, capsys):
    def handler(request: httpx.Request) -> httpx.Response:
        if outcome == "provider_error":
            return httpx.Response(500, text=f"upstream echoed {ANSWER}")
        if outcome == "timeout":
            raise httpx.ReadTimeout(f"timed out on {ANSWER}")
        if outcome == "no_text":
            return httpx.Response(200, json={"choices": [{"message": {"content": ""}}]})
        return httpx.Response(200, json=REPLY)

    local = Settings(
        jwt_secret=SECRET,
        provider="openai_compatible",
        base_url="http://ollama:11434/v1",
        provider_locality="local",
        env="dev",
    )
    client = serve(local, handler)
    caplog.set_level("DEBUG")
    response = client.post(
        "/v1/chat/completions", json=GRADING, headers={"X-Data-Classification": "restricted"}
    )
    assert response.status_code == (
        200 if outcome == "ok" else 502 if outcome != "timeout" else 504
    )
    captured = capsys.readouterr()
    assert ANSWER not in caplog.text
    assert ANSWER not in captured.out + captured.err
    assert ANSWER not in response.text


def test_the_audit_record_of_a_restricted_call_has_no_prompt_fingerprint(caplog):
    local = Settings(
        jwt_secret=SECRET,
        provider="openai_compatible",
        base_url="http://ollama:11434/v1",
        provider_locality="local",
        env="dev",
    )
    client = serve(local, lambda request: httpx.Response(200, json=REPLY))
    caplog.set_level("INFO", logger="audit")
    for classification in ("restricted", "public"):
        client.post(
            "/v1/chat/completions", json=GRADING, headers={"X-Data-Classification": classification}
        )
    records = [json.loads(r.message) for r in caplog.records if r.name == "audit"]
    assert [r["classification"] for r in records] == ["restricted", "public"]
    assert records[0]["prompt_sha256"] is None
    assert len(records[1]["prompt_sha256"]) == 64
    assert ANSWER not in json.dumps(records, ensure_ascii=False)
