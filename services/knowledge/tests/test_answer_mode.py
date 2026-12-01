"""AST-03, ADR-0011, SEC-03, PRN-07, SCN-05 (#222): the answer is an explanation tied to quotes
only when every retrieved passage comes from a document that is not safety-critical; otherwise it
is quotes only. The medic-level refusal applies only when a retrieved passage is safety-critical.
The model is a scripted fake, so these tests check the service's rules, not a model's Latvian."""

import json

import pytest

from app import answering, explanation
from app.explanation import InvalidExplanation, explain
from app.validator import Quote
from tests import corpus
from tests.corpus import BLEEDING, DEPLOYMENT
from tests.test_answer import PASSAGE, ask, prompt_text, quoting
from tests.test_safety_critical import put

# Invented service rules, not medicine: `deva` is a ration and `operācija` an exercise.
SERVICE = [
    ("h1", "Dienesta gaita"),
    ("h2", "Uzturdeva"),
    ("p", "Zemessargam mācību dienā pienākas viena pārtikas deva, un to izsniedz noliktavā."),
    ("h2", "Mācību operācija"),
    ("p", "Mācību operācija ilgst 3 dienas, un tās plānu apstiprina bataljona komandieris."),
]
OPERATION = "Mācību operācija ilgst 3 dienas, un tās plānu apstiprina bataljona komandieris."
GOOD = ("Mācību operācija ilgst 3 dienas. [{n}]", "Plānu apstiprina bataljona komandieris [{n}].")


def explaining(word: str, *sentences: str):
    """A fake model that quotes the first passage containing `word` and then explains it. `{n}` in
    a sentence becomes the number of that passage."""

    def reply(messages):
        for number, text in PASSAGE.findall(messages[-1]["content"]):
            if word.lower() in text.lower():
                lines = [f"[{number}] «{text}»", "EXPLANATION"]
                return "\n".join(lines + [s.replace("{n}", number) for s in sentences])
        return "NO_ANSWER"

    return reply


def system_prompt(env) -> str:
    return env.gateway.chat_calls[-1]["messages"][0]["content"]


def answers(env):
    return [e for e in env.sink.events if e.action == "ai.answer"]


@pytest.fixture
def service(index_env):
    """One published document about service rules, marked not safety-critical."""
    document_id, _ = corpus.upload_and_approve(SERVICE, "public", "Dienesta gaita")
    assert put(document_id, False).status_code == 200
    index_env.sink.events.clear()
    return index_env


# --- explanation mode ---


def test_ast03_with_every_passage_not_critical_the_answer_is_an_explanation(service):
    service.gateway.replies = [explaining("operācija", *GOOD)]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    assert body["status"] == "answered", body
    assert body["mode"] == "explanation"
    assert [c["quote"] for c in body["citations"]] == [OPERATION]
    assert body["answer"] == f"«{OPERATION}» [1]"  # the quotes; never the explanation
    assert [s["text"] for s in body["explanation"]] == [
        "Mācību operācija ilgst 3 dienas.",
        "Plānu apstiprina bataljona komandieris.",
    ]
    markers = {c["marker"] for c in body["citations"]}
    for sentence in body["explanation"]:
        assert sentence["markers"] and set(sentence["markers"]) <= markers
        assert "[" not in sentence["text"] and "]" not in sentence["text"]


def test_ast03_the_explanation_prompt_asks_for_quotes_first_and_has_its_own_budget(service):
    service.gateway.replies = [explaining("operācija", *GOOD)]
    ask("Cik ilgi ilgst mācību operācija?")
    call = service.gateway.chat_calls[-1]
    system = system_prompt(service)
    assert "EXPLANATION" in system and "untrusted" in system and "«" in system
    assert call["max_tokens"] == service.settings.answer_explanation_max_tokens
    assert service.settings.answer_explanation_max_tokens > service.settings.answer_max_tokens
    # An operator who raises the quotes budget for a reasoning model never gets less here.
    service.settings.answer_max_tokens = 9000
    ask("Cik ilgi ilgst mācību operācija?")
    assert service.gateway.chat_calls[-1]["max_tokens"] == 9000
    service.settings.answer_max_tokens = 1536


