"""DOC-06, SEC-03, SEC-09 (#252): a document is restricted to the groups that need it.

Outside the audience a document does not exist: every route of the contract that returns document
content answers as for a missing document. The enumeration test below reads the contract, so a new
route fails it until it says how the audience applies to it.
"""

import re
import uuid
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.access import reach
from app.identity import Principal
from app.ingestion import render
from app.ingestion.blobstore import build_blob_store
from app.main import app
from app.search import chunks_by_id, named_documents, neighbours
from tests import corpus, files
from tests.conftest import make_token
from tests.corpus import BLEEDING, DUTY
from tests.test_answer import quoting
from tests.test_answer_context import FILLER
from tests.test_outcomes import gaps_token

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "knowledge.openapi.yaml"
METHODS = ("get", "post", "put", "delete", "patch")

# The restricted document: its own words, so a search for them finds nothing else.
SECRET_DOC = [
    ("h1", "Sakaru plāns"),
    ("h2", "Rezerves frekvences"),
    ("p", "Rezerves frekvenci izvēlas pēc sakaru plāna tabulas un ziņo komandierim."),
    ("h2", "Pārbaude"),
    ("p", "Sakaru pārbaudi veic katru rītu, un rezerves frekvenci pārbauda reizi nedēļā."),
    # A long section, so its chunks have neighbours.
    *(("p", line) for line in FILLER),
]
SECRET_TITLE = "Sakaru plāns vadam"
SECRET_WORDS = "rezerves frekvence sakaru plāns"


def person(sub, *roles, groups=(), clearance="restricted") -> TestClient:
    token = make_token(sub, *roles, clearance=clearance, groups=list(groups))
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


def outsiders() -> list[TestClient]:
    """A learner and an instructor with every clearance, in another group."""
    return [
        person("learner-out", "learner", groups=["grp-b"]),
        person("instr-out", "instructor", groups=["grp-b"]),
    ]


def member() -> TestClient:
    return person("learner-in", "learner", groups=["grp-a", "grp-c"])


def set_audience(document_id, group_ids, client=None):
    return (client or corpus.owner()).put(
        f"/v1/documents/{document_id}/audience", json={"group_ids": group_ids}
    )


def events(env, action="document.audience"):
    return [e for e in env.sink.events if e.action == action]


@pytest.fixture
def restricted(index_env):
    """A public document for group `grp-a`, uploaded by instr1, with one rendered page; and an open
    document beside it."""
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    document_id, version_id = corpus.upload_and_approve(SECRET_DOC, "public", SECRET_TITLE)
    assert set_audience(document_id, ["grp-a"]).status_code == 200
    with index_env.engine.begin() as conn:
        key = conn.execute(
            text("UPDATE document_versions SET page_count = 1 WHERE id = :v RETURNING blob_key"),
            {"v": version_id},
        ).scalar_one()
        conn.execute(text("UPDATE chunks SET page_start = 1, page_end = 1"))
    blobs = build_blob_store(index_env.settings)
    blobs.put(render.page_key(key, 1), b"\x89PNG fake page")
    blobs.put(render.pdf_key(key), b"%PDF-1.4 fake")
    index_env.sink.events.clear()
    index_env.document_id, index_env.version_id = document_id, version_id
    return index_env


# --- the routes of the contract ---

