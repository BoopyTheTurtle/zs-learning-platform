"""AST-03, AST-05, SEC-03 (#228): a question scoped to one document retrieves from that document
only, the page in front of the learner ranks first, and the scope never widens access. A
safety-critical document keeps the answer quotes-only (ADR-0011)."""

import re

from tests import corpus
from tests.corpus import BLEEDING
from tests.test_answer import ask, quoting
from tests.test_answer_layout import upload_deck
from tests.test_safety_critical import put

SOURCE = re.compile(r"^Source (\d+): (.+)$", re.MULTILINE)
RULES = [
    ("h1", "Dienesta gaita"),
    ("p", "Zemessargam mācību dienā pienākas viena pārtikas deva, un to izsniedz noliktavā."),
]
OTHER = [
    ("h1", "Noliktava"),
    ("p", "Pārtikas devu noliktavā izsniedz tikai pret parakstu un tikai darba dienās."),
]


def published(items, classification="public", title="Dokuments", critical=False):
    """An approved document; a new document counts as safety-critical until its owner says not."""
    document_id, _ = corpus.upload_and_approve(items, classification, title)
    assert put(document_id, critical).status_code == 200
    return document_id


def scoped(document_id, question, page=None, **extra):
    scope = {"document_id": document_id, **({"page": page} if page else {})}
    return ask(question, scope=scope, **extra)


def labels(env) -> list[str]:
    return [
        label for _, label in SOURCE.findall(env.gateway.chat_calls[-1]["messages"][-1]["content"])
    ]


def test_ast05_a_scoped_question_retrieves_from_that_document_only(index_env):
    mine = published(RULES, title="Dienesta gaita")
    published(OTHER, title="Noliktava")
    index_env.gateway.replies = [quoting("deva")]
    body = scoped(mine, "Kas pienākas par pārtikas devu noliktavā?").json()
    assert body["status"] == "answered", body
    assert {c["document_id"] for c in body["citations"]} == {mine}
    assert not any("Noliktava" in line for line in labels(index_env))


def test_ast05_without_a_scope_both_documents_are_retrieved(index_env):
    published(RULES, title="Dienesta gaita")
    published(OTHER, title="Noliktava")
    index_env.gateway.replies = [quoting("deva")]
    ask("Kas pienākas par pārtikas devu noliktavā?")
    assert any("Noliktava" in line for line in labels(index_env))


def test_ast05_the_page_in_front_of_the_learner_ranks_first(index_env):
    deck = upload_deck()
    document_id = deck["document"]["id"]
    index_env.settings.answer_context_chars = 1  # the model reads the best passage alone
    seen = {}
    for page in (1, 2):
        index_env.gateway.replies = [quoting("zzz")]
        scoped(document_id, "žņaugs spiedošais pārsējs uzliek brūces", page=page)
        (seen[page],) = labels(index_env)
    assert "Žņaugs" in seen[1]
    assert "Spiedošais" in seen[2]


def test_sec03_a_document_above_the_clearance_answers_as_missing(index_env):
    secret = published(RULES, "restricted", "Dienesta gaita")
    index_env.gateway.replies = [quoting("deva")]
    body = scoped(secret, "Kas pienākas par pārtikas devu?", clearance="public").json()
    assert body["status"] == "refused" and body["refusal"]["reason"] == "off_topic"
    assert index_env.gateway.chat_calls == []
    unknown = scoped(corpus.new_id(), "Kas pienākas par pārtikas devu?").json()
    assert unknown["status"] == "refused" and unknown["refusal"]["reason"] == "off_topic"
    assert scoped(secret, "Kas pienākas par pārtikas devu?").json()["status"] == "answered"


def test_ast03_a_scoped_not_critical_document_may_explain(index_env):
    document_id = published(RULES, title="Dienesta gaita")
    quote = "Zemessargam mācību dienā pienākas viena pārtikas deva, un to izsniedz noliktavā."
    reply = f"[1] «{quote}»\nEXPLANATION\nDeva pienākas katru mācību dienu. [1]"
    index_env.gateway.replies = [lambda messages: reply]
    body = scoped(document_id, "Kas pienākas par pārtikas devu?").json()
    assert body["status"] == "answered", body
    assert body["mode"] == "explanation"


def test_ast03_a_scoped_safety_critical_document_stays_quotes_only(index_env):
    document_id = published(BLEEDING, title="Asiņošana", critical=True)
    index_env.gateway.replies = [quoting("žņaug")]
    body = scoped(document_id, "Kā apturēt asiņošanu ar žņaugu?").json()
    assert body.get("mode", "quotes") == "quotes"


def test_ast05_a_malformed_scope_is_rejected(index_env):
    for scope in (
        {},
        {"document_id": corpus.new_id(), "page": 0},
        {"document_id": "x"},
        {"document_id": corpus.new_id(), "other": 1},
    ):
        assert ask("Kas?", scope=scope).status_code == 422