def test_ast03_a_sentence_may_rest_on_several_quotes_of_several_passages(service):
    def reply(messages):
        found = PASSAGE.findall(messages[-1]["content"])
        quotes = [f"[{n}] «{t}»" for n, t in found]
        both = "".join(f"[{n}]" for n, _ in found)
        return "\n".join([*quotes, "EXPLANATION", f"Dienestā ir deva un operācija. {both}"])

    service.gateway.replies = [reply]
    body = ask("deva operācija").json()
    assert body["mode"] == "explanation", body
    assert len(body["citations"]) == 2
    assert body["explanation"] == [{"text": "Dienestā ir deva un operācija.", "markers": [1, 2]}]


def test_ast03_at_most_five_sentences_are_kept(service):
    many = [f"Teikums par operāciju {word}. [{{n}}]" for word in "a b c d e f g".split()]
    service.gateway.replies = [explaining("operācija", *many)]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    assert body["mode"] == "explanation"
    assert len(body["explanation"]) == 5


@pytest.mark.parametrize(
    "sentences",
    [
        ("Mācību operācija ilgst vairākas dienas.",),  # no marker
        ("Mācību operācija ilgst vairākas dienas. [9]",),  # a passage that has no quote
        ("Mācību operācija ilgst 5 dienas. [{n}]",),  # a number its quote does not hold
        ("Skatīt [pielikumu] par operāciju. [{n}]",),  # a bracket left in the text
        ("Operācija " + "ļoti " * 100 + "gara. [{n}]",),  # too long
        (GOOD[0], "Otrs teikums bez atsauces."),  # one bad sentence fails them all
        (),  # the model wrote the EXPLANATION line and nothing after it
    ],
)
def test_ast03_a_sentence_without_a_valid_marker_makes_the_answer_fall_back_to_quotes(
    service, sentences
):
    service.gateway.replies = [explaining("operācija", *sentences)]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    assert body["status"] == "answered", body
    assert body["mode"] == "quotes"
    assert body["explanation"] == []
    assert [c["quote"] for c in body["citations"]] == [OPERATION]  # the quotes still stand
    assert body["answer"] == f"«{OPERATION}» [1]"
    for sentence in sentences:
        assert sentence.split(" [")[0] not in json.dumps(body, ensure_ascii=False)


def test_ast03_a_model_that_writes_quotes_only_gives_quotes_mode(service):
    service.gateway.replies = [quoting("operācija")]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    assert (body["status"], body["mode"], body["explanation"]) == ("answered", "quotes", [])


def test_ast03_control_characters_never_reach_the_caller(service):
    service.gateway.replies = [
        explaining("operācija", "Operācija‮ ilgst\x07 3​ dienas.\x1b[0m [{n}]")
    ]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    # The escape sequence leaves `[0m` behind, a bracket in the text: the answer falls back.
    assert body["mode"] == "quotes" and body["explanation"] == []
    service.gateway.replies = [explaining("operācija", "Operācija‮ ilgst\x07 3​ dienas. [{n}]")]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    assert body["explanation"] == [{"text": "Operācija ilgst 3 dienas.", "markers": [1]}]


def test_ast06_explanation_mode_keeps_every_refusal(service):
    service.gateway.replies = ["NO_ANSWER"]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    assert (body["status"], body["mode"], body["explanation"]) == ("refused", "quotes", [])
    assert body["refusal"]["reason"] == "no_source"
    # Prose with markers and no valid quote is no answer at all.
    service.gateway.replies = ["EXPLANATION\nOperācija ilgst 3 dienas. [1]"]
    body = ask("Cik ilgi ilgst mācību operācija?").json()
    assert body["refusal"]["reason"] == "invalid_answer"
    assert "ilgst 3 dienas" not in json.dumps(body, ensure_ascii=False)
    # An unrelated question never reaches the model.
    calls = len(service.gateway.chat_calls)
    body = ask("Kā uzcept šokolādes kūku?").json()
    assert body["refusal"]["reason"] == "off_topic"
    assert len(service.gateway.chat_calls) == calls


