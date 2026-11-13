"""AUT-02, ADR-0011: the validator that stands between the model and the question bank."""

import copy

import pytest

from app.deck_client import Deck, DeckChunk
from app.latvian import is_latvian
from app.question_validator import Rejected, validate

DECK = Deck(
    "public",
    [
        DeckChunk(1, 1, "Pirms palīdzības sniegšanas pārliecinies, ka vide ir droša."),
        DeckChunk(2, 3, "Sauc palīdzību pa tālruni 112.\nTad sāc apskati."),
    ],
)

CHOICE = {
    "type": "single",
    "text": "Ko dara vispirms?",
    "options": [
        {"text": "Pārliecinās, ka vide ir droša", "correct": True},
        {"text": "Skrien prom", "correct": False},
    ],
    "explanation": "Vispirms jāpārliecinās par drošību.",
    "source": {"page": 1, "quote": "pārliecinies, ka vide ir droša"},
}
FREE = {
    "type": "free_text",
    "text": "Kas jādara pirms palīdzības sniegšanas?",
    "expected_points": ["Pārliecināties, ka vide ir droša"],
    "explanation": "Drošība ir pirmā.",
    "source": {"page": 1, "quote": "Pirms palīdzības sniegšanas pārliecinies"},
}


def with_changes(base, **changes):
    draft = copy.deepcopy(base)
    for key, value in changes.items():
        if key == "page":
            draft["source"]["page"] = value
        elif key == "quote":
            draft["source"]["quote"] = value
        else:
            draft[key] = value
    return draft


def code_of(raw, page_count=3):
    with pytest.raises(Rejected) as caught:
        validate(raw, DECK, page_count)
    return caught.value.code


def test_aut02_a_grounded_choice_draft_passes_and_keeps_its_quote():
    draft = validate(CHOICE, DECK, 3)
    assert (draft.page, draft.quote) == (1, "pārliecinies, ka vide ir droša")
    assert draft.fields["type"] == "single" and len(draft.fields["options"]) == 2
    assert draft.fields["text"] == {"lv": "Ko dara vispirms?", "en": ""}


def test_aut02_a_grounded_free_text_draft_is_graded_by_the_ai():
    draft = validate(FREE, DECK, 3)
    assert draft.fields["grader"] == "ai"
    assert draft.fields["expected_points"] == [{"lv": "Pārliecināties, ka vide ir droša", "en": ""}]


def test_aut02_a_quote_matches_whatever_the_case_or_punctuation():
    raw = with_changes(CHOICE, quote="PĀRLIECINIES  ka vide ir droša!")
    assert validate(raw, DECK, 3).page == 1


def test_aut02_a_chunk_that_spans_pages_serves_each_of_them():
    for page in (2, 3):
        raw = with_changes(CHOICE, page=page, quote="Sauc palīdzību pa tālruni 112")
        assert validate(raw, DECK, 3).page == page


@pytest.mark.parametrize("page", [0, -1, 4, 99])
def test_aut02_a_source_page_outside_the_document_is_rejected(page):
    assert code_of(with_changes(CHOICE, page=page)) == "source_page_missing"


def test_aut02_the_page_count_of_the_module_decides_when_it_is_known():
    # page 3 holds text, but the linked version has two pages
    raw = with_changes(CHOICE, page=3, quote="Sauc palīdzību pa tālruni 112")
    assert code_of(raw, page_count=2) == "source_page_missing"


def test_aut02_a_quote_from_another_page_is_rejected():
    assert code_of(with_changes(CHOICE, page=2)) == "quote_not_found"


@pytest.mark.parametrize("quote", ["Sauc ugunsdzēsējus", "droša", "", "   "])
def test_aut02_an_invented_or_trivial_quote_is_rejected(quote):
    assert code_of(with_changes(CHOICE, quote=quote)) == "quote_not_found"


@pytest.mark.parametrize("points", [None, [], ["  "], "Drošība", [3]])
def test_aut02_a_free_text_draft_without_expected_points_is_rejected(points):
    assert code_of(with_changes(FREE, expected_points=points)) == "expected_points_missing"


def option(text, correct):
    return {"text": text, "correct": correct}


@pytest.mark.parametrize(
    "changes",
    [
        {"type": "single", "options": [option("Viens", True), option("Divi", True)]},
        {"type": "single", "options": [option("Viens", False), option("Divi", False)]},
        {"type": "multi", "options": [option("Viens", False), option("Divi", False)]},
        {"options": [option("Viens", True), option("viens.", False)]},
        {"options": [option("Viens", True)]},
        {"options": [option("Viens", "yes"), option("Divi", False)]},
        {"options": [option("Viens", True), option("", False)]},
        {"type": "essay"},
        {"text": " "},
        {"explanation": ""},
        {"expected_points": ["Punkts"]},
    ],
)
def test_aut02_a_choice_draft_that_breaks_a_type_rule_is_malformed(changes):
    assert code_of(with_changes(CHOICE, **changes)) == "malformed"


