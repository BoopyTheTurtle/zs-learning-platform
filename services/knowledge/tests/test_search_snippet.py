"""AST-07: the snippet of a search result and the page it names. Pure functions, no database."""

from app.search import content_stems, excerpt, page_of

STEMS = content_stems("žņaugs", 5)


def test_ast07_private_use_bullet_glyphs_are_stripped_from_a_snippet():
    deck = (
        "\uf071 Žņaugu uzliek virs brūces\n\uf0a7 Pievelk, līdz asiņošana apstājas\n\uf0e0 Beigas"
    )
    snippet, _ = excerpt(deck, STEMS)
    assert not any("\ue000" <= ch <= "\uf8ff" for ch in snippet)
    assert snippet == "Žņaugu uzliek virs brūces Pievelk, līdz asiņošana apstājas Beigas"


def test_ast07_a_short_text_is_its_own_snippet_without_ellipsis():
    snippet, position = excerpt("Žņaugu uzliek virs brūces.", STEMS)
    assert snippet == "Žņaugu uzliek virs brūces."
    assert position == 0.0


def test_ast07_a_long_text_is_cut_at_word_boundaries_around_the_match():
    text = "sākums " * 100 + "Žņaugu uzliek virs brūces. " + "beigas " * 100
    snippet, position = excerpt(text, STEMS)
    assert len(snippet) <= 400
    assert snippet.startswith("…") and snippet.endswith("…")
    assert "Žņaugu uzliek" in snippet
    assert not snippet.startswith("…ākums") and not snippet.endswith("beiga…")
    assert 0.4 < position < 0.6


def test_ast07_the_window_prefers_the_passage_that_holds_more_of_the_query():
    stems = content_stems("žņaugs brūce", 5)
    text = "Žņaugs ir svarīgs. " + "pildviela " * 80 + "Žņaugs un brūce kopā."
    snippet, _ = excerpt(text, stems)
    assert "Žņaugs un brūce kopā." in snippet


def test_ast07_without_a_match_the_snippet_is_the_start_of_the_text():
    snippet, position = excerpt("Sākuma teksts. " * 60, STEMS)
    assert snippet.startswith("Sākuma teksts.") and snippet.endswith("…")
    assert len(snippet) <= 400 and position == 0.0


def test_ast07_an_empty_text_gives_an_empty_snippet():
    assert excerpt("\uf071 \n ", STEMS) == ("", 0.0)


def test_ast07_a_chunk_on_one_page_names_that_page():
    assert page_of(7, 7, 0.9) == 7


def test_ast07_a_chunk_over_several_pages_names_a_page_inside_its_range():
    assert page_of(3, 5, 0.0) == 3
    assert page_of(3, 5, 0.5) == 4
    assert page_of(3, 5, 0.99) == 5
    assert page_of(3, 5, 1.0) == 5


def test_ast07_a_chunk_without_page_numbers_names_page_one():
    assert page_of(None, None, 0.5) == 1
