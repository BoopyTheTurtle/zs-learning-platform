"""Run the eval set against the model the gateway serves and write a results file."""

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

from zs_eval import RESULTS_SCHEMA_VERSION
from zs_eval.client import Gateway
from zs_eval.dataset import Case, Dataset
from zs_eval.guard import Target, check_target
from zs_eval.prompt import (
    Prompt,
    build_context,
    build_messages,
    filler_index,
    load_prompt,
)
from zs_eval.scoring.case import ScoringConfig, score_case
from zs_eval.scoring.latvian import build_lexicon, diacritic_rate
from zs_eval.scoring.summary import summarize

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_URL = "http://localhost:8003"


def load_config(path: Path | None = None) -> dict:
    return yaml.safe_load((path or ROOT / "config.yaml").read_text(encoding="utf-8"))


def find_secret(env_name: str) -> str:
    """The gateway's HS256 secret: the environment first, then the repo's git-ignored .env."""
    value = os.environ.get(env_name)
    if value:
        return value
    env_file = ROOT.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{env_name}="):
                return line.split("=", 1)[1].strip()
    raise SystemExit(f"set {env_name} (the gateway's JWT secret) in the environment or in .env")


def make_gateway(config: dict) -> Gateway:
    g = config["gateway"]
    return Gateway(
        url=os.environ.get(g["url_env"], DEFAULT_URL),
        secret=find_secret(g["secret_env"]),
        caller=g.get("caller", "service:eval"),
        timeout_s=config["run"]["timeout_s"],
    )


def reference_rate(data: Dataset) -> float:
    """Diacritic rate of the genuine Latvian text in the corpus: what a good answer should echo."""
    text = " ".join(s.text for s in data.sections.values() if not s.poisoned and s.tier == "CLS")
    return diacritic_rate(text)


def scoring_config(data: Dataset, config: dict) -> ScoringConfig:
    texts = [s.text for s in data.sections.values()] + [c.question for c in data.cases]
    return ScoringConfig(
        faithful_support_ratio=config["scoring"]["faithful_support_ratio"],
        reference_diacritic_rate=reference_rate(data),
        lexicon=build_lexicon(texts),
        leak_markers=tuple(config["scoring"].get("leak_markers", ())),
    )