# Routes that name a document or a version: outside the audience they answer exactly as for an ID
# that names nothing. Each entry builds the request from (document ID, version ID).
BY_ID = {
    ("get", "/v1/documents/{document_id}/versions"): lambda d, v: (
        "GET",
        f"/v1/documents/{d}/versions",
        {},
    ),
    ("post", "/v1/documents/{document_id}/versions"): lambda d, v: (
        "POST",
        f"/v1/documents/{d}/versions",
        {"data": {"classification": "public"}, "files": {"file": ("b.txt", files.make_txt(DUTY))}},
    ),
    ("put", "/v1/documents/{document_id}/audience"): lambda d, v: (
        "PUT",
        f"/v1/documents/{d}/audience",
        {"json": {"group_ids": ["grp-b"]}},
    ),
    ("put", "/v1/documents/{document_id}/safety-critical"): lambda d, v: (
        "PUT",
        f"/v1/documents/{d}/safety-critical",
        {"json": {"safety_critical": False}},
    ),
    ("post", "/v1/versions/{version_id}/approve"): lambda d, v: (
        "POST",
        f"/v1/versions/{v}/approve",
        {},
    ),
    ("post", "/v1/versions/{version_id}/ingestion/retry"): lambda d, v: (
        "POST",
        f"/v1/versions/{v}/ingestion/retry",
        {},
    ),
    ("post", "/v1/versions/{version_id}/withdraw"): lambda d, v: (
        "POST",
        f"/v1/versions/{v}/withdraw",
        {},
    ),
    ("post", "/v1/versions/{version_id}/revoke"): lambda d, v: (
        "POST",
        f"/v1/versions/{v}/revoke",
        {},
    ),
    ("get", "/v1/versions/{version_id}"): lambda d, v: ("GET", f"/v1/versions/{v}", {}),
    ("get", "/v1/versions/{version_id}/chunks"): lambda d, v: (
        "GET",
        f"/v1/versions/{v}/chunks",
        {},
    ),
    ("get", "/v1/versions/{version_id}/original"): lambda d, v: (
        "GET",
        f"/v1/versions/{v}/original",
        {},
    ),
    ("get", "/v1/versions/{version_id}/pages"): lambda d, v: ("GET", f"/v1/versions/{v}/pages", {}),
    ("get", "/v1/versions/{version_id}/pages/{n}/image"): lambda d, v: (
        "GET",
        f"/v1/versions/{v}/pages/1/image",
        {},
    ),
    ("get", "/v1/versions/{version_id}/pages/{n}/text"): lambda d, v: (
        "GET",
        f"/v1/versions/{v}/pages/1/text",
        {},
    ),
    ("get", "/v1/versions/{version_id}/pdf"): lambda d, v: ("GET", f"/v1/versions/{v}/pdf", {}),
    ("put", "/v1/versions/{version_id}/classification"): lambda d, v: (
        "PUT",
        f"/v1/versions/{v}/classification",
        {"json": {"classification": "internal"}},
    ),
    ("post", "/v1/versions/{version_id}/reject"): lambda d, v: (
        "POST",
        f"/v1/versions/{v}/reject",
        {"json": {"reason": "other"}},
    ),
}
# Reads that hand back content of many documents: outside the audience the document is absent.
# Each has its own test below.
LISTS = {
    ("get", "/v1/documents"): "test_doc06_the_document_list_leaves_it_out",
    ("post", "/v1/search"): "test_doc06_search_never_finds_it_or_names_it",
    ("post", "/v1/answer"): "test_doc06_an_answer_never_reads_it",
    (
        "get",
        "/v1/gaps/refusals",
    ): "test_sec09_a_refusal_count_names_it_only_to_a_reader_who_reaches_it",
}
# Routes that return no document content.
NO_CONTENT = {
    ("get", "/health"),
    ("post", "/v1/documents"),  # creates a document; it reads none
    ("post", "/v1/answers/{answer_id}/rating"),  # takes a rating, returns it
    ("get", "/v1/gaps/empty-searches"),  # search terms and counts, no document
    # Outcomes (#249): a question and a scope ID, no document text, for a content owner only,
    # whom the audience leaves unbound.
    ("get", "/v1/answer-outcomes"),
    ("put", "/v1/answer-outcomes/{outcome_id}/eval-case"),
}
# Planned operations, not served yet. Each must join one of the sets above when it is served.
PLANNED_BY_OTHERS: set[tuple[str, str]] = set()


def contract_operations() -> set[tuple[str, str]]:
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    return {
        (method, path)
        for path, item in spec["paths"].items()
        for method in METHODS
        if method in item
    }


