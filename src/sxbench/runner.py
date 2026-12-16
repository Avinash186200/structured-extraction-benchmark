"""Run strategies over a dataset and keep one record per document and strategy."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from .adapters.base import ModelAdapter
from .generator import Document
from .strategies import DEFAULT_MAX_RETRIES, Outcome, run_strategy


def dataset_fingerprint(docs: Iterable[Document]) -> str:
    """sha256 over the documents in order. Equal fingerprints mean equal datasets."""
    h = hashlib.sha256()
    for doc in docs:
        h.update(doc.to_json().encode("utf-8") + b"\n")
    return h.hexdigest()


def run(
    docs: list[Document],
    strategies: Iterable[str],
    model: ModelAdapter | None,
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
) -> list[Outcome]:
    return [run_strategy(s, doc, model, max_retries) for s in strategies for doc in docs]


def write_run(path: Path, meta: dict, outcomes: list[Outcome]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"meta": meta}, sort_keys=True) + "\n")
        for outcome in outcomes:
            fh.write(json.dumps(outcome.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")


def read_run(path: Path) -> tuple[dict, list[Outcome]]:
    meta: dict = {}
    outcomes = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            raw = json.loads(line)
            if "meta" in raw:
                meta = raw["meta"]
            else:
                outcomes.append(Outcome.from_dict(raw))
    return meta, outcomes
