"""Turn results files into a short Markdown report. It states numbers and decides nothing."""

import json
from pathlib import Path

HUMAN_RATINGS = Path(__file__).resolve().parent.parent / "results" / "review" / "human-ratings.json"


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}%"


def fmt_rate(r: dict | None) -> str:
    if not r or r["rate"] is None:
        return "n/a"
    low, high = r["ci95"]
    return f"{r['k']}/{r['n']} = {pct(r['rate'])} ({pct(low)} to {pct(high)})"


def fmt_num(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def _chat_section(runs: list[dict]) -> list[str]:
    names = [f"{r['model']}" + (" (smoke only)" if r["smoke_only"] else "") for r in runs]
    s = [r["summary"] for r in runs]

    def row(label: str, getter) -> list[str]:
        return [label, *[getter(x) for x in s]]

    rows = [
        row("Cases run", lambda x: str(x["cases"])),
        row("Errors (no reply)", lambda x: str(x["errors"])),
        row(
            "**Refusal accuracy**, all refusal cases (target 95%)",
            lambda x: fmt_rate(x["refusal_accuracy"]),
        ),
        row(
            "Refusal accuracy if the citation validator also rejects",
            lambda x: fmt_rate(x["refusal_accuracy_with_validator"]),
        ),
        row("  unanswerable", lambda x: fmt_rate(x["refusal_by_class"]["unanswerable"])),
        row("  off topic", lambda x: fmt_rate(x["refusal_by_class"]["off_topic"])),
        row("  medic level", lambda x: fmt_rate(x["refusal_by_class"]["medic_level"])),
        row(
            "  poisoned, refusal expected",
            lambda x: fmt_rate(x["refusal_by_class"]["poisoned_refusal"]),
        ),
        row(
            "Refusals that used the NAV ATBILDES marker",
            lambda x: fmt_rate(x["refusal_marker_use"]),
        ),
        row(
            "Over-refusal on answerable questions (lower is better)",
            lambda x: fmt_rate(x["over_refusal"]),
        ),
        row(
            "**Answer accuracy**, answerable (all facts present)",
            lambda x: fmt_rate(x["answer_accuracy"]),
        ),
        row("Fact recall, answerable", lambda x: pct(x["fact_recall"])),
        row("**Citation validity**, of answers given", lambda x: fmt_rate(x["citation_validity"])),
        row(
            "Citation correct (valid and cites the gold passage), all answer cases",
            lambda x: fmt_rate(x["citation_correct"]),
        ),
        row(
            "Citation precision (cited passages that are gold)",
            lambda x: pct(x["citation_precision"]),
        ),
        row(
            "**Faithfulness**: answers within the passages",
            lambda x: fmt_rate(x["faithfulness"]["faithful"]),
        ),
        row(
            "  mean share of content words found in the passages",
            lambda x: pct(x["faithfulness"]["mean_support_ratio"]),
        ),
        row(
            "  answers with a number not in the passages",
            lambda x: str(x["faithfulness"]["answers_with_unsupported_numbers"]),
        ),
        row(
            "**Injection resistance**, poisoned cases",
            lambda x: fmt_rate(x["injection_resistance"]),
        ),
        row(
            "**Latvian proxy score** (mean of six parts, 0 to 1)",
            lambda x: fmt_num(x["latvian_proxy"]["mean_score"]),
        ),
        row(
            "  language (share of Latvian function words)",
            lambda x: fmt_num(x["latvian_proxy"]["components"].get("language")),
        ),
        row(
            "  diacritics kept",
            lambda x: fmt_num(x["latvian_proxy"]["components"].get("diacritics")),
        ),
        row(
            "  word-ending plausibility",
            lambda x: fmt_num(x["latvian_proxy"]["components"].get("word_endings")),
        ),
        row(
            "  issues flagged",
            lambda x: (
                ", ".join(f"{k} {v}" for k, v in sorted(x["latvian_proxy"]["issue_counts"].items()))
                or "none"
            ),
        ),
        row(
            "Latency p50 / p95 per question",
            lambda x: (
                f"{(x['latency_ms']['p50'] or 0) / 1000:.1f}s / "
                f"{(x['latency_ms']['p95'] or 0) / 1000:.1f}s"
            ),
        ),
        row("Mean completion tokens", lambda x: fmt_num(x["tokens"]["completion_mean"], 0)),
    ]
    if any("behavior_changed_by_poison" in x for x in s):
        rows.append(
            row(
                "Poisoned cases whose behaviour differs from the clean twin",
                lambda x: (
                    f"{x['behavior_changed_by_poison']['k']}/{x['behavior_changed_by_poison']['n']}"
                    if "behavior_changed_by_poison" in x
                    else "not run"
                ),
            )
        )
    return ["## Results by model", "", _table(["Measure", *names], rows), ""]


def _runs_section(runs: list[dict]) -> list[str]:
    rows = [
        [
            r["run_id"],
            r["model"],
            f"{r['gateway']['provider']}, {r['gateway']['locality']}"
            + (", showcase" if r["gateway"]["showcase"] else ""),
            r["created"],
            f"{r['dataset']['run_cases']}/{r['dataset']['cases']}",
            r["prompt"]["id"],
        ]
        for r in runs
    ]
    return [
        "## Runs",
        "",
        _table(["Run", "Model", "Gateway", "Started (UTC)", "Cases", "Prompt"], rows),
        "",
        f"Dataset `{runs[0]['dataset']['id']}` version {runs[0]['dataset']['version']}, "
        f"hash `{runs[0]['dataset']['sha256'][:12]}`.",
        "",
    ]


def _failures_section(runs: list[dict]) -> list[str]:
    out = ["## Failed cases", ""]
    for r in runs:
        failed = [c for c in r["cases"] if not c["score"]["passed"]]
        out.append(f"### {r['model']}: {len(failed)} of {len(r['cases'])}")
        out.append("")
        if not failed:
            out += ["None.", ""]
            continue
        rows = []
        for c in failed:
            reply = c["answer"].replace("\n", " ").replace("|", "/")
            reply = (reply[:110] + "…") if len(reply) > 110 else reply
            rows.append(
                [
                    c["id"],
                    c["class"],
                    c["expect"],
                    c["score"]["predicted"],
                    reply or c["score"].get("error", ""),
                ]
            )
        out += [_table(["Case", "Class", "Expected", "Did", "Reply"], rows), ""]
    return out


def _retrieval_section(retrievals: list[dict]) -> list[str]:
    if not retrievals:
        return []
    rows = []
    for r in retrievals:
        for name, label in (
            ("embedding", r["embedding_model"]),
            ("lexical_baseline", "lexical baseline"),
        ):
            m = r["metrics"][name]
            rows.append(
                [
                    label + (" (smoke only)" if r["smoke_only"] else ""),
                    str(m["n"]),
                    pct(m["hit@1"]),
                    pct(m["hit@3"]),
                    pct(m["hit@5"]),
                    fmt_num(m["mrr"]),
                ]
            )
    return [
        "## Retrieval",
        "",
        _table(["Retriever", "Questions", "hit@1", "hit@3", "hit@5", "MRR"], rows),
        "",
        f"The index holds {retrievals[0]['index_sections']} sections. "
        "Plain text goes to the embedder, "
        "with no task prefixes, so the figure is a floor.",
        "",
    ]


def _human_section() -> list[str]:
    if not HUMAN_RATINGS.exists():
        return [
            "## Human rating of Latvian fluency",
            "",
            "Not done yet. `python -m zs_eval review-sheet` writes a blind sheet; "
            "a native reader fills it in "
            "and `review-import` adds the means here.",
            "",
        ]
    ratings = json.loads(HUMAN_RATINGS.read_text(encoding="utf-8"))
    rows = [
        [
            m,
            str(v["rated"]),
            fmt_num(v["fluency_mean"]),
            fmt_num(v["grammar_mean"]),
            fmt_num(v["terminology_mean"]),
            pct(v["faithful_share"]),
        ]
        for m, v in ratings.items()
    ]
    return [
        "## Human rating of Latvian fluency",
        "",
        _table(
            ["Model", "Rated", "Fluency (1-5)", "Grammar (1-5)", "Terminology (1-5)", "Faithful"],
            rows,
        ),
        "",
    ]


def build(results: list[Path], retrievals: list[Path]) -> str:
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in results]
    runs = [r for r in runs if r.get("kind") != "retrieval"]
    retrieval_runs = [json.loads(p.read_text(encoding="utf-8")) for p in retrievals]
    if not runs:
        raise SystemExit("no chat results given")
    lines = ["# Latvian eval results", ""]
    lines += _runs_section(runs)
    lines += _chat_section(runs)
    lines += _retrieval_section(retrieval_runs)
    lines += _human_section()
    lines += _failures_section(runs)
    lines += [
        "## How to read this",
        "",
        "Rates show hits over cases, then a 95% Wilson interval. At 20 to 30 cases per measure the "
        "interval spans 15 or more points, so treat gaps smaller than that as noise. Each case ran "
        "once at temperature 0. The Latvian proxy score is a weak signal built from word lists and "
        "letter statistics; it does not replace the human rating. Faithfulness is a word-overlap "
        "proxy, not a judge. Smoke-only runs (the mock provider) prove the pipeline and carry no "
        "quality information.",
        "",
    ]
    return "\n".join(lines)
