"""Turn run records into results/report.md and results/results.json.

Everything here is a pure function of the run records and the price table, so the same run gives
the same report, byte for byte. CI regenerates the report and diffs it against the committed one.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .generator import DOC_TYPES, STYLES
from .metrics import OUTCOMES, field_prf, percentile, prf, score_fields, wilson
from .schemas import FIELD_KINDS
from .strategies import STRATEGY_NAMES, Outcome
from .tokens import Tier

SIGNS = ("fence", "prose", "trailing_comma", "kv_lines")
CATEGORIES = ("missing_required", "extra_field", "wrong_type", "bad_date", "bad_label", "not_an_object")

MOCK_NOTE = (
    "> **Simulated model.** These numbers come from a seeded mock that is given the right answer and\n"
    "> breaks it at rates we chose (see `src/sxbench/adapters/mock.py`). They describe the simulator\n"
    "> and the harness, not any real model. Use them to understand the metrics, then run your own model."
)


def _r(x: float, places: int = 4) -> float:
    return round(x, places)


def summarise(meta: dict, outcomes: list[Outcome], tiers: list[Tier]) -> dict:
    """All numbers in the report, as plain JSON-ready data."""
    present = [s for s in STRATEGY_NAMES if any(o.strategy == s for o in outcomes)]
    strategies = {}
    for name in present:
        rows = [o for o in outcomes if o.strategy == name]
        n = len(rows)
        norm = [score_fields(o.doc_type, o.gold, o.prediction) for o in rows]
        strict = [score_fields(o.doc_type, o.gold, o.prediction, strict=True) for o in rows]
        total, total_strict = prf(norm), prf(strict)
        exact = sum(s.exact for s in norm)
        tokens_in = [sum(a.input_tokens for a in o.attempts) for o in rows]
        tokens_out = [sum(a.output_tokens for a in o.attempts) for o in rows]
        latency = [sum(a.latency_ms for a in o.attempts) for o in rows]
        mean_in, mean_out = sum(tokens_in) / n, sum(tokens_out) / n
        first = [o.attempts[0] for o in rows]
        outcome_counts = Counter(v for s in norm for v in s.outcomes.values())
        by_style, by_type = {}, {}
        for style in STYLES:
            subset = [s for s, o in zip(norm, rows, strict=True) if o.style == style]
            by_style[style] = _r(prf(subset).f1)
        for doc_type in DOC_TYPES:
            subset = [s for s, o in zip(norm, rows, strict=True) if o.doc_type == doc_type]
            by_type[doc_type] = _r(prf(subset).f1)
        per_field = {}
        for doc_type in DOC_TYPES:
            subset = [s for s, o in zip(norm, rows, strict=True) if o.doc_type == doc_type]
            for field in FIELD_KINDS[doc_type]:
                c = field_prf(subset, field)
                per_field[f"{doc_type}.{field}"] = {"tp": c.tp, "fp": c.fp, "fn": c.fn, "f1": _r(c.f1)}
        valid_on = Counter(str(len(o.attempts)) if o.valid else "never" for o in rows)
        strategies[name] = {
            "documents": n,
            "uses_model": name != "rules",
            "parsed": sum(o.parsed for o in rows),
            "schema_valid": sum(o.valid for o in rows),
            "exact_match": exact,
            "exact_match_strict": sum(s.exact for s in strict),
            "precision": _r(total.precision),
            "recall": _r(total.recall),
            "f1": _r(total.f1),
            "f1_strict": _r(total_strict.f1),
            "counts": {"tp": total.tp, "fp": total.fp, "fn": total.fn},
            "model_calls": sum(len(o.attempts) for o in rows) if name != "rules" else 0,
            "retries": sum(len(o.attempts) - 1 for o in rows),
            "valid_on_attempt": dict(sorted(valid_on.items())),
            "tokens_in_per_doc": _r(mean_in, 1),
            "tokens_out_per_doc": _r(mean_out, 1),
            "cost_per_1k_docs": {t.name: _r(t.cost(mean_in, mean_out) * 1000) for t in tiers},
            "latency_ms_mean": _r(sum(latency) / n, 1),
            "latency_ms_p95": _r(percentile(latency, 95), 1),
            "first_reply_signs": {s: sum(s in a.signs for a in first) for s in SIGNS},
            "first_reply_truncated": sum(a.truncated for a in first),
            "first_reply_unreadable": sum(a.parse_error is not None for a in first),
            "first_reply_errors": {c: sum(c in a.error_categories for a in first) for c in CATEGORIES},
            "field_outcomes": {k: outcome_counts.get(k, 0) for k in OUTCOMES},
            "extra_keys": sum(len(s.extra_keys) for s in norm),
            "f1_by_style": by_style,
            "f1_by_doc_type": by_type,
            "per_field": per_field,
        }
    return {"meta": meta, "price_tiers": [t.__dict__ for t in tiers], "strategies": strategies}


# --- markdown ------------------------------------------------------------------------------------


def _pct(k: int, n: int) -> str:
    return f"{100 * k / n:.1f}%" if n else "-"


def _pct_ci(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{_pct(k, n)} ({100 * lo:.0f}-{100 * hi:.0f})"


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


@dataclass(frozen=True)
class Report:
    summary: dict
    headline: str
    cost: str
    first_reply: str
    field_errors: str
    repair: str
    by_style: str
    by_doc_type: str
    per_field: str

    def markdown(self) -> str:
        meta = self.summary["meta"]
        tiers = ", ".join(
            f"`{t['name']}` (${t['input_per_million']:.2f} in, "
            f"${t['output_per_million']:.2f} out per million)"
            for t in self.summary["price_tiers"]
        )
        model = str(meta.get("model", ""))
        if model.startswith("mock"):
            header = [
                MOCK_NOTE,
                "",
                f"- Dataset: {meta.get('documents')} synthetic documents, generator seed {meta.get('seed')}, "
                f"fingerprint `{str(meta.get('dataset_sha256', ''))[:12]}`",
                f"- Model: `{model}` (mock seed {meta.get('mock_seed')}), "
                f"repair retries at most {meta.get('max_retries')}",
                f"- Prices: {tiers}. The shipped example prices are made up; pass your own with `--prices`.",
                "- Reproduce: `sxbench generate --out data/dataset.jsonl && "
                "sxbench run --dataset data/dataset.jsonl --out runs/run.jsonl && "
                "sxbench report --run runs/run.jsonl --out results`",
            ]
        else:
            header = [
                f"- Dataset: {meta.get('documents')} documents, "
                f"fingerprint `{str(meta.get('dataset_sha256', ''))[:12]}`",
                f"- Model: `{model}`, real endpoint; settings as recorded in the run file. "
                f"Repair retries at most {meta.get('max_retries')}",
                f"- Prices: {tiers}. The shipped example prices are made up; pass your own with `--prices`.",
            ]
        return "\n".join(
            [
                "# Results",
                "",
                *header,
                "",
                "Rates show the 95% Wilson interval in brackets. Precision, recall and F1 are micro-averaged "
                "over fields. See docs/methodology.md.",
                "",
                "## Headline",
                "",
                self.headline,
                "",
                "## Cost against accuracy",
                "",
                self.cost,
                "",
                "## Problems in the first reply (documents affected)",
                "",
                self.first_reply,
                "",
                "## Field outcomes (normalised comparison)",
                "",
                self.field_errors,
                "",
                "## Repair loop",
                "",
                self.repair,
                "",
                "## F1 by document style",
                "",
                self.by_style,
                "",
                "## F1 by document type",
                "",
                self.by_doc_type,
                "",
                "## F1 per field",
                "",
                self.per_field,
                "",
            ]
        )

    def json(self) -> str:
        return json.dumps(self.summary, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def build_report(meta: dict, outcomes: list[Outcome], tiers: list[Tier]) -> Report:
    summary = summarise(meta, outcomes, tiers)
    st = summary["strategies"]
    names = list(st)

    headline = _table(
        [
            "Strategy",
            "Parsed",
            "Schema-valid",
            "Precision",
            "Recall",
            "F1",
            "F1, strict compare",
            "Exact match",
            "Retries per doc",
        ],
        [
            [
                f"`{name}`",
                _pct(s["parsed"], s["documents"]),
                _pct_ci(s["schema_valid"], s["documents"]),
                f"{s['precision']:.3f}",
                f"{s['recall']:.3f}",
                f"{s['f1']:.3f}",
                f"{s['f1_strict']:.3f}",
                _pct_ci(s["exact_match"], s["documents"]),
                f"{s['retries'] / s['documents']:.3f}",
            ]
            for name, s in st.items()
        ],
    )

    tier_names = [t["name"] for t in summary["price_tiers"]]
    first_tier = tier_names[0]
    cost_rows = []
    for name, s in sorted(st.items(), key=lambda kv: (kv[1]["cost_per_1k_docs"][first_tier], kv[0])):
        model = s["uses_model"]
        per_exact = (
            f"${s['cost_per_1k_docs'][first_tier] * s['documents'] / s['exact_match']:.3f}"
            if model and s["exact_match"]
            else "-"
        )
        cost_rows.append(
            [
                f"`{name}`",
                f"{s['model_calls'] / s['documents']:.3f}",
                f"{s['tokens_in_per_doc']:.0f}" if model else "-",
                f"{s['tokens_out_per_doc']:.0f}" if model else "-",
                *[f"${s['cost_per_1k_docs'][t]:.3f}" if model else "-" for t in tier_names],
                per_exact,
                f"{s['latency_ms_mean']:.0f}" if model else "-",
                f"{s['latency_ms_p95']:.0f}" if model else "-",
                f"{s['f1']:.3f}",
                _pct(s["exact_match"], s["documents"]),
            ]
        )
    cost = _table(
        [
            "Strategy",
            "Model calls per doc",
            "Tokens in per doc",
            "Tokens out per doc",
            *[f"$ per 1k docs, `{t}`" for t in tier_names],
            f"$ per 1k exact matches, `{first_tier}`",
            "Mean latency ms",
            "p95 latency ms",
            "F1",
            "Exact match",
        ],
        cost_rows,
    )

    first_reply = _table(
        [
            "Strategy",
            "Code fence",
            "Prose around",
            "Trailing comma",
            "`key: value` lines",
            "Cut off",
            "Unreadable",
            "Missing required",
            "Extra key",
            "Wrong type",
            "Bad date",
            "Bad label",
        ],
        [
            [
                f"`{name}`",
                *[str(s["first_reply_signs"][k]) for k in SIGNS],
                str(s["first_reply_truncated"]),
                str(s["first_reply_unreadable"]),
                *[str(s["first_reply_errors"][k]) for k in CATEGORIES[:5]],
            ]
            for name, s in st.items()
        ],
    )

    field_errors = _table(
        ["Strategy", "Correct", "Wrong value", "Missing", "Invented", "Extra keys"],
        [
            [
                f"`{name}`",
                *[str(s["field_outcomes"][k]) for k in ("correct", "wrong", "missing", "spurious")],
                str(s["extra_keys"]),
            ]
            for name, s in st.items()
        ],
    )

    repair_rows = []
    for name, s in st.items():
        if not s["uses_model"]:
            continue
        counts = s["valid_on_attempt"]
        attempts = sorted((k for k in counts if k != "never"), key=int)
        cells = ", ".join(f"attempt {k}: {counts[k]}" for k in attempts)
        repair_rows.append([f"`{name}`", cells or "-", str(counts.get("never", 0)), str(s["retries"])])
    repair = _table(["Strategy", "Valid on", "Never valid", "Retries in total"], repair_rows)

    by_style = _table(
        ["Strategy", *STYLES],
        [[f"`{n}`", *[f"{st[n]['f1_by_style'][x]:.3f}" for x in STYLES]] for n in names],
    )
    by_doc_type = _table(
        ["Strategy", *DOC_TYPES],
        [[f"`{n}`", *[f"{st[n]['f1_by_doc_type'][x]:.3f}" for x in DOC_TYPES]] for n in names],
    )
    fields = [f"{t}.{f}" for t in DOC_TYPES for f in FIELD_KINDS[t]]
    per_field = _table(
        ["Field", *[f"`{n}`" for n in names]],
        [[f"`{f}`", *[f"{st[n]['per_field'][f]['f1']:.3f}" for n in names]] for f in fields],
    )
    return Report(
        summary, headline, cost, first_reply, field_errors, repair, by_style, by_doc_type, per_field
    )


def write_report(report: Report, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.md").write_text(report.markdown(), encoding="utf-8", newline="\n")
    (out_dir / "results.json").write_text(report.json(), encoding="utf-8", newline="\n")
