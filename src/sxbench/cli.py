"""Command line: `generate`, `run`, `report` and `demo`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .adapters.base import ModelAdapter
from .adapters.mock import MockModel
from .generator import Document, generate
from .metrics import score_fields
from .report import MOCK_NOTE, build_report, write_report
from .runner import dataset_fingerprint, read_run, run, write_run
from .schemas import SCHEMAS
from .strategies import DEFAULT_MAX_RETRIES, STRATEGY_NAMES, run_strategy
from .tokens import load_prices

DEFAULT_SEED = 7
DEFAULT_DOCS = 200
DEMO_DOC = "inv-0056"


class UsageError(Exception):
    """Something the user can fix; printed without a traceback."""


def _write_dataset(path: Path, meta: dict, docs: list[Document]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for doc in docs:
            fh.write(doc.to_json() + "\n")


def _read_dataset(path: Path) -> tuple[dict, list[Document]]:
    if not path.is_file():
        raise UsageError(f"no dataset at {path}; make one with `sxbench generate --out {path}`")
    meta: dict = {}
    docs = []
    with path.open(encoding="utf-8") as fh:
        for number, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
                if not isinstance(raw, dict):
                    raise TypeError("not a JSON object")
                if "meta" in raw:
                    meta = raw["meta"]
                    continue
                doc = Document(**raw)
                if (
                    doc.doc_type not in SCHEMAS
                    or not isinstance(doc.gold, dict)
                    or not isinstance(doc.text, str)
                ):
                    raise TypeError("unknown doc_type, or text and gold of the wrong type")
            except (json.JSONDecodeError, TypeError) as exc:
                raise UsageError(f"{path} line {number} is not a dataset record: {exc}") from exc
            docs.append(doc)
    if not docs:
        raise UsageError(f"{path} has no documents")
    return meta, docs


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be a whole number of 1 or more, not {text!r}")
    return value


def _strategies(text: str) -> list[str]:
    if text == "all":
        return list(STRATEGY_NAMES)
    names = list(dict.fromkeys(s.strip() for s in text.split(",") if s.strip()))  # once each, in order
    unknown = [s for s in names if s not in STRATEGY_NAMES]
    if unknown or not names:
        raise UsageError(
            f"unknown strategy {', '.join(unknown) or '(none)'}; choose from {', '.join(STRATEGY_NAMES)}"
        )
    return names


def _model(args: argparse.Namespace, docs: list[Document]) -> ModelAdapter:
    if args.model == "mock":
        return MockModel.for_documents(docs, seed=args.mock_seed)
    if not args.base_url or not args.model_name:
        raise UsageError("--model http needs --base-url and --model-name")
    from .adapters.http import HttpChatAdapter

    try:
        return HttpChatAdapter(
            args.base_url,
            args.model_name,
            api_key_env=None if args.no_key else args.api_key_env,
            strict_schema=args.strict_schema,
        )
    except RuntimeError as exc:
        raise UsageError(str(exc)) from exc


def cmd_generate(args: argparse.Namespace) -> int:
    docs = generate(args.n, args.seed)
    meta = {"documents": len(docs), "seed": args.seed, "dataset_sha256": dataset_fingerprint(docs)}
    _write_dataset(Path(args.out), meta, docs)
    print(
        f"wrote {len(docs)} documents to {args.out} (seed {args.seed}, sha256 {meta['dataset_sha256'][:12]})"
    )
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    if args.max_retries < 0:
        raise UsageError("--max-retries must be 0 or more")
    if args.dataset:
        meta, docs = _read_dataset(Path(args.dataset))
    else:
        docs = generate(args.n, args.seed)
        meta = {"documents": len(docs), "seed": args.seed}
    meta["dataset_sha256"] = dataset_fingerprint(docs)
    strategies = _strategies(args.strategies)
    model = _model(args, docs) if any(s != "rules" for s in strategies) else None
    outcomes = run(docs, strategies, model, max_retries=args.max_retries)
    meta.update(
        {
            "model": model.name if model else "none",
            "mock_seed": args.mock_seed if args.model == "mock" else None,
            "max_retries": args.max_retries,
            "strategies": strategies,
        }
    )
    write_run(Path(args.out), meta, outcomes)
    print(
        f"wrote {len(outcomes)} records ({len(strategies)} strategies x {len(docs)} documents) to {args.out}"
    )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    path = Path(args.run)
    if not path.is_file():
        raise UsageError(f"no run at {path}; make one with `sxbench run --out {path}`")
    try:
        tiers = load_prices(Path(args.prices) if args.prices else None)
    except (OSError, ValueError) as exc:
        raise UsageError(f"cannot read price table: {exc}") from exc
    try:
        meta, outcomes = read_run(path)
    except ValueError as exc:
        raise UsageError(str(exc)) from exc
    if not outcomes:
        raise UsageError(f"{path} has no records")
    report = build_report(meta, outcomes, tiers)
    write_report(report, Path(args.out))
    if str(meta.get("model", "")).startswith("mock"):
        print(MOCK_NOTE.replace("> ", "").replace(">", ""))
        print()
    print(report.headline)
    print(f"\nwrote {Path(args.out) / 'report.md'} and {Path(args.out) / 'results.json'}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    docs = generate(DEFAULT_DOCS, DEFAULT_SEED)
    doc = next((d for d in docs if d.doc_id == args.doc), None)
    if doc is None:
        raise UsageError(f"no document {args.doc!r}; ids look like inv-0004, shi-0005, job-0006, sup-0007")
    model = MockModel.for_documents(docs, seed=args.mock_seed)
    print(MOCK_NOTE.replace("> ", "").replace(">", ""))
    print(f"\n=== {doc.doc_id}: {doc.doc_type}, {doc.style} style ===\n{doc.text}\n")
    print(f"gold: {json.dumps(doc.gold, ensure_ascii=False)}")
    for name in STRATEGY_NAMES:
        outcome = run_strategy(name, doc, model, DEFAULT_MAX_RETRIES)
        scores = score_fields(doc.doc_type, doc.gold, outcome.prediction)
        print(f"\n--- {name} ---")
        if name != "rules":
            print(f"reply (attempt {len(outcome.attempts)}):\n{outcome.reply}")
        for i, attempt in enumerate(outcome.attempts, start=1):
            problems = ["cut off"] if attempt.truncated else []
            problems += ([attempt.parse_error] if attempt.parse_error else []) + attempt.error_categories
            print(f"attempt {i}: {', '.join(problems) if problems else 'ok'}")
        wrong = {k: v for k, v in scores.outcomes.items() if v not in ("correct", "both_null")}
        print(
            f"parsed={outcome.parsed} schema_valid={outcome.valid} "
            f"fields correct={scores.tp} exact_match={scores.exact}"
            + (f" problems={wrong}" if wrong else "")
            + (f" extra_keys={list(scores.extra_keys)}" if scores.extra_keys else "")
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sxbench", description="Benchmark strategies for LLM structured extraction (offline by default)."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("generate", help="write a seeded synthetic dataset as JSON lines")
    p.add_argument("--n", type=_positive_int, default=DEFAULT_DOCS, help="number of documents (default 200)")
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--out", default="data/dataset.jsonl")
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("run", help="run strategies over a dataset")
    p.add_argument("--dataset", help="a file from `generate`; without it, generate in memory")
    p.add_argument("--n", type=_positive_int, default=DEFAULT_DOCS)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument(
        "--strategies", default="all", help=f"'all' or a comma list of {', '.join(STRATEGY_NAMES)}"
    )
    p.add_argument("--model", choices=["mock", "http"], default="mock")
    p.add_argument("--mock-seed", type=int, default=0)
    p.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES)
    p.add_argument("--base-url", help="http model: endpoint base, e.g. http://localhost:8000/v1")
    p.add_argument("--model-name", help="http model: the model id the endpoint expects")
    p.add_argument("--api-key-env", default="SXBENCH_API_KEY", help="http model: env var holding the key")
    p.add_argument("--no-key", action="store_true", help="http model: send no key (local servers)")
    p.add_argument("--strict-schema", action="store_true", help="http model: ask for strict schema decoding")
    p.add_argument("--out", default="runs/run.jsonl")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("report", help="write report.md and results.json from a run")
    p.add_argument("--run", default="runs/run.jsonl")
    p.add_argument("--prices", help="a price table in TOML (default: the example table)")
    p.add_argument("--out", default="results")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("demo", help="show every strategy on one document")
    p.add_argument("--doc", default=DEMO_DOC, help=f"document id (default {DEMO_DOC})")
    p.add_argument("--mock-seed", type=int, default=0)
    p.set_defaults(func=cmd_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        print(f"sxbench: {exc}", file=sys.stderr)
        return 2
