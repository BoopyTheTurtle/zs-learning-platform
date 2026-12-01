"""Command line: validate, export, run, retrieval, search, production, report, review sheets."""

import argparse
import sys
from pathlib import Path

from zs_eval import dataset
from zs_eval.guard import Refused

ROOT = Path(__file__).resolve().parent.parent


def _validate(_: argparse.Namespace) -> int:
    data = dataset.load()
    errors = dataset.validate(data)
    for error in errors:
        print("  FAIL ", error)
    counts = ", ".join(f"{k} {v}" for k, v in data.counts().items())
    print(f"{len(data.cases)} cases ({counts}); {len(data.sections)} passages")
    print("dataset invalid" if errors else "dataset ok")
    return 1 if errors else 0


def _export(args: argparse.Namespace) -> int:
    for path in dataset.export(dataset.load(), Path(args.out)):
        print(path)
    return 0


def _run(args: argparse.Namespace) -> int:
    from zs_eval import run as runner

    data = dataset.load()
    errors = dataset.validate(data)
    if errors:
        print("dataset invalid:", *errors, sep="\n  ")
        return 1
    config = runner.load_config()
    if args.reasoning_effort:
        config["run"]["reasoning_effort"] = args.reasoning_effort
    if args.context_k:
        config["run"]["context_k"] = args.context_k
    try:
        path = runner.run(
            data,
            config,
            runner.make_gateway(config),
            override=args.model,
            label=args.label,
            only=set(args.only) if args.only else None,
            limit=args.limit,
            workers=args.workers,
            controls=args.controls,
            resume=Path(args.resume) if args.resume else None,
        )
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    print(path)
    return 0


def _rescore(args: argparse.Namespace) -> int:
    from zs_eval import run as runner

    data = dataset.load()
    config = runner.load_config()
    for path in args.results:
        print(runner.rescore(Path(path), data, config))
    return 0


def _retrieval(args: argparse.Namespace) -> int:
    from zs_eval import retrieval
    from zs_eval import run as runner

    config = runner.load_config()
    try:
        path = retrieval.run(dataset.load(), runner.make_gateway(config), override=args.model)
    except Refused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 2
    print(path)
    return 0


def _search(args: argparse.Namespace) -> int:
    from zs_eval import run as runner
    from zs_eval import search

    try:
        queries = search.load([Path(p) for p in args.queries] if args.queries else None)
    except search.QueryFileError as error:
        print("query file invalid:", error, file=sys.stderr)
        return 1
    if args.only_reviewed:
        queries = [q for q in queries if q.status == "reviewed"]
    if not 3 <= args.top_k <= 20:
        print("--top-k must be 3 to 20: hit@3 needs three results, the contract allows 20")
        return 1
    drafts = sum(q.status != "reviewed" for q in queries)
    print(f"{len(queries)} queries ({drafts} draft, unreviewed)")
    if args.check:
        return 0
    if not queries:
        print("nothing to run; add queries or drop --only-reviewed", file=sys.stderr)
        return 1
    config = runner.load_config()
    client = search.make_client(config)
    outcomes = search.run(queries, client, args.top_k)
    sys.stdout.write(search.format_report(outcomes, args.top_k))
    if not args.no_save:
        print(search.save(outcomes, client.url, args.top_k))
    return 2 if any(o.error for o in outcomes) else 0


def _production(args: argparse.Namespace) -> int:
    import os

    from zs_eval import production
    from zs_eval import run as runner

    try:
        corpora = [
            production.load_corpus(Path(p), require_files=not args.check)
            for p in args.corpus or [production.DEFAULT_CORPUS]
        ]
    except production.CorpusError as error:
        print("corpus invalid:", error, file=sys.stderr)
        return 1
    if not 3 <= args.top_k <= 20:
        print("--top-k must be 3 to 20: hit@3 needs three results, the contract allows 20")
        return 1
    for corpus in corpora:
        print(f"{corpus.id}: {len(corpus.documents)} documents, {len(corpus.questions)} questions")
    changed = [problem for corpus in corpora for problem in production.verify_files(corpus)]
    if changed:
        print("files differ from the manifest:", *changed, sep="\n  ", file=sys.stderr)
        return 1
    if args.check:
        return 0
    p = runner.load_config()["production"]
    token = os.environ.get(p["token_env"])
    stack = production.Stack(
        url=os.environ.get(p["url_env"], production.DEFAULT_URL),
        token=token,
        secret=None if token else runner.find_secret(p["secret_env"]),
        clearance=os.environ.get(p["clearance_env"], "internal"),
        sub=p.get("sub", "eval-harness"),
        roles=tuple(p.get("roles", ["instructor"])),
        timeout_s=p.get("timeout_s", 120),
    )
    code = 0
    for corpus in corpora:
        result = production.run(corpus, stack, args.top_k, keep=args.keep)
        path = Path(args.baseline) if args.baseline else production.baseline_path(corpus)
        problems = None
        if args.write_baseline:
            print(production.write_baseline(result, path))
        elif path.is_file():
            problems = production.compare(result.metrics, production.read_baseline(path))
        sys.stdout.write(production.format_report(result, problems))
        if not args.no_save:
            print(production.save(result, stack.url, args.top_k))
        if problems:
            code = max(code, 1)
        if result.metrics["errors"]:
            code = 2
    return code


