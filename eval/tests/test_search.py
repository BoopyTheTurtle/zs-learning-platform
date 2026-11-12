import json
from pathlib import Path

import httpx
import jwt
import pytest

from zs_eval import search
from zs_eval.search import Expect, Query, QueryFileError, QueryResult

DECK_3 = "LV_3. modulis_CUF_2026.pptx"
DECK_1213 = "LV_12.-13. modulis_galvas un acs ievainojumi.pptx"
DECK_6 = "LV_6. modulis_dzīvībai bīstamas asiņošanas kontrole_2026.pptx"


def passage(title: str, page: int, score: float = 0.5, snippet: str = "…") -> dict:
    return {"document_title": title, "page": page, "score": score, "snippet": snippet}


class FakeSearch:
    """Stands in for SearchClient: answers each query from a table, records what it was asked."""

    def __init__(self, table: dict[str, list[dict]], mode: str = "hybrid") -> None:
        self.table = table
        self.mode = mode
        self.asked: list[tuple[str, int]] = []
        self.url = "http://fake"

    def search(self, query: str, top_k: int = 5) -> dict:
        self.asked.append((query, top_k))
        return {"query": query, "mode": self.mode, "results": self.table.get(query, [])}


def query(qid: str = "q1", text: str = "Cik ātri?", document: str = DECK_3, pages=13) -> Query:
    return Query(
        id=qid,
        query=text,
        expect=(Expect(document, search.parse_pages(pages)),),
        status="draft, unreviewed",
    )


# --- query files -----------------------------------------------------------------------------


def test_shipped_query_files_load_AST_07():
    queries = search.load()
    assert 15 <= len(queries) <= 25
    assert all(q.status in search.STATUSES for q in queries)
    assert len({q.id for q in queries}) == len(queries)


def test_shipped_queries_cover_many_decks_and_cross_modules():
    queries = search.load()
    decks = {e.document for q in queries for e in q.expect}
    assert len(decks) >= 12
    assert sum(len(q.expect) > 1 for q in queries) >= 4


def test_pdf_query_file_is_a_valid_empty_place_for_the_owner():
    assert search.load_file(search.DATA_DIR / "search_queries_pdf.yaml") == []


def test_shipped_queries_stay_short_so_they_do_not_copy_deck_text():
    for q in search.load():
        assert len(q.evidence) < 120 and len(q.query) < 100


@pytest.mark.parametrize(
    ("spec", "pages"),
    [
        (13, {13}),
        ("13", {13}),
        ("4,6,8", {4, 6, 8}),
        ("10-12", {10, 11, 12}),
        ("5, 7-9", {5, 7, 8, 9}),
    ],
)
def test_page_specs(spec, pages):
    assert search.parse_pages(spec) == pages


@pytest.mark.parametrize("spec", ["", "0", "x", "5-3", "-2"])
def test_bad_page_specs_are_refused(spec):
    with pytest.raises(QueryFileError):
        search.parse_pages(spec)


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "q.yaml"
    path.write_text(body, encoding="utf-8")
    return path


GOOD = """
format_version: 1
queries:
  - id: a
    status: draft, unreviewed
    query: "Kā?"
    expect:
      - {document: "LV_1.pptx", pages: "2"}
"""


def test_the_minimal_query_file_loads(tmp_path):
    [q] = search.load_file(_write(tmp_path, GOOD))
    assert q.id == "a" and q.style == "question" and q.expect[0].pages == {2}


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("status: draft, unreviewed", "status: maybe"),
        ('query: "Kā?"', 'query: "  "'),
        ('pages: "2"', 'pages: ""'),
        ("format_version: 1", "format_version: 2"),
        ('- {document: "LV_1.pptx", pages: "2"}', "[]"),
    ],
)
def test_invalid_query_files_are_refused(tmp_path, old, new):
    with pytest.raises(QueryFileError):
        search.load_file(_write(tmp_path, GOOD.replace(old, new)))


def test_duplicate_ids_are_refused(tmp_path):
    path = _write(tmp_path, GOOD)
    with pytest.raises(QueryFileError, match="duplicate"):
        search.load([path, path])


