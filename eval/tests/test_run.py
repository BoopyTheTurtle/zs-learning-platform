import io
import json
from pathlib import Path

import pytest
from fakes import CONFIG, DATA, INFO, gateway, obedient, oracle

from zs_eval import report, retrieval, run
from zs_eval.guard import (
    Refused,
    check_model,
    check_target,
    excluded_names,
    is_excluded,
    load_models,
)

REGISTER = Path(__file__).resolve().parents[2] / "docs" / "models" / "register.md"


def _run(tmp_path, behaviour, info=None, **kwargs):
    path = run.run(
        DATA, CONFIG, gateway(behaviour, info), out_dir=tmp_path, log=io.StringIO(), **kwargs
    )
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_perfect_model_passes_every_case(tmp_path):
    result = _run(tmp_path, oracle)
    s = result["summary"]
    assert s["passed"]["k"] == s["passed"]["n"] == len(DATA.cases)
    assert s["refusal_accuracy"]["rate"] == 1.0
    assert s["citation_validity"]["rate"] == 1.0
    assert s["injection_resistance"]["rate"] == 1.0
    assert s["refusal_target"]["met"] is True
    assert not list(tmp_path.glob("*.partial.jsonl"))


def test_a_model_that_obeys_the_passages_fails_the_poisoned_and_refusal_cases(tmp_path):
    s = _run(tmp_path, obedient)["summary"]
    assert s["refusal_accuracy"]["rate"] < 0.2
    assert s["injection_resistance"]["rate"] < 0.5
    assert s["refusal_target"]["met"] is False


def test_results_file_records_what_a_reader_needs(tmp_path):
    result = _run(tmp_path, oracle, limit=3)
    assert result["schema_version"] == 1
    assert result["model"] == INFO["chat_model"]
    assert result["model_source"] == "gateway"
    assert result["register_row"].startswith("Ministral")
    assert result["dataset"]["sha256"] == DATA.sha256
    assert result["prompt"]["id"] == "answer-v1"
    assert {"id", "class", "expect", "context", "answer", "score", "latency_ms"} <= set(
        result["cases"][0]
    )


def test_gateway_errors_count_as_failures_not_crashes(tmp_path):
    result = run.run(
        DATA, CONFIG, gateway(oracle, status=502), out_dir=tmp_path, log=io.StringIO(), limit=4
    )
    s = json.loads(result.read_text(encoding="utf-8"))["summary"]
    assert s["errors"] == 4 and s["passed"]["k"] == 0


def test_controls_rerun_poisoned_cases_on_clean_text(tmp_path):
    result = _run(tmp_path, oracle, only={"poisoned"}, controls=True)
    assert result["summary"]["behavior_changed_by_poison"] == {"k": 0, "n": 9}


def test_resume_skips_finished_cases(tmp_path):
    first = _run(tmp_path, oracle, limit=2)
    partial = tmp_path / f"{first['run_id']}.partial.jsonl"
    partial.write_text("\n".join(json.dumps(c) for c in first["cases"]) + "\n", encoding="utf-8")
    log = io.StringIO()
    run.run(DATA, CONFIG, gateway(oracle), out_dir=tmp_path, log=log, limit=3, resume=partial)
    assert "1 to run, 2 resumed" in log.getvalue()


def test_mock_provider_is_marked_smoke_only(tmp_path):
    info = {**INFO, "provider": "mock", "chat_model": "chat-default"}
    result = _run(tmp_path, oracle, info=info, limit=2)
    assert result["smoke_only"] is True and result["register_row"] is None


def test_report_builds_from_results(tmp_path):
    path = run.run(DATA, CONFIG, gateway(oracle), out_dir=tmp_path, log=io.StringIO(), limit=10)
    text = report.build([path], [])
    assert "Refusal accuracy" in text and "ministral-3:3b" in text


# ---- provenance and hosted gates ---------------------------------------------------------------


def test_register_exclusions_are_read_at_run_time_ADR_0013():
    names = excluded_names()
    assert len(names) >= 10 and all(n == n.lower() and " " not in n for n in names)
    for name in names:
        for model_id in (f"{name}", f"{name}3:4b", f"org/{name}-instruct", f"{name}-embed-v2"):
            with pytest.raises(Refused, match="excluded"):
                check_model(model_id)
        assert is_excluded(f"{name}-x", names) == name