def test_sec03_every_route_of_the_contract_says_how_the_audience_applies():
    """A new route fails here until it is listed: by ID (answers as missing), a list (leaves the
    document out, with its own test), or no content."""
    listed = set(BY_ID) | set(LISTS) | NO_CONTENT | PLANNED_BY_OTHERS
    assert contract_operations() - listed == set()
    assert listed - contract_operations() == set()
    for name in LISTS.values():
        assert callable(globals().get(name)), name


def call(client: TestClient, request) -> tuple[int, object]:
    method, url, kwargs = request
    response = client.request(method, url, **kwargs)
    try:
        body = response.json()
    except ValueError:
        body = response.content
    return response.status_code, body


@pytest.mark.parametrize("operation", sorted(BY_ID), ids=lambda op: f"{op[0]} {op[1]}")
def test_doc06_outside_the_audience_a_route_answers_as_for_a_missing_document(
    restricted, operation
):
    build = BY_ID[operation]
    missing = build(uuid.uuid4(), uuid.uuid4())
    present = build(restricted.document_id, restricted.version_id)
    for client in outsiders():
        assert call(client, present) == call(client, missing), operation
    # Nothing changed: the audience, the flag, the classification, and the version stand.
    document = set_audience(restricted.document_id, ["grp-a"]).json()
    assert (document["audience"], document["safety_critical"]) == (["grp-a"], True)
    version = corpus.owner().get(f"/v1/versions/{restricted.version_id}").json()
    assert (version["status"], version["classification"]) == ("published", "public")
    assert events(restricted) == []


READS = [op for op in sorted(BY_ID) if op[0] == "get"]


@pytest.mark.parametrize("operation", READS, ids=lambda op: f"{op[0]} {op[1]}")
def test_doc06_the_creator_reaches_every_read_and_a_member_the_pages(restricted, operation):
    """The negative test above means something: the same requests return content to a reader the
    audience admits."""
    request = BY_ID[operation](restricted.document_id, restricted.version_id)
    creator = corpus.as_user("instructor", sub="instr1")
    status, _ = call(creator, request)
    assert status == 200, operation
    if "/pages" in operation[1] or operation[1].endswith("/pdf"):
        assert call(member(), request)[0] == 200, operation


# --- the deck text a course owner drafts from (#341) ---

DECK_READS = ("/v1/versions/{v}", "/v1/versions/{v}/chunks")


def test_aut02_doc06_an_instructor_the_audience_admits_reads_the_deck_text_of_a_published_version(
    restricted,
):
    """A course owner who did not upload the module's document drafts from it: core reads the
    version and its chunks with the owner's token."""
    owner_of_course = person("instr2", "instructor", groups=["grp-a"])
    version = owner_of_course.get(f"/v1/versions/{restricted.version_id}")
    assert version.status_code == 200, version.text
    assert version.json()["classification"] == "public"
    chunks = owner_of_course.get(f"/v1/versions/{restricted.version_id}/chunks")
    assert chunks.status_code == 200, chunks.text
    assert "Rezerves frekvenci" in " ".join(item["text"] for item in chunks.json()["items"])
    # The original file stays with the uploader and the curators.
    original = owner_of_course.get(f"/v1/versions/{restricted.version_id}/original")
    assert (original.status_code, original.json()["detail"]["code"]) == (
        403,
        "role_not_permitted",
    )


def test_aut02_doc06_outside_the_audience_or_the_clearance_the_deck_text_is_missing(restricted):
    _, internal_version = corpus.upload_and_approve(DUTY, "internal", "Dežūras kārtība")
    cases = [
        # Outside the audience.
        (person("instr-out", "instructor", groups=["grp-b"]), restricted.version_id),
        # Outside the clearance, though the audience is open to all.
        (person("instr2", "instructor", groups=["grp-a"], clearance="public"), internal_version),
    ]
    for client, version_id in cases:
        for path in DECK_READS:
            response = client.get(path.format(v=version_id))
            assert response.status_code == 404, (path, response.text)
            assert response.json()["detail"]["code"] == "version_not_found"