# --- title matching --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "title",
    [
        "LV_3. modulis_CUF_2026.pptx",  # the file name as uploaded
        "LV_3. modulis_CUF_2026",  # the stem
        "3. modulis CUF",  # cleaned up
        "lv_3 modulis cuf 2026",  # case and punctuation
        "3. modulis: Aprūpe ugunsdarbības zonā (CUF)",  # a longer human title with the same topic
        "CUF",  # topic only
    ],
)
def test_title_forms_that_name_the_deck_match(title):
    assert search.title_matches(title, DECK_3)


@pytest.mark.parametrize(
    "title",
    [
        "LV_4. modulis_TFC principi_2026.pptx",  # another deck
        "LV_13. modulis_CUF_2026.pptx",  # 13 is not 3
        "Aprūpe ugunsdarbības zonā",  # no deck name in it: needs an alias
        "",
    ],
)
def test_other_titles_do_not_match(title):
    assert not search.title_matches(title, DECK_3)


def test_diacritics_are_folded_both_ways():
    assert search.title_matches("LV_6. modulis_dzivibai bistamas asinosanas kontrole", DECK_6)


def test_a_deck_that_covers_two_modules_matches_either_number():
    assert search.title_matches("12. modulis galvas un acs ievainojumi", DECK_1213)
    assert search.title_matches("13. modulis galvas un acs ievainojumi", DECK_1213)
    assert not search.title_matches("14. modulis galvas un acs ievainojumi", DECK_1213)


def test_an_alias_matches_a_title_with_no_resemblance():
    expect = Expect(DECK_3, frozenset({13}), aliases=("Care under fire",))
    assert search.matches(passage("care UNDER fire", 13), expect)


def test_a_hit_needs_the_page_as_well_as_the_deck():
    expect = Expect(DECK_3, frozenset({13, 14}))
    assert search.matches(passage(DECK_3, 14), expect)
    assert not search.matches(passage(DECK_3, 15), expect)
    assert not search.matches(passage(DECK_6, 13), expect)


# What the bulk tool (services/knowledge/app/tools/bulk_ingest.py) titles each deck. Copied here
# on purpose: the harness never imports a service.
BULK_TITLES = {
    "LV_1. modulis_TCCC principi_2026.pptx": "TCCC modulis 1: TCCC principi",
    "LV_10. modulis_cirkulācja un asiņošanas kontrole_2026.pptx": (
        "TCCC modulis 10: Cirkulācija un asiņošanas kontrole"
    ),
    "LV_11. modulis_hipotermijas novēršana_2026.pptx": "TCCC modulis 11: Hipotermijas novēršana",
    "LV_12.-13. modulis_galvas un acs ievainojumi.pptx": (
        "TCCC moduļi 12–13: Galvas un acs ievainojumi"
    ),
    "LV_14. modulis_pretsāpju medikamenti un antibiotikas_2026.pptx": (
        "TCCC modulis 14: Pretsāpju medikamenti un antibiotikas"
    ),
    "LV_15.-16. modulis_brūču un apdegumu aprūpe_2026.pptx": (
        "TCCC moduļi 15–16: Brūču un apdegumu aprūpe"
    ),
    "LV_17. modulis_lūzumi_2026.pptx": "TCCC modulis 17: Lūzumi",
    "LV_18. modulis_cietušā monitorēšana_2026.pptx": "TCCC modulis 18: Cietušā monitorēšana",
    "LV_19.-20. modulis_pirmsevakuācijas un evakuācijas procedūras-2026.pptx": (
        "TCCC moduļi 19–20: Pirmsevakuācijas un evakuācijas procedūras"
    ),
    "LV_2. modulis_medicīniskais ekipējums_2026.pptx": "TCCC modulis 2: Medicīniskais ekipējums",
    "LV_3. modulis_CUF_2026.pptx": "TCCC modulis 3: CUF",
    "LV_4. modulis_TFC principi_2026.pptx": "TCCC modulis 4: TFC principi",
    "LV_6. modulis_dzīvībai bīstamas asiņošanas kontrole_2026.pptx": (
        "TCCC modulis 6: Dzīvībai bīstamas asiņošanas kontrole"
    ),
    "LV_7. modulis_elpceļu_nodrošināšana_2026.pptx": "TCCC modulis 7: Elpceļu nodrošināšana",
    "LV_8. modulis_elpošanas novērtēšana un nodrošināšana_2026.pptx": (
        "TCCC modulis 8: Elpošanas novērtēšana un nodrošināšana"
    ),
    "LV_9. modulis_šoka atpazīšana_2026.pptx": "TCCC modulis 9: Šoka atpazīšana",
}


