"""AST-01, AST-06, RAG-06 (#223): the production mode, against a fake knowledge service served by
an httpx mock transport. The service-side run, with the real routes, is in
services/knowledge/tests/test_eval_production.py."""

import json

import httpx
import pytest

from zs_eval import production
from zs_eval.cli import main

DOC_ID = "d-1"
VERSION_ID = "v-1"


def fake_service(answer_for, search_hits=True, calls=None):
    """A service that publishes on upload and answers by question text."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if calls is not None:
            calls.append((request.method, path))
        if request.method == "POST" and path == "/v1/documents":
            return httpx.Response(
                201,
                json={
                    "document": {"id": DOC_ID},
                    "version": {"id": VERSION_ID, "status": "published"},
                },
            )
        if request.method == "PUT" and path.endswith("/safety-critical"):
            return httpx.Response(200, json={})
        if path == "/v1/search":
            hit = [{"document_id": DOC_ID, "page": 1}] if search_hits else []
            return httpx.Response(200, json={"results": hit})
        if path == "/v1/answer":
            return httpx.Response(200, json=answer_for(json.loads(request.content)["question"]))
        if path.endswith("/withdraw"):
            return httpx.Response(200, json={})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def stack(transport):
    return production.Stack(
        "http://knowledge", secret="x" * 40, transport=transport, sleep=lambda s: None
    )


def answered(_question):
    return {
        "status": "answered",
        "citations": [{"document_id": DOC_ID, "page": 1, "quote": "a quote"}],
    }


def refused(_question):
    return {"status": "refused", "refusal": {"reason": "no_source"}}


@pytest.fixture
def corpus():
    return production.load_corpus(production.DEFAULT_CORPUS)


def test_rag06_the_default_corpus_loads_with_the_four_over_refusal_layouts(corpus):
    categories = {q.category for q in corpus.questions if q.answer}
    assert {"definition_bullets", "abbreviation", "folded", "long_document"} <= categories
    assert any(not q.answer for q in corpus.questions)


def test_rag06_a_corpus_is_one_directory_with_a_manifest(tmp_path):
    (tmp_path / "a.txt").write_text("Teksts", encoding="utf-8")
    (tmp_path / "manifest.yaml").write_text(
        "format_version: 1\ncorpus_id: tiny\n"
        "documents: [{id: a, file: a.txt, title: A}]\n"
        "questions: [{id: q, question: 'Kas?', expect: {answer: true, document: a}}]\n",
        encoding="utf-8",
    )
    loaded = production.load_corpus(tmp_path)
    assert (loaded.id, len(loaded.documents), len(loaded.questions)) == ("tiny", 1, 1)


def test_rag06_a_manifest_naming_a_missing_file_or_document_is_rejected(tmp_path):
    (tmp_path / "manifest.yaml").write_text(
        "format_version: 1\ncorpus_id: bad\ndocuments: [{id: a, file: gone.txt, title: A}]\n"
        "questions: []\n",
        encoding="utf-8",
    )
    with pytest.raises(production.CorpusError, match="does not exist"):
        production.load_corpus(tmp_path)


def test_ast01_every_answerable_question_answered_gives_no_over_refusal(corpus):
    def service(question):
        asked = next(q for q in corpus.questions if q.question == question)
        return answered(question) if asked.answer else refused(question)

    result = production.run(corpus, stack(fake_service(service)))
    m = result.metrics
    assert (m["hit_at_1"], m["hit_at_3"], m["citation_validity"]) == (1.0, 1.0, 1.0)
    assert (m["refusal_accuracy"], m["over_refusal"], m["errors"]) == (1.0, 0.0, 0)


def test_ast01_an_answerable_question_refused_counts_as_over_refusal(corpus):
    result = production.run(corpus, stack(fake_service(refused)))
    m = result.metrics
    assert m["over_refusal"] == 1.0
    assert m["refusal_accuracy"] == 1.0  # refusing everything is still correct where it should
    assert m["citation_validity"] == 0.0
    assert sum(r["refused"] for r in m["over_refusal_by_category"].values()) == m["answerable"]


def test_ast06_an_unsupported_question_that_gets_an_answer_lowers_refusal_accuracy(corpus):
    result = production.run(corpus, stack(fake_service(answered)))
    m = result.metrics
    assert m["refusal_accuracy"] == 0.0
    assert m["over_refusal"] == 0.0


def test_ast01_a_citation_to_another_document_is_not_valid(corpus):
    def other(_q):
        return {"status": "answered", "citations": [{"document_id": "x", "page": 1, "quote": "q"}]}

    result = production.run(corpus, stack(fake_service(other)))
    assert result.metrics["citation_validity"] == 0.0


def test_rag06_the_run_uploads_flags_asks_and_withdraws(corpus):
    calls = []
    production.run(corpus, stack(fake_service(refused, calls=calls)))
    assert calls.count(("POST", "/v1/documents")) == len(corpus.documents)
    flagged = [d for d in corpus.documents if d.safety_critical is not None]
    assert sum(p.endswith("/safety-critical") for _, p in calls) == len(flagged)
    assert ("POST", f"/v1/versions/{VERSION_ID}/withdraw") in calls
    kept = []
    production.run(corpus, stack(fake_service(refused, calls=kept)), keep=True)
    assert not any(p.endswith("/withdraw") for _, p in kept)


def test_rag06_the_run_sends_the_question_and_no_prompt_of_its_own(corpus):
    seen = []

    def spy(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/answer":
            seen.append(json.loads(request.content))
        return fake_service(refused).handle_request(request)

    production.run(corpus, stack(httpx.MockTransport(spy)))
    assert seen
    assert all(set(body) == {"question", "language"} for body in seen)


def test_rag06_a_429_is_retried_after_the_stated_wait():
    waits, state = [], {"n": 0}

    def handler(request):
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return httpx.Response(200, json={"status": "refused"})

    client = production.Stack(
        "http://k", secret="x" * 40, transport=httpx.MockTransport(handler), sleep=waits.append
    )
    assert client.answer("Kas?") == {"status": "refused"}
    assert waits == [7]


def test_rag06_a_lower_hit_rate_or_higher_over_refusal_is_a_regression():
    base = {
        "hit_at_1": 0.8,
        "hit_at_3": 0.9,
        "citation_validity": 1.0,
        "refusal_accuracy": 1.0,
        "over_refusal": 0.1,
        "errors": 0,
    }
    assert production.compare(base, base) == []
    better = {**base, "hit_at_1": 0.9, "over_refusal": 0.0}
    assert production.compare(better, base) == []
    worse = {**base, "hit_at_3": 0.8, "over_refusal": 0.2, "errors": 1}
    problems = production.compare(worse, base)
    assert [p.split()[0] for p in problems] == ["hit_at_3", "over_refusal", "errors"]


def test_rag06_the_report_names_over_refusal_as_its_own_number(corpus):
    result = production.run(corpus, stack(fake_service(refused)))
    text = production.format_report(result, production.compare(result.metrics, result.metrics))
    assert "over-refusal" in text and "answerable questions refused" in text
    assert "no regression against the baseline" in text


def test_rag06_the_command_exits_one_on_a_regression(corpus, tmp_path, monkeypatch, capsys):
    baseline = tmp_path / "base.json"
    baseline.write_text(
        json.dumps(
            {
                "corpus_id": "synthetic",
                "metrics": {
                    "hit_at_1": 1.0,
                    "hit_at_3": 1.0,
                    "citation_validity": 1.0,
                    "refusal_accuracy": 1.0,
                    "over_refusal": 0.0,
                    "errors": 0,
                },
            }
        ),
        encoding="utf-8",
    )
    transport = fake_service(refused)
    real = production.Stack
    monkeypatch.setenv("JWT_SECRET", "x" * 40)
    monkeypatch.delenv("EVAL_PRODUCTION_TOKEN", raising=False)
    monkeypatch.setattr(
        production, "Stack", lambda **kw: real(**kw, transport=transport, sleep=lambda s: None)
    )
    code = main(["production", "--baseline", str(baseline), "--no-save"])
    assert code == 1
    assert "REGRESSION over_refusal rose" in capsys.readouterr().out