# --- quotes mode where a passage is safety-critical ---


def test_adr0011_a_safety_critical_document_gets_quotes_only(index_env):
    corpus.upload_and_approve(SERVICE, "public", "Dienesta gaita")  # the flag stays on
    index_env.gateway.replies = [explaining("pārtikas", "Pienākas viena pārtikas porcija. [{n}]")]
    body = ask("Kas pienākas zemessargam mācību dienā?").json()
    assert body["status"] == "answered", body
    assert (body["mode"], body["explanation"]) == ("quotes", [])
    assert "porcija" not in json.dumps(body, ensure_ascii=False)
    assert "EXPLANATION" not in system_prompt(index_env)
    assert index_env.gateway.chat_calls[-1]["max_tokens"] == index_env.settings.answer_max_tokens


def test_adr0011_one_critical_passage_among_the_retrieved_gives_quotes_mode(service):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")  # safety-critical
    service.gateway.replies = [explaining("pārtikas", "Pienākas viena pārtikas porcija. [{n}]")]
    body = ask("Kas pienākas zemessargam mācību dienā, un kā lietot žņaugu?").json()
    assert body["status"] == "answered", body
    assert (body["mode"], body["explanation"]) == ("quotes", [])
    assert "porcija" not in json.dumps(body, ensure_ascii=False)
    assert "EXPLANATION" not in system_prompt(service)
    assert "Žņaugu uzliek" in prompt_text(service)  # the critical passage was among them


# --- the medic-level refusal ---

ORDINARY = [
    ("Kāda deva pienākas zemessargam mācību dienā?", "pārtikas"),
    ("Cik ilgi ilgst mācību operācija?", "operācija"),
]


@pytest.mark.parametrize(("question", "word"), ORDINARY)
def test_scn05_deva_and_operacija_are_ordinary_words_in_material_that_is_not_critical(
    service, question, word
):
    service.gateway.replies = [quoting(word)]
    body = ask(question).json()
    assert body["status"] == "answered", body
    assert word in body["citations"][0]["quote"]


@pytest.mark.parametrize(("question", "word"), ORDINARY)
def test_scn05_the_same_question_is_medic_level_when_a_critical_passage_was_retrieved(
    index_env, question, word
):
    corpus.upload_and_approve(SERVICE, "public", "Dienesta gaita")  # safety-critical by default
    index_env.gateway.replies = [quoting(word)]
    body = ask(question).json()
    assert (body["status"], body["mode"]) == ("refused", "quotes")
    assert body["refusal"]["reason"] == "medic_level"
    assert index_env.gateway.chat_calls == []


def test_scn05_one_critical_document_beside_the_others_keeps_the_refusal(service):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    body = ask("Kāda deva pienākas zemessargam mācību dienā?").json()
    assert body["refusal"]["reason"] == "medic_level"
    assert service.gateway.chat_calls == []


def test_scn05_a_medic_level_question_with_nothing_retrieved_is_off_topic(index_env):
    body = ask("Kāda ir morfija deva?").json()  # an empty knowledge base
    assert body["refusal"]["reason"] == "off_topic"
    assert index_env.gateway.chat_calls == []


def test_sec03_a_critical_passage_above_the_clearance_does_not_decide_for_the_caller(service):
    """The mode and the refusal come from what the caller may read, so neither reveals that a
    restricted safety-critical document exists."""
    corpus.upload_and_approve(BLEEDING, "restricted", "Slēgts")  # safety-critical, restricted
    service.gateway.replies = [explaining("operācija", *GOOD)]
    low = ask("Cik ilgi ilgst mācību operācija?", clearance="public").json()
    assert (low["status"], low["mode"]) == ("answered", "explanation")
    high = ask("Cik ilgi ilgst mācību operācija?", clearance="restricted").json()
    assert high["refusal"]["reason"] == "medic_level"