def test_each_deck_matches_its_bulk_tool_title_and_no_other_deck():
    assert len(BULK_TITLES) == 16
    for deck in BULK_TITLES:
        for title_of, title in BULK_TITLES.items():
            assert search.title_matches(title, deck) == (deck == title_of), (deck, title)


def test_each_deck_matches_its_own_file_name_and_no_other_deck():
    for deck in BULK_TITLES:
        for other in BULK_TITLES:
            assert search.title_matches(deck, other) == (deck == other), (deck, other)


# --- scoring ---------------------------------------------------------------------------------


def test_hit_at_1_and_hit_at_3_and_misses():
    q = [query("q1", "a"), query("q2", "b"), query("q3", "c"), query("q4", "d")]
    other = passage(DECK_6, 1)
    fake = FakeSearch(
        {
            "a": [passage(DECK_3, 13), other],  # rank 1
            "b": [other, other, passage(DECK_3, 13)],  # rank 3
            "c": [other, other, other, passage(DECK_3, 13)],  # rank 4: a miss
            "d": [passage(DECK_3, 9), other],  # right deck, wrong page: a miss
        }
    )
    outcomes = search.run(q, fake)
    assert [o.rank for o in outcomes] == [1, 3, 4, None]
    s = search.summary(outcomes)
    assert (s["queries"], s["hit_at_1"], s["hit_at_3"]) == (4, 1, 2)
    assert outcomes[3].document_rank == 1


def test_any_expected_document_counts_for_a_cross_module_query():
    q = Query(
        "x",
        "q",
        (Expect(DECK_3, frozenset({9})), Expect(DECK_6, frozenset({19}))),
        "draft, unreviewed",
    )
    out = QueryResult(q, [passage("noise", 1), passage(DECK_6, 19)])
    assert out.rank == 2 and out.hit_at(3) and not out.hit_at(1)


def test_the_harness_asks_for_the_requested_number_of_results():
    fake = FakeSearch({})
    search.run([query()], fake, top_k=7)
    assert fake.asked == [("Cik ātri?", 7)]


def test_report_prints_totals_and_each_miss_with_what_came_back():
    q = [query("q1", "a"), query("q2", "b")]
    fake = FakeSearch(
        {
            "a": [passage(DECK_3, 13)],
            "b": [passage(DECK_6, 4, 0.0312, "tamponē brūci"), passage(DECK_3, 9)],
        }
    )
    text = search.format_report(search.run(q, fake))
    assert "hit@1  1/2  (50%)" in text and "hit@3  1/2  (50%)" in text
    assert "2 of 2 queries are still draft, unreviewed" in text
    miss = text.split("Misses")[1]
    assert "q2  b" in miss and "q1" not in miss
    assert f"1. {DECK_6} p.4  score 0.031  tamponē brūci" in miss
    assert "right document at rank 2, wrong page" in miss
    assert f"expected: {DECK_3} p.13" in miss


def test_report_says_when_the_right_slide_came_below_the_top_three():
    other = passage(DECK_6, 1)
    fake = FakeSearch({"a": [other, other, other, passage(DECK_3, 13)]})
    text = search.format_report(search.run([query("q1", "a")], fake))
    assert "the right slide came at rank 4, below the top 3" in text


def test_a_failed_request_counts_as_a_miss_and_is_reported():
    class Broken:
        def search(self, query, top_k=5):
            raise httpx.ConnectError("refused")

    outcomes = search.run([query()], Broken())
    s = search.summary(outcomes)
    assert s["errors"] == 1 and s["hit_at_3"] == 0
    assert "error: ConnectError: refused" in search.format_report(outcomes)