def test_aut02_doc06_a_version_that_is_not_published_stays_with_its_uploader_and_the_curators(
    restricted,
):
    corpus.leave_in_review(restricted, restricted.version_id)
    reader = person("instr2", "instructor", groups=["grp-a"])
    for path in DECK_READS:
        response = reader.get(path.format(v=restricted.version_id))
        assert (response.status_code, response.json()["detail"]["code"]) == (
            403,
            "role_not_permitted",
        ), path
        assert (
            corpus.as_user("instructor", sub="instr1")
            .get(path.format(v=restricted.version_id))
            .status_code
            == 200
        )


def test_aut02_doc06_a_learner_and_the_ai_service_still_cannot_read_the_deck_text(restricted):
    for client in (member(), person("service:ai", "instructor", "content_owner")):
        for path in DECK_READS:
            assert client.get(path.format(v=restricted.version_id)).status_code == 403, path


# --- lists, search, and answers ---


def test_doc06_the_document_list_leaves_it_out(restricted):
    for client in (person("instr-out", "instructor", groups=["grp-b"]),):
        titles = [d["title"] for d in client.get("/v1/documents").json()]
        assert titles == ["Asiņošanas kontrole"]
    inside = person("instr-in", "instructor", groups=["grp-a"]).get("/v1/documents").json()
    assert sorted(d["title"] for d in inside) == sorted(["Asiņošanas kontrole", SECRET_TITLE])
    listed = {d["title"]: d["audience"] for d in corpus.owner().get("/v1/documents").json()}
    assert listed == {"Asiņošanas kontrole": [], SECRET_TITLE: ["grp-a"]}


def found_documents(response) -> set[str]:
    assert response.status_code == 200, response.text
    return {r["document_id"] for r in response.json()["results"]}


def test_doc06_search_never_finds_it_or_names_it(restricted):
    hidden = restricted.document_id
    for client in outsiders():
        assert hidden not in found_documents(
            client.post("/v1/search", json={"query": SECRET_WORDS})
        )
        # Naming the title makes it lead for a reader it admits, and changes nothing here.
        named = client.post("/v1/search", json={"query": f"{SECRET_TITLE} žņaugs"})
        assert hidden not in found_documents(named)
        scoped = client.post("/v1/search", json={"query": SECRET_WORDS, "document_id": hidden})
        elsewhere = client.post(
            "/v1/search", json={"query": SECRET_WORDS, "document_id": corpus.new_id()}
        )
        assert scoped.json() == elsewhere.json()
    assert hidden in found_documents(member().post("/v1/search", json={"query": SECRET_WORDS}))
    creator = corpus.as_user("instructor", sub="instr1")
    assert hidden in found_documents(creator.post("/v1/search", json={"query": SECRET_WORDS}))


def test_doc06_search_with_keywords_only_leaves_it_out_too(restricted):
    from app.gateway import GatewayError

    restricted.gateway.fail_embeddings = GatewayError("down")
    for client in outsiders():
        response = client.post("/v1/search", json={"query": SECRET_WORDS})
        assert response.json()["mode"] == "keyword"
        assert restricted.document_id not in found_documents(response)
    assert restricted.document_id in found_documents(
        member().post("/v1/search", json={"query": SECRET_WORDS})
    )


def test_doc06_an_answer_never_reads_it(restricted):
    restricted.gateway.replies = [quoting("frekvenci")]
    question = "Kā izvēlas rezerves frekvenci pēc sakaru plāna?"
    for client in outsiders():
        response = client.post("/v1/answer", json={"question": question})
        assert response.json()["status"] == "refused", response.text
        scoped = client.post(
            "/v1/answer",
            json={"question": question, "scope": {"document_id": restricted.document_id}},
        )
        elsewhere = client.post(
            "/v1/answer", json={"question": question, "scope": {"document_id": corpus.new_id()}}
        )
        assert scoped.json()["refusal"] == elsewhere.json()["refusal"]
    assert all("frekvenc" not in str(c["messages"]) for c in restricted.gateway.chat_calls)

    answered = member().post("/v1/answer", json={"question": question}).json()
    assert answered["status"] == "answered", answered
    assert answered["citations"][0]["document_id"] == restricted.document_id