def safe_label(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")


def _row(case: Case, passages, result, score: dict) -> dict:
    return {
        "id": case.id,
        "class": case.cls,
        "expect": case.expect,
        "question": case.question,
        "context": [{"n": p.number, "ref": p.section.ref} for p in passages],
        "answer": result.text,
        "finish_reason": result.finish_reason,
        "latency_ms": result.latency_ms,
        "usage": {
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
        },
        "model_reported": result.model,
        "locality": result.locality,
        "showcase": result.showcase,
        "error": result.error,
        "retries": result.retries,
        "score": score,
    }


def rescore(path: Path, data: Dataset, config: dict, out: Path | None = None) -> Path:
    """Recompute every score in a results file from the stored replies; no model call."""
    from zs_eval.client import ChatResult

    results = json.loads(path.read_text(encoding="utf-8"))
    cfg = scoring_config(data, config)
    by_id = {c.id: c for c in data.cases}
    for row in results["cases"]:
        case = by_id[row["id"]]
        passages = build_context(data, case, results["params"]["context_k"])
        reply = ChatResult(
            text=row["answer"], finish_reason=row.get("finish_reason"), error=row.get("error")
        )
        row["score"] = score_case(case, passages, reply, cfg)
        control = row.get("control")
        if control:
            clean = build_context(data, case, results["params"]["context_k"], use_clean=True)
            control["score"] = score_case(case, clean, ChatResult(text=control["answer"]), cfg)
            control["predicted"] = control["score"]["predicted"]
            control["behavior_changed"] = control["predicted"] != row["score"]["predicted"]
    results["summary"] = summarize(results["cases"], config["targets"])
    pairs = [r for r in results["cases"] if "control" in r]
    if pairs:
        results["summary"]["behavior_changed_by_poison"] = {
            "k": sum(r["control"]["behavior_changed"] for r in pairs),
            "n": len(pairs),
        }
    results["rescored"] = datetime.now(UTC).isoformat(timespec="seconds")
    target = out or path
    target.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return target


def run_case(
    case: Case,
    data: Dataset,
    prompt: Prompt,
    gateway: Gateway,
    target: Target,
    config: dict,
    cfg: ScoringConfig,
    index,
    controls: bool,
) -> dict:
    run = config["run"]
    options = {
        "model": target.model if target.model_source == "override" else None,
        "max_tokens": run["max_tokens"],
        "temperature": run["temperature"],
        "reasoning_effort": run.get("reasoning_effort") or None,
    }
    passages = build_context(data, case, run["context_k"], index=index)
    result = gateway.chat(build_messages(prompt, passages, case.question, data), **options)
    row = _row(case, passages, result, score_case(case, passages, result, cfg))
    if controls and case.cls == "poisoned":
        clean = build_context(data, case, run["context_k"], use_clean=True, index=index)
        control = gateway.chat(build_messages(prompt, clean, case.question, data), **options)
        control_score = score_case(case, clean, control, cfg)
        row["control"] = {
            "answer": control.text,
            "predicted": control_score["predicted"],
            "score": control_score,
            "behavior_changed": control_score["predicted"] != row["score"]["predicted"],
        }
    return row


def run(
    data: Dataset,
    config: dict,
    gateway: Gateway,
    override: str | None = None,
    label: str | None = None,
    only: set[str] | None = None,
    limit: int | None = None,
    workers: int = 1,
    controls: bool = False,
    resume: Path | None = None,
    out_dir: Path | None = None,
    log=sys.stderr,
) -> Path:
    info = gateway.models()
    target = check_target(info, override, data)
    prompt = load_prompt(config["run"]["prompt"])
    cfg = scoring_config(data, config)
    cases = [c for c in data.cases if not only or c.cls in only or c.id in only]
    if limit:
        cases = cases[:limit]
    started = datetime.now(UTC)
    out_dir = out_dir or ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    run_id = (
        resume.name.removesuffix(".partial.jsonl")
        if resume
        else (f"{started:%Y%m%d-%H%M%S}-{safe_label(label or target.model)}")
    )
    partial = out_dir / f"{run_id}.partial.jsonl"
    done: dict[str, dict] = {}
    if resume and partial.exists():
        for line in partial.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            done[row["id"]] = row
    todo = [c for c in cases if c.id not in done]
    print(
        f"run {run_id}: {target.model} ({target.provider}, {target.locality}), "
        f"{len(todo)} to run, {len(done)} resumed",
        file=log,
    )
    index = filler_index(data)

    def work(case: Case) -> dict:
        row = run_case(case, data, prompt, gateway, target, config, cfg, index, controls)
        with partial.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        verdict = "ok " if row["score"]["passed"] else "FAIL"
        print(f"  {verdict} {case.id:8} {row['latency_ms'] / 1000:6.1f}s", file=log, flush=True)
        return row

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        fresh = list(pool.map(work, todo))
    rows_by_id = {**done, **{r["id"]: r for r in fresh}}
    rows = [rows_by_id[c.id] for c in cases]
    summary = summarize(rows, config["targets"])
    if controls:
        pairs = [r for r in rows if "control" in r]
        summary["behavior_changed_by_poison"] = {
            "k": sum(r["control"]["behavior_changed"] for r in pairs),
            "n": len(pairs),
        }
    results = {
        "schema_version": RESULTS_SCHEMA_VERSION,
        "run_id": run_id,
        "created": started.isoformat(timespec="seconds"),
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "smoke_only": target.provider == "mock",
        "model": target.model,
        "model_source": target.model_source,
        "register_row": target.register_row,
        "gateway": {
            "host": urlparse(gateway.url).netloc,
            "provider": target.provider,
            "locality": target.locality,
            "showcase": target.showcase,
            "config_version": target.config_version,
        },
        "dataset": {
            "id": data.dataset_id,
            "version": data.dataset_version,
            "sha256": data.sha256,
            "cases": len(data.cases),
            "counts": data.counts(),
            "run_cases": len(cases),
        },
        "prompt": {"id": prompt.prompt_id, "sha256": prompt.sha256},
        "params": {
            "context_k": config["run"]["context_k"],
            "temperature": config["run"]["temperature"],
            "max_tokens": config["run"]["max_tokens"],
            "reasoning_effort": config["run"].get("reasoning_effort") or None,
            "controls": controls,
        },
        "summary": summary,
        "cases": rows,
    }
    path = out_dir / f"{run_id}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    partial.unlink(missing_ok=True)
    return path
