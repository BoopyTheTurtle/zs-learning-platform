"""RAG-03, AST-07, SEC-03 (#267): Latvian words are stemmed by their endings, not cut at five
letters. Unit tests of the stemmer, then search over the HTTP routes."""

import pytest
from sqlalchemy import text

from app.gateway import GatewayError
from app.search import content_stems, keyword_query
from app.stemmer import MIN_STEM, stem, stem_text
from tests import corpus
from tests.corpus import search
from tests.test_search_headings import titles

# --- the stemmer ---


@pytest.mark.parametrize(
    "form", ["tiesa", "tiesas", "tiesai", "tiesu", "tiesa", "tiesam", "tiesas", "tiesām"]
)
def test_rag03_case_forms_of_one_word_share_a_stem(form):
    assert stem_text(form) == "ties"


@pytest.mark.parametrize("form", ["tiesība", "tiesības", "tiesību", "tiesībām", "tiesībai"])
def test_rag03_tiesa_and_tiesibas_have_different_stems(form):
    assert stem_text(form) == "tiesib" != stem_text("tiesa")


def test_rag03_an_adjective_in_every_case_keeps_one_stem():
    forms = ["sarkans", "sarkana", "sarkanam", "sarkanas", "sarkanie", "sarkaniem", "sarkanu"]
    assert {stem_text(form) for form in forms} == {"sarkan"}


def test_rag03_a_stem_keeps_at_least_three_letters():
    assert MIN_STEM == 3
    for word in ["ceļš", "māja", "kāja", "zeme", "ziema", "sauss", "lauks", "ceļi"]:
        assert len(stem_text(word)) >= MIN_STEM
    assert stem("ies") == "ies" and stem("sa") == "sa" and stem("bija") == "bij"


def test_rag03_a_word_with_a_digit_and_an_abbreviation_stay_as_they_are():
    assert stem_text("AJP-3.2 punkts") == "ajp 3 2 punkt"
    assert stem("3.2s") == "3.2s" and stem("zs") == "zs"


def test_ast07_a_query_typed_without_diacritics_meets_the_same_stems():
    assert stem_text("Tiesībām") == stem_text("tiesibam") == "tiesib"
    assert keyword_query("Kādas ir tiesības?") == keyword_query("kadas ir tiesibas")


def test_rag03_the_query_holds_stems_not_five_letter_prefixes():
    assert content_stems("tiesas tiesības") == ["ties", "tiesib"]
    assert keyword_query("apmācību plāns") == "apmacib | plan"


# --- search ---

TIESA = [("h1", "Tiesa"), ("p", "Tiesa izlemj lietu. Sūdzību izskata tiesas priekšsēdētājs.")]
TIESIBAS = [("h1", "Tiesības"), ("p", "Karavīram ir tiesības uz atvaļinājumu.")]
DATIVE = [("h1", "Apskate"), ("p", "Lieta nodota tiesai, kas nolēma to izskatīt.")]


def test_rag03_an_inflected_query_matches_other_case_forms_of_the_word(index_env):
    corpus.upload_and_approve(DATIVE, "public", "Lietas gaita")
    corpus.upload_and_approve(corpus.DUTY, "public", "Dienests")
    index_env.gateway.fail_embeddings = GatewayError("down")  # keyword search alone
    for query in ["tiesa", "tiesas", "tiesu", "tiesām", "tiesa izlemj"]:
        assert titles(search(query)) == ["Lietas gaita"], query


def test_ast07_tiesa_does_not_match_tiesibas_and_the_reverse(index_env):
    corpus.upload_and_approve(TIESIBAS, "public", "Tiesības")
    corpus.upload_and_approve(TIESA, "public", "Tiesa")
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("tiesa")) == ["Tiesa"]
    assert titles(search("tiesības")) == ["Tiesības"]
    assert titles(search("tiesibam")) == ["Tiesības"]


def test_sec03_the_stemmed_match_keeps_the_classification_filter(index_env):
    corpus.upload_and_approve(TIESA, "restricted", "Slepena tiesa")
    index_env.gateway.fail_embeddings = GatewayError("down")
    assert titles(search("tiesas", clearance="public")) == []
    assert titles(search("tiesas", clearance="internal")) == []
    assert titles(search("tiesas", clearance="restricted")) == ["Slepena tiesa"]


def test_rag03_the_stemmed_column_is_written_at_publication(index_env):
    corpus.upload_and_approve(TIESA, "public", "Tiesa")
    with index_env.engine.connect() as conn:
        vector = conn.execute(text("SELECT tsv_stem::text FROM chunks")).scalar_one()
    assert "'ties':" in vector and "'izlemj':" in vector
    assert "'tiesas':" not in vector