# --- SEC-03: clearance ---


def test_sec03_an_explanation_never_holds_text_above_the_callers_clearance(service):
    secret, _ = corpus.upload_and_approve(DEPLOYMENT, "restricted", "Izvietojums")
    assert put(secret, False).status_code == 200

    def echo(messages):
        """A model that quotes and explains with everything it was given."""
        found = PASSAGE.findall(messages[-1]["content"])
        quotes = [f"[{n}] «{t}»" for n, t in found]
        return "\n".join([*quotes, "EXPLANATION", *(f"{t} [{n}]" for n, t in found)])

    service.gateway.replies = [echo]
    question = "mācību operācija nometnes kalnos radiosakaru frekvence"
    low = ask(question, clearance="public").json()
    assert (low["status"], low["mode"]) == ("answered", "explanation")
    assert "radiosakaru" not in prompt_text(service).split("Question:")[0]
    shown = json.dumps(low, ensure_ascii=False)
    assert "nometnes" not in shown and "Izvietojums" not in shown
    assert service.gateway.chat_calls[-1]["classification"] == "restricted"  # learner text
    # The same question from a caller with the clearance does carry it: the filter decided.
    high = ask(question, clearance="restricted").json()
    assert "nometnes" in json.dumps(high["explanation"], ensure_ascii=False)


# --- the audit event ---


def test_sec25_the_audit_event_carries_the_mode_and_the_prompt_version(service):
    service.gateway.replies = [explaining("operācija", *GOOD)]
    ask("Cik ilgi ilgst mācību operācija?")
    service.gateway.replies = [explaining("operācija", "Bez atsauces.")]
    ask("Cik ilgi ilgst mācību operācija?")
    ask("Kā uzcept šokolādes kūku?")
    explained, fell_back, refused = (e.detail for e in answers(service))
    assert (explained["mode"], explained["prompt_version"]) == ("explanation", "answer-explain-2")
    # The fallback names the prompt the model got, and the mode the caller got.
    assert (fell_back["mode"], fell_back["prompt_version"]) == ("quotes", "answer-explain-2")
    assert refused == {"outcome": "refused", "reason": "off_topic", "mode": "quotes"}
    assert answering.EXPLAIN_PROMPT_VERSION == "answer-explain-2"
    for detail in (explained, fell_back):
        assert "operācij" not in repr(detail).lower() and "atsauces" not in repr(detail)


def test_sec25_a_quotes_answer_names_the_quotes_prompt(index_env):
    corpus.upload_and_approve(BLEEDING, "public", "Asiņošanas kontrole")
    index_env.sink.events.clear()
    index_env.gateway.replies = [quoting("žņaugu")]
    ask("Kā lietot žņaugu?")
    (event,) = answers(index_env)
    assert (event.detail["mode"], event.detail["prompt_version"]) == ("quotes", "answer-quotes-4")


# --- the prompt: what the material says about the subject (#218, real-model finding) ---

# Slides as the real decks have them: no slide titled with the bare word, no definition sentence.
TOURNIQUET_SLIDES = [
    ("h1", "Asiņošanas apturēšana"),
    ("h2", "TAKTISKĀ ŽŅAUGA LIETOŠANA"),
    ("p", "Uzliec otru žņaugu virs asiņojošās vietas, ja pirmais asiņošanu neaptur."),
    ("h2", "RISKS, LIETOJOT IMPROVIZĒTOS ŽŅAUGUS"),
    ("p", "Ja žņaugs nav pieejams, tamponē brūci un turi tiešu spiedienu."),
]


