"""CNT-05, INT-04: core confirms a module's document through the knowledge API only."""

from uuid import uuid4

import httpx
import pytest

from app.knowledge_client import HttpKnowledgeCatalog, KnowledgeUnavailable, UnknownDocument
from tests.courses_helpers import CURRENT_VERSION, DOC, OLD_VERSION, PAGES, version

VERSIONS = [version(DOC, CURRENT_VERSION, "published"), version(DOC, OLD_VERSION, "superseded")]


def answering(monkeypatch, status, payload=None, calls=None):
    def get(url, headers, timeout):
        if calls is not None:
            calls.append((url, headers, timeout))
        return httpx.Response(status, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)


def test_int04_core_asks_knowledge_for_the_versions_with_the_callers_token(monkeypatch):
    calls = []
    answering(monkeypatch, 200, VERSIONS, calls)
    linked = HttpKnowledgeCatalog("http://knowledge:8002/", 2.0).resolve("tok", DOC, None)
    assert (linked.version_id, linked.page_count) == (CURRENT_VERSION, PAGES)
    assert calls == [
        (f"http://knowledge:8002/v1/documents/{DOC}/versions", {"Authorization": "Bearer tok"}, 2.0)
    ]


def test_cnt05_an_older_version_is_not_current(monkeypatch):
    answering(monkeypatch, 200, VERSIONS)
    with pytest.raises(UnknownDocument):
        HttpKnowledgeCatalog("http://k").resolve("t", DOC, OLD_VERSION)


def test_cnt05_the_pre_rename_status_still_counts(monkeypatch):
    answering(monkeypatch, 200, [version(DOC, CURRENT_VERSION, "approved")])
    assert HttpKnowledgeCatalog("http://k").resolve("t", DOC, None).version_id == CURRENT_VERSION


def test_int04_a_document_without_a_current_version_is_unknown(monkeypatch):
    answering(monkeypatch, 200, [version(DOC, OLD_VERSION, "withdrawn")])
    with pytest.raises(UnknownDocument):
        HttpKnowledgeCatalog("http://k").resolve("t", DOC, None)


def test_int04_a_missing_document_is_unknown(monkeypatch):
    answering(monkeypatch, 404, {"detail": "no"})
    with pytest.raises(UnknownDocument):
        HttpKnowledgeCatalog("http://k").resolve("t", uuid4(), None)


@pytest.mark.parametrize("status", [401, 403, 500, 503])
def test_int04_a_refusal_or_failure_is_not_an_unknown_document(monkeypatch, status):
    answering(monkeypatch, status, {})
    with pytest.raises(KnowledgeUnavailable):
        HttpKnowledgeCatalog("http://k").resolve("t", DOC, None)


def test_int04_a_dead_connection_is_unavailable(monkeypatch):
    def get(url, headers, timeout):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", get)
    with pytest.raises(KnowledgeUnavailable):
        HttpKnowledgeCatalog("http://k").resolve("t", DOC, None)
