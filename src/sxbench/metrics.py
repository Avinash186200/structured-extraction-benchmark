"""Field-level scoring against gold.

Each schema field of each document gets one outcome:

| outcome     | gold      | prediction                    | counts as |
|-------------|-----------|-------------------------------|-----------|
| `correct`   | a value   | the same value                | TP        |
| `wrong`     | a value   | a different value             | FP and FN |
| `missing`   | a value   | null or absent                | FN        |
| `spurious`  | null      | a value (invented)            | FP        |
| `both_null` | null      | null or absent                | nothing   |

A key that is not in the schema at all (an "extra key") counts as one more FP. Precision, recall and
F1 are micro-averaged: counts are summed over all fields and documents first. A document is an
exact match when no field is wrong, missing or spurious and there are no extra keys.

"Same value" uses `values_match`, normalised by default and strict on request.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .normalise import values_match
from .schemas import FIELD_KINDS

OUTCOMES = ("correct", "wrong", "missing", "spurious", "both_null")


@dataclass(frozen=True)
class FieldScores:
    outcomes: dict[str, str]
    extra_keys: tuple[str, ...]

    @property
    def tp(self) -> int:
        return sum(o == "correct" for o in self.outcomes.values())

    @property
    def fp(self) -> int:
        return sum(o in ("wrong", "spurious") for o in self.outcomes.values()) + len(self.extra_keys)

    @property
    def fn(self) -> int:
        return sum(o in ("wrong", "missing") for o in self.outcomes.values())

    @property
    def exact(self) -> bool:
        return not self.extra_keys and all(o in ("correct", "both_null") for o in self.outcomes.values())


def _present(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str | list | dict) and not value:
        return False
    return not (isinstance(value, str) and not value.strip())


def score_fields(doc_type: str, gold: dict, prediction: dict | None, *, strict: bool = False) -> FieldScores:
    kinds = FIELD_KINDS[doc_type]
    prediction = prediction or {}
    outcomes = {}
    for name, kind in kinds.items():
        g, p = gold.get(name), prediction.get(name)
        if not _present(g):
            outcomes[name] = "spurious" if _present(p) else "both_null"
        elif not _present(p):
            outcomes[name] = "missing"
        else:
            outcomes[name] = "correct" if values_match(kind, p, g, strict=strict) else "wrong"
    extras = tuple(sorted(k for k, v in prediction.items() if k not in kinds and _present(v)))
    return FieldScores(outcomes, extras)


@dataclass(frozen=True)
class PRF:
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0

    def __add__(self, other: PRF) -> PRF:
        return PRF(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn)


def prf(scores: list[FieldScores]) -> PRF:
    total = PRF(0, 0, 0)
    for s in scores:
        total = total + PRF(s.tp, s.fp, s.fn)
    return total


def field_prf(scores: list[FieldScores], field: str) -> PRF:
    """Counts for one field only. Extra keys are not attributed to any field."""
    tp = fp = fn = 0
    for s in scores:
        o = s.outcomes.get(field)
        tp += o == "correct"
        fp += o in ("wrong", "spurious")
        fn += o in ("wrong", "missing")
    return PRF(tp, fp, fn)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for k successes out of n. (0, 0) when n is 0."""
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile, q in (0, 100]. 0.0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]