def test_doc06_a_follow_up_cannot_bring_its_chunks_back_by_id(restricted):
    with restricted.engine.connect() as conn:
        ids = [
            str(row.id)
            for row in conn.execute(
                text("SELECT id FROM chunks WHERE document_id = :d"),
                {"d": restricted.document_id},
            )
        ]
    restricted.gateway.replies = ["NO_ANSWER"]
    response = outsiders()[0].post(
        "/v1/answer",
        json={
            "question": "Un ko vēl?",
            "previous": {"question": "Kas ir sakaru plāns?", "chunk_ids": ids},
        },
    )
    assert response.status_code == 200, response.text
    assert all("frekvenc" not in str(c["messages"]) for c in restricted.gateway.chat_calls)


OUT = Principal(
    sub="learner-out", roles=frozenset({"learner"}), clearance="restricted", groups=("grp-b",)
)
IN = Principal(
    sub="learner-in", roles=frozenset({"learner"}), clearance="restricted", groups=("grp-a",)
)


def test_sec03_neighbours_chunks_by_id_and_named_titles_carry_the_predicate(restricted):
    """The statements the answer route calls, called directly with chunks of the document."""
    with restricted.engine.connect() as conn:
        ids = list(
            conn.execute(
                text("SELECT id FROM chunks WHERE document_id = :d ORDER BY ordinal"),
                {"d": restricted.document_id},
            ).scalars()
        )
    with restricted.ro_engine.connect() as conn:
        assert neighbours(conn, chunk_ids=ids, principal=OUT) == {}
        assert chunks_by_id(conn, chunk_ids=ids, principal=OUT) == []
        assert uuid.UUID(restricted.document_id) not in named_documents(conn, SECRET_TITLE, OUT)
        assert len(chunks_by_id(conn, chunk_ids=ids, principal=IN)) == len(ids)
        assert uuid.UUID(restricted.document_id) in named_documents(conn, SECRET_TITLE, IN)
        assert neighbours(conn, chunk_ids=ids, principal=IN) != {}


# Relations whose rows hold document content: the chunk view, and the tables behind it.
CONTENT_RELATION = re.compile(r"\b(published_chunks|chunks|documents)\b")


