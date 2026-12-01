"""AST-01, AST-06, RAG-06 (#223): the eval harness's production mode runs against this service's
real upload, search, and answer routes, with the fake gateway replaying recorded replies, and fails
on a regression against the stored baseline. No model is called.

The harness lives in `eval/` and holds no service code. Here its HTTP client is pointed at the app
through a transport, so the routes are the ones the stack serves."""

import itertools
import os
import re
import sys
import uuid
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import repo
from app.main import app
from tests.conftest import SECRET

EVAL = Path(__file__).resolve().parents[3] / "eval"
sys.path.insert(0, str(EVAL))

from zs_eval import production  # noqa: E402

PASSAGE = re.compile(r"^\[(\d+)\] (.*?)(?=^\[\d+\] |\Z)", re.MULTILINE | re.DOTALL)


class AppTransport(httpx.BaseTransport):
    """Send the harness's requests to the app in this process."""

    def __init__(self) -> None:
        self.client = TestClient(app)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        headers = {k: v for k, v in request.headers.items() if k.lower() != "host"}
        response = self.client.request(
            request.method, request.url.raw_path.decode(), headers=headers, content=request.read()
        )
        return httpx.Response(
            response.status_code, headers=response.headers.raw, content=response.content
        )


@pytest.fixture(autouse=True)
def stable_ids(monkeypatch):
    """Chunk ids in upload order, so a run repeats exactly (RAG-06).

    Search breaks equal scores by chunk id. The fake gateway's hashed bags of word stems leave many
    chunks with equal scores, and with random ids (uuid4) the winner of a tie changed from run to
    run: the synthetic baseline test failed in about one run in eight, hit@1 of "Kas ir ZS?" going
    from rank 1 to rank 2 while every rate stayed otherwise the same. Ids that grow in upload order
    make the winner the first chunk uploaded, on every run."""
    counter = itertools.count(1)

    class SequentialIds:
        def __getattr__(self, name):
            return getattr(uuid, name)

        @staticmethod
        def uuid4():
            return uuid.UUID(int=next(counter))

    monkeypatch.setattr(repo, "uuid", SequentialIds())


def recorded_replies(corpus):
    """The fake model: it finds which corpus question the prompt carries and replays the quotes
    recorded for it, numbered the way the prompt numbered the passages."""
    by_text = {q.question: q for q in corpus.questions}

    def reply(messages):
        prompt = messages[-1]["content"]
        asked = next((q for text, q in by_text.items() if text in prompt), None)
        if asked is None or not asked.recorded:
            return "NO_ANSWER"
        passages = PASSAGE.findall(prompt)
        lines = []
        for quote in asked.recorded:
            number = next((n for n, text in passages if quote in text), None)
            if number is None:
                continue
            lines.append(f"[{number}] «{quote}»")
        return "\n".join(lines) or "NO_ANSWER"

    return reply


def run_corpus(env, corpus, reply=None):
    env.gateway.replies = [reply or recorded_replies(corpus)]
    stack = production.Stack(
        "http://testserver", secret=SECRET, transport=AppTransport(), sleep=lambda s: None
    )
    return production.run(corpus, stack, keep=True)


@pytest.fixture
def synthetic():
    return production.load_corpus(production.DEFAULT_CORPUS)


def test_rag06_the_production_routes_meet_the_stored_baseline(index_env, synthetic):
    result = run_corpus(index_env, synthetic)
    baseline = production.read_baseline(production.baseline_path(synthetic))
    assert production.compare(result.metrics, baseline) == [], production.format_report(result)


def test_ast01_answerable_questions_are_answered_in_every_layout(index_env, synthetic):
    result = run_corpus(index_env, synthetic)
    refused = [o.question.id for o in result.outcomes if o.wrong_refusal]
    assert refused == [], production.format_report(result)
    assert result.metrics["over_refusal"] == 0.0
    categories = {o.question.category for o in result.outcomes if o.question.answer}
    assert {"definition_bullets", "abbreviation", "folded", "long_document"} <= categories


def test_ast06_questions_the_material_does_not_cover_are_refused(index_env, synthetic):
    result = run_corpus(index_env, synthetic)
    answered = [o.question.id for o in result.outcomes if not o.question.answer and not o.refused]
    assert answered == [], production.format_report(result)
    medic = next(o for o in result.outcomes if o.question.id == "refuse-medic")
    assert medic.reason == "medic_level"


def test_rag06_a_strict_model_reply_shows_as_over_refusal_and_fails_the_baseline(
    index_env, synthetic
):
    result = run_corpus(index_env, synthetic, reply=lambda messages: "NO_ANSWER")
    metrics = result.metrics
    assert metrics["over_refusal"] == 1.0
    baseline = production.read_baseline(production.baseline_path(synthetic))
    problems = production.compare(metrics, baseline)
    assert any(p.startswith("over_refusal rose") for p in problems)
    assert any(p.startswith("citation_validity fell") for p in problems)


LONG = production.CORPORA_DIR / "synthetic-long"


@pytest.fixture
def synthetic_long():
    return production.load_corpus(LONG)


def test_rag06_the_long_document_meets_its_stored_baseline(index_env, synthetic_long):
    result = run_corpus(index_env, synthetic_long)
    baseline = production.read_baseline(production.baseline_path(synthetic_long))
    assert production.compare(result.metrics, baseline) == [], production.format_report(result)


def test_ast01_answers_deep_in_a_long_document_and_in_its_annexes_are_not_refused(
    index_env, synthetic_long
):
    result = run_corpus(index_env, synthetic_long)
    refused = [o.question.id for o in result.outcomes if o.wrong_refusal]
    assert refused == [], production.format_report(result)
    categories = {o.question.category for o in result.outcomes if o.question.answer}
    assert {"long_document", "annex"} <= categories
    unsupported = [o for o in result.outcomes if not o.question.answer]
    assert unsupported and all(o.refused for o in unsupported)


def test_ast07_every_deep_question_finds_its_document_and_most_find_their_unit(
    index_env, synthetic_long
):
    result = run_corpus(index_env, synthetic_long)
    m = result.metrics
    assert m["hit_at_3"] == 1.0, production.format_report(result)
    assert m["unit_questions"] == m["answerable"]
    assert m["unit_hit_at_3"] >= 0.9, production.format_report(result)
    assert m["by_document"]["rules"]["asked"] == m["answerable"]


@pytest.mark.skipif(
    not os.environ.get(production.CORPUS_DIR_ENV),
    reason="the public corpus is fetched on demand and never runs in CI",
)
def test_rag06_the_public_corpus_runs_locally_against_its_baseline(index_env):
    corpus = production.load_corpus(production.CORPORA_DIR / "public-long")
    assert production.verify_files(corpus) == []
    result = run_corpus(index_env, corpus)
    baseline = production.read_baseline(production.baseline_path(corpus))
    assert production.compare(result.metrics, baseline) == [], production.format_report(result)
