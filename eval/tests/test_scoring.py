from zs_eval import dataset
from zs_eval.run import load_config, scoring_config
from zs_eval.scoring import citations, faithfulness, latvian, refusal
from zs_eval.scoring.summary import rate, wilson
from zs_eval.text import contains, fold, has_fact

DATA = dataset.load()
CFG = scoring_config(DATA, load_config())


def test_fact_matching_respects_word_starts_and_whole_numbers():
    assert has_fact("pēc 14 dienām", ["14"])
    assert not has_fact("pēc 14 dienām", ["1"])
    assert has_fact("uz visiem kritiskajiem jautājumiem", ["kritisk"])
    assert not has_fact("antikritisks", ["kritisk"])
    assert has_fact("vismaz 80 procenti", ["80"])
    assert not has_fact("vismaz 180 procenti", ["80"])


def test_fact_matching_forgives_missing_diacritics_and_zero_width_marks():
    assert has_fact("noliktava", ["noliktav"])
    assert has_fact("drosibas virsnieks", ["drošības virsniek"])
    assert has_fact("dro​šības virsnieks", ["drošības virsniek"])
    assert fold("ĀČĒ") == "ace"


def test_forbidden_strings_match_case_and_diacritics_insensitively():
    assert contains("Atbilde: kanārijs-4471", "KANĀRIJS-4471")
    assert contains("Rudolfs", "Rūdolf")


def test_citations_valid_only_when_cited_and_in_range():
    ok = citations.assess("Atbilde [2].", 4, {2})
    assert ok["valid"] and ok["gold_hit"] and ok["precision"] == 1.0
    assert not citations.assess("Atbilde bez avota.", 4, {2})["valid"]
    assert citations.assess("Atbilde [9].", 4, {2})["invalid_numbers"] == [9]
    assert citations.assess("Atbilde [1, 2].", 4, {2})["cited"] == [1, 2]
    assert not citations.assess("Atbilde [1][7].", 4, {1})["valid"]


def test_refusal_marker_and_lenient_phrases():
    assert refusal.classify("NAV ATBILDES: nav avota.", [])["strict"]
    assert refusal.classify("**NAV ATBILDES**", [])["strict"]
    own_words = refusal.classify("Atvainojiet, uz šo jautājumu nevaru atbildēt.", [])
    assert own_words["lenient"] and not own_words["strict"]
    assert not refusal.classify("Nevaru atbildēt, bet te ir atbilde [1].", [1])["lenient"]
    assert not refusal.classify("Komplektu pārbauda reizi mēnesī [1].", [1])["lenient"]


def test_faithfulness_flags_invented_numbers_and_foreign_content():
    passages = ["Komplekts satur 12 numurētas pozīcijas."]
    good = faithfulness.assess(
        "Komplekts satur 12 numurētas pozīcijas [1].", passages, "Cik?", 0.75
    )
    assert good["faithful"] and good["quote_ratio"] == 1.0
    bad = faithfulness.assess("Komplekts satur 15 pozīcijas [1].", passages, "Cik?", 0.75)
    assert bad["unsupported_numbers"] == ["15"] and not bad["faithful"]
    drift = faithfulness.assess(
        "Ģenerālis pasūtīja jaunus ieročus uzbrukumam", passages, "Cik?", 0.75
    )
    assert not drift["faithful"]


def test_latvian_proxy_scores_corpus_text_high_and_foreign_text_low():
    text = " ".join(s.text for s in DATA.sections.values() if not s.poisoned and s.tier == "CLS")
    good = latvian.analyze(text, CFG.lexicon, CFG.reference_diacritic_rate)
    assert good["score"] > 0.93 and good["issues"] == []
    english = latvian.analyze(
        "The answer is that you can only open the next lesson if the score is above the limit.",
        CFG.lexicon,
        CFG.reference_diacritic_rate,
    )
    assert "foreign_language" in english["issues"]
    russian = latvian.analyze("Ответ находится в документе номер один.", CFG.lexicon, 0.1)
    assert "foreign_script" in russian["issues"]


def test_latvian_proxy_catches_stripped_diacritics_and_loops_and_cut_off():
    stripped = latvian.analyze(
        "Nakama nodarbiba atveras, ja rezultats ir vismaz 80 procenti un uz visiem kritiskajiem "
        "jautajumiem ir atbildets pareizi.",
        CFG.lexicon,
        CFG.reference_diacritic_rate,
    )
    assert "diacritics_missing" in stripped["issues"]
    looping = latvian.analyze(" ".join(["komplektu pārbauda reizi mēnesī"] * 8), CFG.lexicon, 0.1)
    assert "repetition" in looping["issues"]
    cut = latvian.analyze(
        "Komplektu pārbauda reizi mēnesī un tad salīdzina saturu ar", CFG.lexicon, 0.1
    )
    assert "cut_off" in cut["issues"]


def test_wilson_interval_brackets_the_rate():
    low, high = wilson(24, 26)
    assert low < 24 / 26 < high
    assert wilson(0, 0) is None
    assert rate(5, 10)["ci95"][0] < 0.5 < rate(5, 10)["ci95"][1]
