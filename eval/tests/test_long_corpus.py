"""AST-01, AST-07, RAG-06 (#270): unit scoring, per-document scoring, and the on-demand fetch of a
public corpus. The fetch runs against a mock transport; no network."""

import hashlib

import httpx
import pytest

from zs_eval import fetch, production

PDF = b"%PDF-1.7\n" + b"x" * 100
SHA = hashlib.sha256(PDF).hexdigest()


def write_corpus(tmp_path, sha=SHA, url="https://www.nato.int/a.pdf"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "manifest.yaml").write_text(
        "format_version: 1\ncorpus_id: pub\nfiles_dir_env: ZS_CORPUS_DIR\n"
        "documents:\n"
        f"  - {{id: a, file: a.pdf, title: A, source: {{url: '{url}', sha256: '{sha}'}}}}\n"
        "questions:\n"
        "  - id: q\n    question: 'Kas?'\n"
        "    expect: {answer: true, document: a, units: ['Annex B', '14.3']}\n",
        encoding="utf-8",
    )
    return tmp_path


def served(data=PDF, status=200):
    return httpx.MockTransport(lambda request: httpx.Response(status, content=data))


@pytest.mark.parametrize(
    ("path", "ok"),
    [
        (["1 Intro", "14.3 Evacuation"], True),
        (["14.3. Evacuation"], True),
        (["14.3.1 Casualty"], False),
        (["14.30 Other"], False),
        (["Annex B Glossary"], True),
        (["annex b"], True),
        (["Annex BB"], False),
        ([], False),
    ],
)
def test_ast07_a_result_matches_a_unit_by_its_last_heading(path, ok):
    assert production.unit_matches(path, ("Annex B", "14.3")) is ok


def test_ast01_a_manifest_without_its_files_loads_for_a_check(tmp_path):
    corpus = production.load_corpus(write_corpus(tmp_path), require_files=False)
    assert corpus.questions[0].units == ("Annex B", "14.3")
    assert corpus.documents[0].source["sha256"] == SHA
    with pytest.raises(production.CorpusError, match="ZS_CORPUS_DIR"):
        production.load_corpus(tmp_path)


def test_rag06_the_corpus_files_come_from_the_directory_the_manifest_names(tmp_path, monkeypatch):
    files = tmp_path / "files"
    files.mkdir()
    (files / "a.pdf").write_bytes(PDF)
    monkeypatch.setenv("ZS_CORPUS_DIR", str(files))
    corpus = production.load_corpus(write_corpus(tmp_path))
    assert corpus.documents[0].path == files / "a.pdf"
    assert production.verify_files(corpus) == []
    (files / "a.pdf").write_bytes(PDF + b"y")
    assert "sha256 differs" in production.verify_files(corpus)[0]


def test_ast07_unit_and_document_scores_come_from_search_results():
    q = production.Question("q", "Kas?", "deep", True, document="a", units=("14.3",), recorded=None)
    other = production.Question("r", "Kur?", "deep", True, document="b")

    class Fake:
        def __init__(self, results):
            self.results = results

        def search(self, query, top_k):
            return {"results": self.results}

        def answer(self, question):
            return {"status": "refused"}

    uploaded = {"a": "id-a", "b": "id-b"}
    hits = [
        {"document_id": "id-a", "page": 3, "heading_path": ["14.2 Other"]},
        {"document_id": "id-a", "page": 60, "heading_path": ["14", "14.3 Right"]},
    ]
    first = production.ask(q, Fake(hits), uploaded, 5)
    assert (first.hit_rank, first.unit_rank) == (1, 2)
    second = production.ask(other, Fake(hits), uploaded, 5)
    assert second.hit_rank is None
    m = production.metrics([first, second])
    assert m["unit_questions"] == 1
    assert (m["unit_hit_at_1"], m["unit_hit_at_3"]) == (0.0, 1.0)
    assert m["by_document"]["a"] == {"asked": 1, "hit_at_1": 1, "hit_at_3": 1}
    assert m["by_document"]["b"] == {"asked": 1, "hit_at_1": 0, "hit_at_3": 0}


def test_ast07_a_corpus_without_unit_questions_keeps_its_old_metrics():
    out = production.Outcome(production.Question("q", "K?", "plain", True, document="a"))
    assert "unit_hit_at_1" not in production.metrics([out])


def test_rag06_a_lower_unit_hit_rate_is_a_regression():
    base = {
        "hit_at_1": 1.0,
        "hit_at_3": 1.0,
        "unit_hit_at_1": 0.8,
        "unit_hit_at_3": 0.9,
        "citation_validity": 1.0,
        "refusal_accuracy": 1.0,
        "over_refusal": 0.0,
        "errors": 0,
    }
    assert production.compare(base, base) == []
    assert production.compare({**base, "unit_hit_at_1": 0.7}, base)[0].startswith("unit_hit_at_1")


def test_ast01_the_fetch_stores_files_and_checks_the_recorded_checksum(tmp_path):
    corpus = production.load_corpus(write_corpus(tmp_path / "c"), require_files=False)
    dest = tmp_path / "dl"
    got = fetch.fetch(corpus, dest, transport=served(), sleep=lambda s: None)
    assert [(g.doc_id, g.bytes, g.sha256, g.checked) for g in got] == [("a", len(PDF), SHA, True)]
    assert (dest / "a.pdf").read_bytes() == PDF


def test_ast01_the_fetch_refuses_in_closed_mode(tmp_path, monkeypatch):
    corpus = production.load_corpus(write_corpus(tmp_path / "c"), require_files=False)
    monkeypatch.setenv("ZS_CLOSED_MODE", "true")
    calls = []

    def spy(request):
        calls.append(request)
        return httpx.Response(200, content=PDF)

    with pytest.raises(fetch.FetchRefused, match="closed mode"):
        fetch.fetch(corpus, tmp_path / "dl", transport=httpx.MockTransport(spy))
    assert calls == [] and not (tmp_path / "dl").exists()


def test_ast01_the_fetch_refuses_a_changed_file_a_foreign_host_and_a_path_in_the_repo(tmp_path):
    changed = production.load_corpus(
        write_corpus(tmp_path / "c", sha="0" * 64), require_files=False
    )
    with pytest.raises(fetch.FetchRefused, match="differs"):
        fetch.fetch(changed, tmp_path / "dl", transport=served(), sleep=lambda s: None)
    assert not (tmp_path / "dl" / "a.pdf").exists()
    foreign = production.load_corpus(
        write_corpus(tmp_path / "f", url="https://example.com/a.pdf"), require_files=False
    )
    with pytest.raises(fetch.FetchRefused, match="only https"):
        fetch.fetch(foreign, tmp_path / "dl2", transport=served())
    good = production.load_corpus(write_corpus(tmp_path / "g"), require_files=False)
    with pytest.raises(fetch.FetchRefused, match="inside the repository"):
        fetch.fetch(good, fetch.REPO_ROOT / "eval" / "downloaded", transport=served())


def test_ast01_the_fetch_refuses_a_download_that_is_not_a_pdf(tmp_path):
    corpus = production.load_corpus(write_corpus(tmp_path / "c"), require_files=False)
    with pytest.raises(fetch.FetchRefused, match="not a PDF"):
        fetch.fetch(corpus, tmp_path / "dl", transport=served(b"<html>"), sleep=lambda s: None)