def _fetch(args: argparse.Namespace) -> int:
    from zs_eval import fetch, production

    try:
        corpus = production.load_corpus(Path(args.corpus), require_files=False)
        fetched = fetch.fetch(corpus, Path(args.dest), only=set(args.only or []) or None)
    except (production.CorpusError, fetch.FetchRefused) as error:
        print("fetch refused:", error, file=sys.stderr)
        return 1
    for item in fetched:
        note = "matches the manifest" if item.checked else "record in the manifest"
        print(f"{item.doc_id}: {item.bytes} bytes, sha256 {item.sha256} ({note})")
    return 0


def _report(args: argparse.Namespace) -> int:
    from zs_eval import report

    text = report.build([Path(p) for p in args.results], [Path(p) for p in args.retrieval or []])
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
        print(args.out)
    else:
        sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


def _review_sheet(args: argparse.Namespace) -> int:
    from zs_eval import review

    for path in review.sheet(
        [Path(p) for p in args.results], Path(args.out), args.per_model, args.seed
    ):
        print(path)
    return 0


def _review_import(args: argparse.Namespace) -> int:
    from zs_eval import review

    print(review.import_ratings(Path(args.ratings), Path(args.key), Path(args.out)))
    return 0


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="zs_eval", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate", help="check the dataset files").set_defaults(func=_validate)

    p = sub.add_parser("export", help="write cases.jsonl, corpus.jsonl and corpus/*.md")
    p.add_argument("--out", default=str(ROOT / "data" / "export"))
    p.set_defaults(func=_export)

    p = sub.add_parser("run", help="score the model the gateway serves")
    p.add_argument("--label", help="name for the run; defaults to the model id")
    p.add_argument("--model", help="send this model id per request (must be in eval/models.yaml)")
    p.add_argument("--only", nargs="+", help="classes or case ids to run")
    p.add_argument("--limit", type=int, help="run only the first N cases")
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--controls", action="store_true", help="also run poisoned cases on clean text")
    p.add_argument("--resume", help="a results/<run>.partial.jsonl file to continue")
    p.add_argument("--reasoning-effort", choices=["none", "low", "medium", "high"])
    p.add_argument("--context-k", type=int, help="passages per question")
    p.set_defaults(func=_run)

    p = sub.add_parser("rescore", help="recompute scores of stored results; no model call")
    p.add_argument("results", nargs="+")
    p.set_defaults(func=_rescore)

    p = sub.add_parser("retrieval", help="hit@k of the gateway's embedding model on the corpus")
    p.add_argument("--model", help="embedding model id to send per request")
    p.set_defaults(func=_retrieval)

    p = sub.add_parser("search", help="hit@1 and hit@3 of POST /v1/search on the real queries")
    p.add_argument("--queries", nargs="+", help="query files; default data/search_queries*.yaml")
    p.add_argument("--only-reviewed", action="store_true", help="skip draft, unreviewed queries")
    p.add_argument("--top-k", type=int, default=5, help="results to request (3 to 20)")
    p.add_argument("--check", action="store_true", help="validate the query files; no request")
    p.add_argument("--no-save", action="store_true", help="do not write results/<run>-search.json")
    p.set_defaults(func=_search)

    p = sub.add_parser(
        "production", help="measure the production upload, search, and answer routes"
    )
    p.add_argument(
        "--corpus", nargs="+", help="corpus directories; default data/production/synthetic"
    )
    p.add_argument("--baseline", help="baseline file; default baselines/production-<corpus>.json")
    p.add_argument("--write-baseline", action="store_true", help="store this run as the baseline")
    p.add_argument("--keep", action="store_true", help="leave the uploaded documents published")
    p.add_argument("--top-k", type=int, default=5, help="results to request (3 to 20)")
    p.add_argument("--check", action="store_true", help="validate the corpora; no request")
    p.add_argument("--no-save", action="store_true", help="do not write results/<run>-production")
    p.set_defaults(func=_production)

    p = sub.add_parser(
        "fetch", help="download a public corpus's documents, on demand; never in closed mode"
    )
    p.add_argument("--corpus", required=True, help="corpus directory with a manifest.yaml")
    p.add_argument("--dest", required=True, help="directory outside the repository for the files")
    p.add_argument("--only", nargs="*", help="document ids to fetch; default all")
    p.set_defaults(func=_fetch)

    p = sub.add_parser("report", help="build a Markdown report from results files")
    p.add_argument("results", nargs="+")
    p.add_argument("--retrieval", nargs="*")
    p.add_argument("--out")
    p.set_defaults(func=_report)

    p = sub.add_parser("review-sheet", help="write the blind human-review sheet")
    p.add_argument("results", nargs="+")
    p.add_argument("--out", default=str(ROOT / "results" / "review"))
    p.add_argument("--per-model", type=int, default=12)
    p.add_argument("--seed", type=int, default=1)
    p.set_defaults(func=_review_sheet)

    p = sub.add_parser("review-import", help="fold filled-in ratings back into a summary")
    p.add_argument("ratings")
    p.add_argument("key")
    p.add_argument("--out", default=str(ROOT / "results" / "review" / "human-ratings.json"))
    p.set_defaults(func=_review_import)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