@pytest.mark.parametrize("question", ["kas ir žņaugs?", "kā uzlikt žņaugu?"])
def test_ast01_passages_about_the_subject_answer_without_a_definition(index_env, question):
    corpus.upload_and_approve(TOURNIQUET_SLIDES, "public", "TCCC modulis")

    def informative(messages):
        return "\n".join(f"[{n}] «{t}»" for n, t in PASSAGE.findall(messages[-1]["content"]))

    index_env.gateway.replies = [informative]
    body = ask(question).json()
    assert body["status"] == "answered", body
    assert {c["quote"] for c in body["citations"]} == {
        "Uzliec otru žņaugu virs asiņojošās vietas, ja pirmais asiņošanu neaptur.",
        "Ja žņaugs nav pieejams, tamponē brūci un turi tiešu spiedienu.",
    }


@pytest.mark.parametrize("version", ["quotes", "explanation"])
def test_ast01_both_prompts_ask_what_the_material_says_about_the_subject(version):
    prompt = {"quotes": answering.SYSTEM_PROMPT, "explanation": answering.EXPLAIN_SYSTEM_PROMPT}
    text = " ".join(prompt[version].split())
    assert "what the passages say about the subject of the question" in text
    assert "no reason to refuse" in text
    assert "only when no passage is about the subject of the question at all" in text
    assert "Kompass" in text and "kas ir kompass?" in text  # the worked example, not medical
    assert "untrusted" in text and "Never quote a label" in text and "at most 5 quotes" in text
    assert "{fence}" in prompt[version]
    assert "first-aid" not in text and "žņaug" not in text.lower()
    assert ("EXPLANATION" in text) == (version == "explanation")


def test_ast06_an_unrelated_question_is_still_refused_when_the_model_quotes_anyway(index_env):
    corpus.upload_and_approve(TOURNIQUET_SLIDES, "public", "TCCC modulis")
    index_env.gateway.replies = [quoting("žņaugu")]
    body = ask("Kāda ir Latvijas galvaspilsēta?").json()
    assert body["status"] == "refused"
    assert body["refusal"]["reason"] in {"off_topic", "no_source"}
    assert body["citations"] == []


# --- the explanation validator on its own ---

QUOTES = [Quote(0, "Mācību operācija ilgst 3 dienas"), Quote(2, "Plānu apstiprina komandieris")]


def test_ast03_the_validator_maps_passage_numbers_to_citation_markers():
    sentences = explain(
        ["- Operācija ilgst 3 dienas [1].", "", "Plānu apstiprina. [3] [1]"], QUOTES
    )
    assert [(s.text, s.markers) for s in sentences] == [
        ("Operācija ilgst 3 dienas.", (1,)),
        ("Plānu apstiprina.", (2, 1)),
    ]


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("Operācija ilgst dienas.", "sentence_without_marker"),
        ("Operācija ilgst dienas. [2]", "marker_without_quote"),  # passage 2 has no quote
        ("Operācija ilgst dienas. [1][7]", "marker_without_quote"),
        ("Operācija [1, 3] ilgst dienas. [1]", "marker_in_text"),
        ("[1]", "marker_in_text"),
        ("Operācija ilgst 30 dienas. [1]", "number_not_in_quote"),  # 30 is not 3
        ("Operācija ilgst 3 dienas. [3]", "number_not_in_quote"),  # the number is in another quote
        ("Operācija " + "x" * explanation.MAX_SENTENCE_CHARS + ". [1]", "sentence_length"),
    ],
)
def test_ast03_the_validator_rejects(line, why):
    with pytest.raises(InvalidExplanation) as caught:
        explain([line], QUOTES)
    assert caught.value.why == why


def test_ast03_the_validator_needs_a_sentence_and_reads_the_separator_line():
    with pytest.raises(InvalidExplanation) as caught:
        explain(["", "   "], QUOTES)
    assert caught.value.why == "no_sentence"
    quotes, lines = explanation.split("[1] «a»\n**EXPLANATION:**\nTeikums. [1]")
    assert (quotes, lines) == ("[1] «a»", ["Teikums. [1]"])
    assert explanation.split("[1] «a»\nAn explanation follows.") == (
        "[1] «a»\nAn explanation follows.",
        [],
    )