def test_keyword_mode_is_flagged_in_the_report():
    fake = FakeSearch({"a": [passage(DECK_3, 13)]}, mode="keyword")
    text = search.format_report(search.run([query("q1", "a")], fake))
    assert "keyword-only mode on 1 queries" in text


def test_saved_run_holds_ranks_and_titles_but_no_snippets(tmp_path):
    fake = FakeSearch({"a": [passage(DECK_3, 13, snippet="SECRET DECK TEXT")]})
    outcomes = search.run([query("q1", "a")], fake)
    path = search.save(outcomes, "http://fake", 5, out_dir=tmp_path)
    raw = path.read_text(encoding="utf-8")
    assert "SECRET DECK TEXT" not in raw
    saved = json.loads(raw)
    assert saved["summary"]["hit_at_3"] == 1
    assert saved["queries"][0]["rank"] == 1


# --- the HTTP client -------------------------------------------------------------------------


def _transport(seen: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"query": "q", "mode": "hybrid", "results": []})

    return httpx.MockTransport(handler)


def test_client_posts_the_query_with_a_signed_token_when_given_a_secret():
    seen: list[httpx.Request] = []
    client = search.SearchClient(
        "http://k:8002/", secret="s" * 40, clearance="internal", transport=_transport(seen)
    )
    client.search("Cik ātri?", top_k=6)
    request = seen[0]
    assert request.url.path == "/v1/search" and request.method == "POST"
    assert json.loads(request.content) == {"query": "Cik ātri?", "top_k": 6}
    token = request.headers["authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, "s" * 40, algorithms=["HS256"])
    assert claims["sub"] == "service:eval" and claims["clearance"] == "internal"


def test_client_uses_a_given_token_as_it_is():
    seen: list[httpx.Request] = []
    client = search.SearchClient("http://k", token="abc.def.ghi", transport=_transport(seen))
    client.search("q")
    assert seen[0].headers["authorization"] == "Bearer abc.def.ghi"


def test_client_raises_on_an_http_error():
    transport = httpx.MockTransport(lambda request: httpx.Response(401))
    client = search.SearchClient("http://k", token="t", transport=transport)
    with pytest.raises(httpx.HTTPStatusError):
        client.search("q")


def test_make_client_reads_url_and_token_from_the_environment(monkeypatch):
    from zs_eval.run import load_config

    monkeypatch.setenv("EVAL_KNOWLEDGE_URL", "http://knowledge:9")
    monkeypatch.setenv("EVAL_SEARCH_TOKEN", "tok")
    client = search.make_client(load_config())
    assert client.url == "http://knowledge:9" and client._token == "tok"


# --- the command line ------------------------------------------------------------------------


def test_cli_check_validates_the_shipped_files_without_a_request(capsys):
    from zs_eval import cli

    queries = search.load()
    drafts = sum(q.status != "reviewed" for q in queries)
    assert cli.main(["search", "--check"]) == 0
    assert f"{len(queries)} queries ({drafts} draft, unreviewed)" in capsys.readouterr().out


def test_cli_refuses_a_top_k_below_three(capsys):
    from zs_eval import cli

    assert cli.main(["search", "--check", "--top-k", "2"]) == 1


def test_cli_runs_the_queries_against_the_client_and_prints_the_report(
    tmp_path, monkeypatch, capsys
):
    from zs_eval import cli

    fake = FakeSearch({})
    monkeypatch.setattr(search, "make_client", lambda config: fake)
    path = _write(tmp_path, GOOD)
    assert cli.main(["search", "--queries", str(path), "--no-save"]) == 0
    out = capsys.readouterr().out
    assert "hit@3  0/1  (0%)" in out and "returned: nothing" in out
    assert fake.asked == [("Kā?", 5)]


def test_every_expected_document_is_one_of_the_sixteen_decks():
    assert {e.document for q in search.load() for e in q.expect} <= set(BULK_TITLES)