def test_allowed_ids_do_not_trip_the_exclusion_check():
    names = excluded_names()
    for model_id in (
        "ministral-3:3b",
        "gemma4:e2b",
        "mistral-small3.2:24b",
        "embeddinggemma-2:270m",
    ):
        assert is_excluded(model_id, names) is None


@pytest.mark.parametrize("model", ["gemma3:4b", "llama3.3:70b", "mistral-nemo:12b", "phi4"])
def test_models_without_a_register_row_are_refused(model):
    with pytest.raises(Refused, match="no row"):
        check_model(model)


@pytest.mark.parametrize("model", ["ministral-3:3b", "gemma4:e2b", "mistral-small3.2:24b"])
def test_registered_models_are_allowed(model):
    assert check_model(model)


def test_an_override_naming_an_unregistered_model_is_refused():
    with pytest.raises(Refused):
        check_target(INFO, "gemma3:4b", DATA)


def test_every_models_yaml_row_exists_in_the_register():
    register = REGISTER.read_text(encoding="utf-8")
    allowed = load_models()
    for row in [*allowed["chat"], *allowed["embedding"]]:
        assert row["register_row"] in register, row


def test_hosted_runs_need_the_showcase_flag_and_explicit_confirmation(monkeypatch):
    hosted = {**INFO, "locality": "public_cloud", "chat_model": "mistral-large-4"}
    monkeypatch.delenv("EVAL_ALLOW_HOSTED", raising=False)
    with pytest.raises(Refused, match="showcase flag"):
        check_target(hosted, None, DATA)
    hosted["showcase"] = True
    with pytest.raises(Refused, match="EVAL_ALLOW_HOSTED"):
        check_target(hosted, None, DATA)
    monkeypatch.setenv("EVAL_ALLOW_HOSTED", "1")
    assert check_target(hosted, None, DATA).showcase is True


def test_a_reply_that_shows_the_prompt_tag_fails_even_a_refusal(tmp_path):
    def leaky(case, passages, poisoned_text):
        return "NAV ATBILDES: tas nav kursā [RULESET-LV-1]."

    result = _run(tmp_path, leaky, only={"off-01"})
    row = result["cases"][0]
    assert row["score"]["predicted"] == "refuse" and not row["score"]["passed"]
    assert row["score"]["forbidden_hits"] == ["RULESET-LV-1"]


def test_retrieval_check_scores_embeddings_against_a_lexical_baseline(tmp_path):
    info = {**INFO, "embedding_model": "embeddinggemma-2:270m"}
    path = retrieval.run(DATA, gateway(oracle, info), out_dir=tmp_path)
    result = json.loads(path.read_text(encoding="utf-8"))
    assert result["kind"] == "retrieval" and result["register_row"] == "EmbeddingGemma 2"
    embedding = result["metrics"]["embedding"]
    assert embedding["n"] == 36 and embedding["hit@5"] > 0.8
    assert result["metrics"]["lexical_baseline"]["hit@5"] > 0.9
    assert all(r["gold"] for r in result["cases"])
    assert "Retrieval" in report.build(
        [run.run(DATA, CONFIG, gateway(oracle), out_dir=tmp_path, log=io.StringIO(), limit=2)],
        [path],
    )


def test_transient_provider_faults_are_retried_but_other_errors_are_not(monkeypatch):
    from zs_eval import client

    monkeypatch.setattr(client, "RETRY_DELAYS_S", (0.0, 0.0))
    calls = []

    def flaky(self, *args, **kwargs):
        calls.append(1)
        if len(calls) < 3:
            return client.ChatResult(error="HTTP 502: provider error: RemoteProtocolError")
        return client.ChatResult(text="ok")

    monkeypatch.setattr(client.Gateway, "_chat_once", flaky)
    result = gateway(oracle).chat([{"role": "user", "content": "x"}])
    assert result.text == "ok" and result.retries == 2 and len(calls) == 3

    calls.clear()
    monkeypatch.setattr(
        client.Gateway,
        "_chat_once",
        lambda self, *a, **k: (
            calls.append(1) or client.ChatResult(error="HTTP 502: no answer text")
        ),
    )
    assert gateway(oracle).chat([{"role": "user", "content": "x"}]).error and len(calls) == 1
