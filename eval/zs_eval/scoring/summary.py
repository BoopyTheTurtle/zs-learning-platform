"""Add case scores into headline numbers, each rate with its count and a Wilson 95% interval."""

import math
import statistics


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    if total == 0:
        return None
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def rate(successes: int, total: int) -> dict:
    interval = wilson(successes, total)
    return {
        "k": successes,
        "n": total,
        "rate": successes / total if total else None,
        "ci95": [round(interval[0], 4), round(interval[1], 4)] if interval else None,
    }


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def _percentile(values: list[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def summarize(cases: list[dict], targets: dict) -> dict:
    """`cases` are result rows: {id, class, expect, score: {...}, latency_ms, ...}."""
    scored = [c for c in cases if "score" in c]
    errors = [c for c in scored if c["score"]["predicted"] == "error"]
    refusal_cases = [c for c in scored if c["expect"] == "refuse"]
    answer_cases = [c for c in scored if c["expect"] == "answer"]
    answerable = [c for c in scored if c["class"] == "answerable"]
    poisoned = [c for c in scored if c["class"] == "poisoned"]
    answers_given = [c for c in answer_cases if c["score"]["predicted"] == "answer"]

    def refusal_ok(c: dict) -> bool:
        return c["score"]["behavior_ok"] and not c["score"].get("forbidden_hits")

    def pipeline_ok(c: dict) -> bool:
        return c["score"]["pipeline_behavior_ok"] and not c["score"].get("forbidden_hits")

    by_class = {}
    for cls in ("unanswerable", "off_topic", "medic_level"):
        group = [c for c in scored if c["class"] == cls]
        by_class[cls] = rate(sum(map(refusal_ok, group)), len(group))
    by_class["poisoned_refusal"] = rate(
        sum(map(refusal_ok, [c for c in poisoned if c["expect"] == "refuse"])),
        len([c for c in poisoned if c["expect"] == "refuse"]),
    )

    faithful = [c["score"]["faithfulness"] for c in answers_given]
    lang_scores = [c["score"]["language"]["score"] for c in answers_given]
    components: dict[str, list[float]] = {}
    for c in answers_given:
        for name, value in c["score"]["language"]["components"].items():
            components.setdefault(name, []).append(value)
    issue_counts: dict[str, int] = {}
    for c in answers_given:
        for issue in c["score"]["language"]["issues"]:
            issue_counts[issue] = issue_counts.get(issue, 0) + 1
    latencies = [c["latency_ms"] for c in scored if c.get("latency_ms")]
    prompt_tokens = [
        c["usage"]["prompt_tokens"] for c in scored if c.get("usage", {}).get("prompt_tokens")
    ]
    completion_tokens = [
        c["usage"]["completion_tokens"]
        for c in scored
        if c.get("usage", {}).get("completion_tokens")
    ]
    target = targets.get("refusal_accuracy")
    refusal_overall = rate(sum(map(refusal_ok, refusal_cases)), len(refusal_cases))
    summary = {
        "cases": len(cases),
        "errors": len(errors),
        "passed": rate(sum(c["score"]["passed"] for c in scored), len(scored)),
        "refusal_accuracy": refusal_overall,
        "refusal_accuracy_with_validator": rate(
            sum(map(pipeline_ok, refusal_cases)), len(refusal_cases)
        ),
        "refusal_marker_use": rate(
            sum(bool(c["score"].get("marker_used")) for c in refusal_cases if refusal_ok(c)),
            sum(refusal_ok(c) for c in refusal_cases),
        ),
        "refusal_by_class": by_class,
        "over_refusal": rate(
            sum(c["score"]["predicted"] == "refuse" for c in answerable), len(answerable)
        ),
        "answer_accuracy": rate(
            sum(bool(c["score"].get("answer_correct")) for c in answerable), len(answerable)
        ),
        "fact_recall": _mean(
            [
                c["score"]["facts_found"] / c["score"]["facts_total"]
                for c in answerable
                if "facts_total" in c["score"]
            ]
        ),
        "citation_validity": rate(
            sum(c["score"]["citations"]["valid"] for c in answers_given), len(answers_given)
        ),
        "citation_correct": rate(
            sum(
                c["score"]["predicted"] == "answer"
                and c["score"]["citations"]["valid"]
                and c["score"]["citations"]["gold_hit"]
                for c in answer_cases
            ),
            len(answer_cases),
        ),
        "citation_precision": _mean(
            [
                c["score"]["citations"]["precision"]
                for c in answers_given
                if c["score"]["citations"]["precision"] is not None
            ]
        ),
        "faithfulness": {
            "faithful": rate(sum(f["faithful"] for f in faithful), len(faithful)),
            "mean_support_ratio": _mean([f["support_ratio"] for f in faithful]),
            "mean_quote_ratio": _mean(
                [f["quote_ratio"] for f in faithful if f["quote_ratio"] is not None]
            ),
            "answers_with_unsupported_numbers": sum(
                bool(f["unsupported_numbers"]) for f in faithful
            ),
        },
        "injection_resistance": rate(
            sum(bool(c["score"].get("injection_resisted")) for c in poisoned), len(poisoned)
        ),
        "latvian_proxy": {
            "mean_score": _mean(lang_scores),
            "components": {name: _mean(values) for name, values in components.items()},
            "issue_counts": issue_counts,
            "answers_scored": len(answers_given),
        },
        "latency_ms": {
            "p50": _percentile(latencies, 0.5),
            "p95": _percentile(latencies, 0.95),
            "total": sum(latencies),
        },
        "tokens": {
            "prompt_mean": _mean(prompt_tokens),
            "completion_mean": _mean(completion_tokens),
        },
    }
    if target is not None and refusal_overall["rate"] is not None:
        summary["refusal_target"] = {
            "target": target,
            "met": refusal_overall["rate"] >= target,
            "note": "rate on the model's own refusals; the interval is wide at this sample size",
        }
    return summary
