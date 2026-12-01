"""AST-05, AST-07, SEC-03 (#220): a citation names the page or slide its quote starts on, with the
path of that page's image, as a search result does. The pages route checks clearance again."""

import uuid

import pytest

from app.answering import quote_page
from app.search import Passage
from tests import corpus, files
from tests.corpus import BLEEDING, as_user
from tests.test_answer import ask, quoting
from tests.test_answer_layout import TOURNIQUET_BULLETS, under, upload_deck
from tests.test_render import PNG, upload_file

# Three pages of about the same length: one chunk covers all three.
PAGES = [
    ["Pirmajā lapā ir aprakstīta sardzes maiņas kārtība un pienākumi."],
    ["Otrajā lapā ir aprakstīta ieroču glabāšanas kārtība noliktavā."],
    ["Trešajā lapā ir aprakstīta transporta izmantošanas kārtība."],
]


@pytest.fixture
def pages_env(index_env):
    """The upload environment with rendering on. A PDF needs no converter, only the rasterizer."""
    index_env.settings.render_enabled = True
    return index_env


def passage(text: str, page_start: int | None, page_end: int | None) -> Passage:
    return Passage(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_title="Kārtība",
        version_id=uuid.uuid4(),
        version_number=1,
        classification="public",
        page=page_start or 1,
        page_start=page_start,
        page_end=page_end,
        snippet="",
        page_image_url="",
        heading_path=[],
        text=text,
        score=0.0,
        dense_similarity=None,
        keyword_match=True,
    )


def test_ast07_a_citation_names_the_slide_it_quotes_and_the_path_of_its_image(index_env):
    version_id = upload_deck()["version"]["id"]
    index_env.gateway.replies = [under("Žņaugs", *TOURNIQUET_BULLETS[:2])]
    first = ask("kas ir žņaugs?").json()["citations"]
    assert [c["page"] for c in first] == [1, 1]
    assert first[0]["page_image_url"] == f"/v1/versions/{version_id}/pages/1/image"

    index_env.gateway.replies = [under("Spiedošais pārsējs", "Cieši pārsien")]
    (second,) = ask("kā uzlikt spiedošo pārsēju?").json()["citations"]
    assert (second["page"], second["page_start"], second["page_end"]) == (2, 2, 2)
    assert second["page_image_url"] == f"/v1/versions/{version_id}/pages/2/image"


def test_ast07_a_quote_in_a_passage_over_several_pages_names_the_page_it_starts_on(index_env):
    version = upload_file("kartiba.pdf", files.make_pdf(PAGES), title="Kārtība")
    for word, page in (("ieroču", 2), ("transporta", 3), ("sardzes", 1)):
        index_env.gateway.replies = [
            lambda messages, word=word: f"[1] «aprakstīta {word}»"  # the passage is one chunk
        ]
        (citation,) = ask(f"Kāda ir {word} kārtība?").json()["citations"]
        assert (citation["page_start"], citation["page_end"]) == (1, 3)
        assert citation["page"] == page, word
        assert citation["page_image_url"] == f"/v1/versions/{version['id']}/pages/{page}/image"


def test_ast07_a_citation_always_has_a_page_also_without_page_numbers(index_env):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")  # a text file: no pages
    index_env.gateway.replies = [quoting("žņaugu")]
    (citation,) = ask("Kā lietot žņaugu?").json()["citations"]
    assert citation["page_start"] is None
    assert citation["page"] == 1
    assert citation["page_image_url"].endswith("/pages/1/image")


def test_ast07_the_page_of_a_quote_follows_where_the_quote_starts():
    spread = passage("a" * 100 + " sākums " + "b" * 100 + " vidus " + "c" * 100 + " beigas", 4, 6)
    assert [quote_page(spread, word) for word in ("sākums", "vidus", "beigas")] == [4, 5, 6]
    assert quote_page(spread, "a" * 20) == 4
    assert quote_page(passage("viena lapa ar tekstu", 7, 7), "tekstu") == 7
    assert quote_page(passage("viena lapa ar tekstu", 7, None), "tekstu") == 7
    assert quote_page(passage("bez lapām", None, None), "lapām") == 1
    assert quote_page(spread, "nav tekstā") == 4  # never outside the passage's pages


def test_ast05_the_page_a_citation_links_to_still_checks_the_callers_clearance(pages_env):
    version = upload_file(
        "kartiba.pdf", files.make_pdf(PAGES), classification="restricted", title="Kārtība"
    )
    pages_env.gateway.replies = [lambda messages: "[1] «aprakstīta ieroču glabāšanas kārtība»"]
    (citation,) = ask("Kāda ir ieroču glabāšanas kārtība?", clearance="restricted").json()[
        "citations"
    ]
    assert citation["page"] == 2
    image, listing = citation["page_image_url"], f"/v1/versions/{version['id']}/pages"

    cleared = as_user("learner", clearance="restricted")
    assert cleared.get(image).content.startswith(PNG)
    assert cleared.get(listing).json()["page_count"] == 3
    # The link copied to a caller below the document's classification opens nothing.
    low = as_user("learner", clearance="internal")
    assert low.get(image).status_code == 404
    assert low.get(listing).status_code == 404
    assert (
        as_user("service", sub="service:ai", clearance="restricted").get(image).status_code == 403
    )
    # And that caller gets no citation to follow in the first place.
    refused = ask("Kāda ir ieroču glabāšanas kārtība?", clearance="internal").json()
    assert refused["status"] == "refused" and refused["citations"] == []