def test_aut02_a_multi_question_may_have_several_correct_options():
    options = [option("Viens", True), option("Divi", True), option("Trīs", False)]
    assert validate(with_changes(CHOICE, type="multi", options=options), DECK, 3)


def test_aut02_a_free_text_draft_with_options_is_malformed():
    assert code_of(with_changes(FREE, options=[option("Viens", True)])) == "malformed"


@pytest.mark.parametrize("raw", [None, [], "text", 3, {}, {"type": "single", "source": 4}])
def test_aut02_something_that_is_not_a_draft_is_malformed(raw):
    assert code_of(raw) == "malformed"


@pytest.mark.parametrize("page", [True, "1", 1.0, None])
def test_aut02_a_page_that_is_not_a_whole_number_is_malformed(page):
    assert code_of(with_changes(CHOICE, page=page)) == "malformed"


def test_aut02_a_draft_in_english_is_rejected():
    raw = with_changes(
        CHOICE,
        text="What should you do first?",
        options=[option("Check that the scene is safe", True), option("Run away", False)],
        explanation="Safety is the first step.",
    )
    assert code_of(raw) == "malformed"


@pytest.mark.parametrize(
    "text, latvian",
    [
        ("Kas jādara vispirms?", True),
        ("Pārbaudīt drošību", True),
        ("Skriet", True),
        ("What comes first?", False),
        ("Check the scene before you act on it", False),
        ("Что делать в первую очередь", False),
        ("The scene in Rīga is safe", False),
    ],
)
def test_aut02_the_language_check(text, latvian):
    assert is_latvian(text) is latvian


def test_aut02_a_draft_without_a_level_passes_unless_the_prompt_asks_for_one():
    assert validate(CHOICE, DECK, 3).fields["level"] is None
    with pytest.raises(Rejected) as caught:
        validate(CHOICE, DECK, 3, require_level=True)
    assert caught.value.code == "malformed"


@pytest.mark.parametrize("level", [1, 2, 3])
def test_aut02_a_stated_level_is_kept(level):
    draft = validate(with_changes(FREE, level=level), DECK, 3, require_level=True)
    assert draft.fields["level"] == level


@pytest.mark.parametrize("level", [0, 4, "2", 2.5, True])
def test_aut02_a_level_outside_one_to_three_is_malformed(level):
    assert code_of(with_changes(CHOICE, level=level)) == "malformed"


def test_aut02_a_level_three_draft_still_needs_its_rule_quoted():
    scenario = with_changes(
        CHOICE,
        level=3,
        text="Jānis atrod cietušo uz ielas, kur brauc mašīnas. Ko viņš dara vispirms?",
    )
    assert validate(scenario, DECK, 3, require_level=True).fields["level"] == 3
    assert code_of(with_changes(scenario, quote="šāda teikuma materiālā nav nemaz")) == (
        "quote_not_found"
    )


# --- spacing inside words (a PDF's text layer breaks them; a model that quotes mends them) ---

BROKEN = Deck(
    "public",
    [
        DeckChunk(1, 1, "Karavīrs nevada transportlīdzekli 48 stundu l aikā pēc medicīniskām"),
        DeckChunk(1, 1, "procedūrām, kuras veiktas vispārējā anestēzijā."),
    ],
)


def spaced(quote):
    return with_changes(CHOICE, quote=quote)


def test_aut02_a_quote_that_mends_a_broken_word_still_counts():
    draft = validate(spaced("48 stundu laikā pēc medicīniskām procedūrām"), BROKEN, 1)
    assert (
        draft.quote == "48 stundu laikā pēc medicīniskām procedūrām"
    )  # kept as the model wrote it


def test_aut02_a_quote_that_breaks_a_whole_word_still_counts():
    assert validate(spaced("nevada transport līdzekli 48 stundu"), BROKEN, 1).page == 1


@pytest.mark.parametrize(
    "quote",
    [
        "48 stundu laika pēc medicīniskām procedūrām",  # a letter changed: ā became a
        "48 stundu laikā pēc visām medicīniskām procedūrām",  # a word added
        "pēc medicīniskām procedūrām 48 stundu laikā",  # the order changed
        "72 stundu laikā pēc medicīniskām procedūrām",  # a number changed
    ],
)
def test_aut02_spacing_is_all_the_check_forgives(quote):
    with pytest.raises(Rejected) as caught:
        validate(spaced(quote), BROKEN, 1)
    assert caught.value.code == "quote_not_found"


def test_aut02_a_quote_of_spaces_and_a_few_letters_proves_nothing():
    with pytest.raises(Rejected) as caught:
        validate(spaced("4 8 s t u n d u"), BROKEN, 1)  # eight letters and digits
    assert caught.value.code == "quote_not_found"
