"""AST-07, SEC-03 (#269): a document named in the question, by title in any case form or by
designation, leads the passages, and the classification filter stays in the statement."""

from app.gateway import GatewayError
from app.search import designations, title_stems
from tests.corpus import search, upload_and_approve
from tests.test_search_headings import titles

# The named document mentions the subject once; the other one is all about it.
NAMED = [("h1", "Ievads"), ("p", "Žņaugu pievelk virs brūces.")]
LOUDER = [
    ("h1", "Žņaugs"),
    ("p", "Žņaugs, žņaugs un vēlreiz žņaugs: žņaugu uzliek, žņaugu pievelk, žņaugs glābj dzīvību."),
]


def keyword_only(env) -> None:
    env.gateway.fail_embeddings = GatewayError("down")


def test_ast07_a_document_named_in_the_question_leads_a_better_scoring_passage(index_env):
    upload_and_approve(LOUDER, "public", "Ekipējuma saraksts")
    upload_and_approve(NAMED, "public", "Pirmā palīdzība kaujas laukā")
    keyword_only(index_env)
    assert titles(search("žņaugu")) == ["Ekipējuma saraksts", "Pirmā palīdzība kaujas laukā"]
    found = titles(search("ko saka pirmā palīdzība kaujas laukā par žņaugu"))
    assert found == ["Pirmā palīdzība kaujas laukā", "Ekipējuma saraksts"]


def test_ast07_the_title_matches_in_another_case_form_and_without_diacritics(index_env):
    upload_and_approve(LOUDER, "public", "Ekipējuma saraksts")
    upload_and_approve(NAMED, "public", "Pirmā palīdzība kaujas laukā")
    keyword_only(index_env)
    for question in (
        "ko darīt pēc pirmās palīdzības kaujas laukā, ja vajag žņaugu",
        "pirmas palidzibas kaujas lauka zņaugu",
    ):
        assert titles(search(question))[0] == "Pirmā palīdzība kaujas laukā", question


def test_ast07_a_question_naming_only_part_of_a_title_changes_nothing(index_env):
    upload_and_approve(LOUDER, "public", "Ekipējuma saraksts")
    upload_and_approve(NAMED, "public", "Pirmā palīdzība kaujas laukā")
    keyword_only(index_env)
    assert titles(search("pirmā palīdzība žņaugu"))[0] == "Ekipējuma saraksts"


def test_ast07_a_designation_matches_exactly_and_not_a_longer_number(index_env):
    upload_and_approve(LOUDER, "public", "Ekipējuma saraksts")
    upload_and_approve(NAMED, "public", "AJP-3.2 Sauszemes operācijas")
    upload_and_approve(NAMED, "public", "AJP-3.21 Jūras operācijas")
    keyword_only(index_env)
    assert titles(search("ko saka AJP-3.2 par žņaugu"))[0] == "AJP-3.2 Sauszemes operācijas"
    assert titles(search("ko saka ajp 3.21 par žņaugu"))[0] == "AJP-3.21 Jūras operācijas"
    assert titles(search("ko saka AJP-3.3 par žņaugu"))[0] == "Ekipējuma saraksts"


def test_sec03_a_named_document_above_the_clearance_changes_nothing(index_env):
    upload_and_approve(LOUDER, "public", "Ekipējuma saraksts")
    upload_and_approve(NAMED, "restricted", "AJP-3.2 Slepenā kārtība")
    keyword_only(index_env)
    asked = "ko saka AJP-3.2 Slepenā kārtība par žņaugu"
    seen = search(asked, clearance="public").json()["results"]
    assert [r["document_title"] for r in seen] == ["Ekipējuma saraksts"]
    assert search(asked, clearance="restricted").json()["results"][0]["document_title"] == (
        "AJP-3.2 Slepenā kārtība"
    )


def test_ast07_title_words_and_designations_are_read_from_a_title():
    assert designations("AJP-3.2 Sauszemes operācijas") == ["ajp-3.2"]
    assert designations("Pirmā palīdzība") == []
    assert title_stems("Pirmā palīdzība kaujas laukā") == ["pirm", "palidzib", "kauj", "lauk"]