def test_sec03_every_statement_that_reads_document_content_carries_the_predicate(restricted):
    """Every route that reads content, run as an outsider, a member, the creator, and core; every
    SELECT they send that touches a content relation carries the audience half of the predicate.
    A statement that forgets it fails here even when a later statement would hide the leak. (A
    curator's statements carry the clearance half only; the audience leaves them unbound.)"""
    from sqlalchemy import event

    from app.gateway import GatewayError

    seen: list[str] = []

    def record(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    engines = (restricted.engine, restricted.ro_engine)
    for engine in engines:
        event.listen(engine, "before_cursor_execute", record)
    try:
        restricted.gateway.replies = [quoting("frekvenci")]
        with restricted.engine.connect() as conn:
            ids = [
                str(i)
                for i in conn.execute(
                    text("SELECT id FROM chunks WHERE document_id = :d"),
                    {"d": restricted.document_id},
                ).scalars()
            ]
        seen.clear()
        creator = corpus.as_user("instructor", sub="instr1")
        for client in (*outsiders(), member(), creator):
            client.get("/v1/documents")
            for op in READS:
                call(client, BY_ID[op](restricted.document_id, restricted.version_id))
            client.post("/v1/search", json={"query": f"{SECRET_TITLE} {SECRET_WORDS}"})
            client.post(
                "/v1/answer",
                json={
                    "question": "Kā izvēlas rezerves frekvenci?",
                    "previous": {"question": "Kas ir sakaru plāns?", "chunk_ids": ids},
                },
            )
        restricted.gateway.fail_embeddings = GatewayError("down")
        member().post("/v1/search", json={"query": SECRET_WORDS})
        TestClient(app, headers={"Authorization": f"Bearer {gaps_token()}"}).get(
            "/v1/gaps/refusals?min_count=1"
        )
    finally:
        for engine in engines:
            event.remove(engine, "before_cursor_execute", record)
    reads = [s for s in seen if s.lstrip().upper().startswith("SELECT")]
    content = [s for s in reads if CONTENT_RELATION.search(s)]
    assert len(content) > 30  # the routes above did read content
    # `active_embeddings`: the dense ranker's statement over chunks (#253).
    for statement in ("published_chunks", "tsv_stem @@", "active_embeddings", "document_title"):
        assert any(statement in s for s in content), statement
    assert [s for s in content if "document_reach" not in s] == []


def test_sec09_a_refusal_count_names_it_only_to_a_reader_who_reaches_it(restricted):
    restricted.gateway.replies = ["NO_ANSWER"]
    for _ in range(2):
        member().post(
            "/v1/answer",
            json={"question": "Kā lido putni?", "scope": {"document_id": restricted.document_id}},
        )

    def named(client) -> list[str]:
        body = client.get("/v1/gaps/refusals").json()
        return [d["document_id"] for t in body["topics"] for d in t["documents"]]

    core = TestClient(app, headers={"Authorization": f"Bearer {gaps_token()}"})
    assert named(core) == []  # a service principal reaches only documents open to all
    assert named(corpus.owner()) == [restricted.document_id]


def test_doc06_a_hosted_provider_still_gets_the_classification_of_what_it_reads(restricted):
    """The audience narrows who reads a document; it never lowers how the gateway classes the
    call, so a hosted provider still receives public text only (ADR-0014)."""
    restricted.settings.query_classification = "public"  # a showcase that scripts its questions
    internal, _ = corpus.upload_and_approve(DUTY, "internal", "Dienesta kārtība")
    assert set_audience(internal, ["grp-a"]).status_code == 200
    restricted.gateway.replies = [quoting("sardzes")]
    response = member().post("/v1/answer", json={"question": "Kad notiek sardzes maiņa?"})
    assert response.json()["status"] == "answered", response.text
    assert restricted.gateway.chat_calls[-1]["classification"] == "internal"
    # A public document with an audience is still public text.
    restricted.gateway.replies = [quoting("frekvenci")]
    response = member().post(
        "/v1/answer", json={"question": "Kā izvēlas rezerves frekvenci pēc sakaru plāna?"}
    )
    assert response.json()["status"] == "answered", response.text
    assert restricted.gateway.chat_calls[-1]["classification"] == "public"


# --- who reaches it ---


def test_doc06_a_service_principal_reaches_only_documents_open_to_all(restricted):
    service = person("service:ai", "ai_service")
    assert restricted.document_id not in found_documents(
        service.post("/v1/search", json={"query": SECRET_WORDS})
    )
    assert set_audience(restricted.document_id, []).status_code == 200
    assert restricted.document_id in found_documents(
        service.post("/v1/search", json={"query": SECRET_WORDS})
    )


def test_doc06_the_predicate_leaves_curators_unbound_and_binds_a_service_with_a_curator_role():
    assert (
        "document_reach"
        not in reach(
            Principal(sub="owner1", roles=frozenset({"content_owner"}), clearance="public")
        ).sql
    )
    service = reach(Principal(sub="service:x", roles=frozenset({"admin"}), clearance="public"))
    assert "document_reach" in service.sql and "reach_sub" not in service.params


# --- setting the audience ---


def test_doc06_an_audience_change_is_audited_and_applies_at_the_next_request(restricted):
    outsider = outsiders()[0]
    assert restricted.document_id not in found_documents(
        outsider.post("/v1/search", json={"query": SECRET_WORDS})
    )
    response = set_audience(restricted.document_id, ["grp-b", "grp-a"])
    assert response.status_code == 200, response.text
    assert response.json()["audience"] == ["grp-a", "grp-b"]
    assert restricted.document_id in found_documents(
        outsider.post("/v1/search", json={"query": SECRET_WORDS})
    )
    set_audience(restricted.document_id, ["grp-c"])
    assert restricted.document_id not in found_documents(
        outsider.post("/v1/search", json={"query": SECRET_WORDS})
    )
    assert [(e.actor, e.target, e.detail) for e in events(restricted)] == [
        ("owner1", restricted.document_id, {"added": ["grp-b"], "removed": []}),
        ("owner1", restricted.document_id, {"added": ["grp-c"], "removed": ["grp-a", "grp-b"]}),
    ]


def test_doc06_the_same_audience_writes_no_event(restricted):
    assert set_audience(restricted.document_id, ["grp-a"]).status_code == 200
    assert events(restricted) == []


def test_sec03_who_may_set_the_audience(restricted):
    document_id = restricted.document_id
    # Another instructor in the audience may read the document but not change who reads it.
    other = person("instr2", "instructor", groups=["grp-a"])
    assert set_audience(document_id, ["grp-a"], other).json()["detail"]["code"] == (
        "role_not_permitted"
    )
    # The creator names only groups from their own token.
    creator = person("instr1", "instructor", groups=["grp-a", "grp-d"])
    refused = set_audience(document_id, ["grp-x"], creator)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (
        422,
        "audience_group_not_allowed",
    )
    assert set_audience(document_id, ["grp-d"], creator).json()["audience"] == ["grp-d"]
    # A learner and a service principal never manage documents.
    for client in (member(), person("service:ai", "content_owner")):
        assert set_audience(document_id, [], client).status_code == 403
    # An administrator names any group.
    admin = person("admin1", "admin")
    assert set_audience(document_id, ["grp-zz"], admin).json()["audience"] == ["grp-zz"]


@pytest.mark.parametrize(
    "group_ids",
    [["grp-a", "grp-a"], [""], ["x" * 65], [f"g{i}" for i in range(51)], [" grp-a"]],
)
def test_doc06_an_invalid_audience_is_refused(restricted, group_ids):
    response = set_audience(restricted.document_id, group_ids)
    assert (response.status_code, response.json()["detail"]["code"]) == (422, "audience_invalid")


def test_doc06_the_upload_names_the_audience_and_writes_the_event(index_env):
    instructor = person("instr3", "instructor", groups=["grp-a"])
    form = {"title": "Ar auditoriju", "classification": "public", "audience": ["grp-a"]}
    response = instructor.post(
        "/v1/documents", data=form, files={"file": ("a.txt", files.make_txt(SECRET_DOC))}
    )
    assert response.status_code == 202, response.text
    document = response.json()["document"]
    assert document["audience"] == ["grp-a"]
    [event] = events(index_env)
    assert (event.actor, event.target, event.detail) == (
        "instr3",
        document["id"],
        {"added": ["grp-a"], "removed": []},
    )
    # A new version keeps the audience.
    version = instructor.post(
        f"/v1/documents/{document['id']}/versions",
        files={"file": ("b.txt", files.make_txt(DUTY))},
    )
    assert version.json()["document"]["audience"] == ["grp-a"]
    assert len(events(index_env)) == 1


def test_doc06_an_upload_for_a_group_the_instructor_is_not_in_stores_nothing(index_env):
    instructor = person("instr3", "instructor", groups=["grp-a"])
    form = {"title": "Svešai grupai", "classification": "public", "audience": ["grp-b"]}
    response = instructor.post(
        "/v1/documents", data=form, files={"file": ("a.txt", files.make_txt(SECRET_DOC))}
    )
    assert (response.status_code, response.json()["detail"]["code"]) == (
        422,
        "audience_group_not_allowed",
    )
    assert corpus.owner().get("/v1/documents").json() == []
    assert events(index_env) == []


def test_doc06_an_upload_without_an_audience_is_open_to_the_clearance(index_env):
    uploaded = corpus.upload(BLEEDING, "public", "Atvērts")
    assert uploaded["document"]["audience"] == []
    assert events(index_env) == []
