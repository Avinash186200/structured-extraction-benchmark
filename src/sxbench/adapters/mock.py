"""A deterministic simulator of an LLM doing extraction. It is not a model.

The mock is handed the answer key. For each document it starts from the gold answer and then breaks
it, on purpose, at seeded rates that depend on the response format asked for. So it knows the right
answer every time, and all of its mistakes come from the fault table below. That makes it useful for
one thing: checking that the harness, the parsers, the validator, the repair loop and the metrics
behave as they should, on known failure modes, at known rates. The numbers it produces describe this
simulator and this harness. They say nothing about how often any real model makes these mistakes.

Why the rates differ by format (our assumptions, written down so they can be argued with):

- `text` (free reply): nothing forces JSON, so the reply may be wrapped in prose or code fences,
  have a trailing comma, or come as `key: value` lines; formats of dates and money drift most.
- `json` (JSON mode): syntax is guaranteed, as JSON modes promise, but the model does not know the
  types, so dates, money, labels and lists still drift.
- `json_schema` (schema given): the model sees types and allowed values, so drift is rare but not
  zero. We model a provider that is *given* the schema without enforcing it during decoding. A
  provider with strict constrained decoding would bring type and missing-field faults to about zero.
- Every format: the same rates of truncation, misreading a value (taking the order date for the
  invoice date) and inventing a value that is not in the document. A better format does not make a
  model read better, and the repair loop cannot see these, because the reply is still valid.

On a repair attempt the mock fixes each fault whose field (or, for syntax, the words "valid JSON")
the feedback names, with probability `fix_rate`. A fault the feedback does not name is not fixed.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import random
import re
from dataclasses import dataclass

from ..prompts import document_from_prompt
from ..schemas import FIELD_KINDS, SCHEMAS
from ..tokens import count_tokens
from .base import Reply, Request

# Probability, per document and attempt 0, that each fault happens once.
FAULT_RATES: dict[str, dict[str, float]] = {
    "text": {
        "kv_lines": 0.25,
        "prose": 0.50,
        "fence": 0.45,
        "trailing_comma": 0.12,
        "single_quotes": 0.05,
        "money_string": 0.40,
        "date_format": 0.40,
        "label_drift": 0.30,
        "list_as_string": 0.30,
        "missing_field": 0.12,
        "extra_field": 0.25,
        "truncate": 0.03,
        "misread": 0.08,
        "invented": 0.05,
    },
    "json": {
        "money_string": 0.30,
        "date_format": 0.35,
        "label_drift": 0.25,
        "list_as_string": 0.20,
        "missing_field": 0.10,
        "extra_field": 0.20,
        "truncate": 0.03,
        "misread": 0.08,
        "invented": 0.05,
    },
    "json_schema": {
        "money_string": 0.05,
        "date_format": 0.05,
        "label_drift": 0.04,
        "list_as_string": 0.03,
        "missing_field": 0.04,
        "extra_field": 0.03,
        "truncate": 0.03,
        "misread": 0.08,
        "invented": 0.05,
    },
}
FAULT_ORDER = (
    "kv_lines",
    "prose",
    "fence",
    "trailing_comma",
    "single_quotes",
    "money_string",
    "date_format",
    "label_drift",
    "list_as_string",
    "missing_field",
    "extra_field",
    "truncate",
    "misread",
    "invented",
)
SYNTAX_FAULTS = {"kv_lines", "prose", "fence", "trailing_comma", "single_quotes", "truncate"}
CONTENT_FAULTS = {"misread", "invented"}  # still valid, so no validator can flag them

# Keys a model adds that the schema does not have, with the kind of value it puts there.
_EXTRA_KEYS = {
    "invoice": {"vendor_address": "see letterhead", "payment_terms": "Net 30"},
    "shipping_notice": {"service_level": "standard", "signature_required": "no"},
    "job_post": {"benefits": "health cover", "seniority": "mid-level"},
    "support_ticket": {"sentiment": "negative", "contact_name": "not stated"},
}
_SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}
_US_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def rates_table() -> str:
    """FAULT_RATES as a markdown table, for docs/methodology.md (a test keeps the two in step)."""
    modes = list(FAULT_RATES)
    lines = ["| Fault | " + " | ".join(f"`{m}`" for m in modes) + " |", "| --- |" + " --- |" * len(modes)]
    for name in FAULT_ORDER:
        cells = [f"{FAULT_RATES[m].get(name, 0.0):.2f}" for m in modes]
        lines.append(f"| `{name}` | " + " | ".join(cells) + " |")
    return "\n".join(lines)


@dataclass(frozen=True)
class Fault:
    name: str
    field: str | None = None
    choice: float = 0.0  # a seeded number in [0, 1) that picks the variant


def _rng(*parts: object) -> random.Random:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _fields_of_kind(doc_type: str, kinds: set[str]) -> list[str]:
    return [f for f, k in FIELD_KINDS[doc_type].items() if k in kinds]


def _enum_options(doc_type: str, field: str) -> list[str]:
    schema = SCHEMAS[doc_type].model_json_schema()
    prop = schema["properties"][field]
    if "$ref" in prop:
        return schema["$defs"][prop["$ref"].split("/")[-1]]["enum"]
    for option in prop.get("anyOf", [prop]):
        if "enum" in option:
            return option["enum"]
        if "$ref" in option:
            return schema["$defs"][option["$ref"].split("/")[-1]]["enum"]
    return []


class MockModel:
    """Seeded fault injector over an answer key. Same inputs, same reply, every time."""

    def __init__(
        self,
        answer_key: dict[str, tuple[str, dict]],
        *,
        seed: int = 0,
        rates: dict[str, dict[str, float]] | None = None,
        fix_rate: float = 0.8,
        name: str = "mock",
    ) -> None:
        self.answer_key = answer_key  # document text -> (doc_type, gold)
        self.seed = seed
        self.rates = rates if rates is not None else FAULT_RATES
        self.fix_rate = fix_rate
        self.name = name

    @classmethod
    def for_documents(cls, docs, **kwargs) -> MockModel:
        return cls({d.text: (d.doc_type, d.gold) for d in docs}, **kwargs)

    # --- choosing faults -------------------------------------------------------------------------

    def _candidates(self, fault: str, doc_type: str, gold: dict) -> list[str | None]:
        fields = list(FIELD_KINDS[doc_type])  # schema order: independent of how gold was stored
        present = [f for f in fields if gold.get(f) is not None]
        if fault == "money_string":
            return [f for f in _fields_of_kind(doc_type, {"money", "number"}) if gold[f] is not None]
        if fault == "date_format":
            return [f for f in _fields_of_kind(doc_type, {"date"}) if gold[f] is not None]
        if fault == "label_drift":
            return [f for f in _fields_of_kind(doc_type, {"enum", "code"}) if gold[f] is not None]
        if fault == "list_as_string":
            return [f for f in _fields_of_kind(doc_type, {"list"}) if gold[f]]
        if fault in ("missing_field", "misread"):
            return present
        if fault == "invented":
            return [f for f in fields if gold.get(f) is None]
        if fault == "extra_field":
            return list(_EXTRA_KEYS[doc_type])
        return [None]

    def draft_faults(self, mode: str, doc_type: str, gold: dict, text: str) -> list[Fault]:
        rng = _rng(self.seed, mode, hashlib.sha256(text.encode("utf-8")).hexdigest(), 0)
        rates = self.rates[mode]
        faults = []
        for name in FAULT_ORDER:
            roll = rng.random()
            choice = rng.random()
            pick = rng.random()
            if roll >= rates.get(name, 0.0):
                continue
            candidates = self._candidates(name, doc_type, gold)
            if not candidates:
                continue
            faults.append(Fault(name, candidates[int(pick * len(candidates))], choice))
        return faults

    def faults_for_attempt(
        self, mode: str, doc_type: str, gold: dict, text: str, feedback: list[str]
    ) -> list[Fault]:
        """Faults in attempt `len(feedback)`: the draft, then one round of fixes per feedback message."""
        faults = self.draft_faults(mode, doc_type, gold, text)
        doc_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        for attempt, message in enumerate(feedback, start=1):
            rng = _rng(self.seed, mode, doc_hash, attempt)
            kept = []
            for fault in faults:
                roll = rng.random()
                if fault.name == "truncate":
                    continue  # a new reply is a new chance to be cut off; rolled again below
                if fault.name in SYNTAX_FAULTS:
                    named = "valid JSON" in message
                else:
                    named = re.search(rf"\b{re.escape(str(fault.field))}\b", message) is not None
                if named and fault.name not in CONTENT_FAULTS and roll < self.fix_rate:
                    continue
                kept.append(fault)
            if rng.random() < self.rates[mode].get("truncate", 0.0):
                kept.append(Fault("truncate", None, rng.random()))
            faults = kept
        return faults

    # --- applying faults -------------------------------------------------------------------------

    @staticmethod
    def _apply_value_fault(fault: Fault, doc_type: str, answer: dict, gold: dict) -> None:
        f, c = fault.field, fault.choice
        kind = FIELD_KINDS[doc_type].get(f or "", "")
        if fault.name == "money_string":
            value = float(gold[f])
            currency = gold.get("currency") or "USD"
            text = f"{value:,.2f}"
            answer[f] = f"{_SYMBOLS[currency]}{text}" if c < 0.5 else text
        elif fault.name == "date_format":
            d = dt.date.fromisoformat(gold[f])
            if c < 0.4:
                answer[f] = f"{_US_MONTHS[d.month - 1]} {d.day}, {d.year}"
            elif c < 0.7:
                answer[f] = f"{d.month:02d}/{d.day:02d}/{d.year}"  # US order: ambiguous when day <= 12
            else:
                answer[f] = f"{d.day:02d}/{d.month:02d}/{d.year}"
        elif fault.name == "label_drift":
            value = str(gold[f])
            if kind == "code":
                answer[f] = _SYMBOLS.get(value, value.lower())
            else:
                answer[f] = value.replace("-", " ").title() if c < 0.5 else value.upper()
        elif fault.name == "list_as_string":
            answer[f] = ", ".join(gold[f])
        elif fault.name == "missing_field":
            answer.pop(f, None)
        elif fault.name == "extra_field":
            answer[f] = _EXTRA_KEYS[doc_type][f]
        elif fault.name == "misread":
            answer[f] = MockModel._misread(doc_type, f, gold, c)
        elif fault.name == "invented":
            answer[f] = MockModel._invent(kind, c)

    @staticmethod
    def _misread(doc_type: str, field: str, gold: dict, c: float) -> object:
        value, kind = gold[field], FIELD_KINDS[doc_type][field]
        if kind == "money":
            if field == "total" and gold.get("subtotal") not in (None, value):
                return gold["subtotal"]  # took the net amount for the total
            return round(value * 10, 2)
        if kind == "number":
            return round(value * 2.20462, 1)  # pounds where kilograms were asked for
        if kind == "int":
            return value + 1
        if kind == "date":
            return (dt.date.fromisoformat(value) - dt.timedelta(days=1 + int(c * 5))).isoformat()
        if kind == "bool":
            return not value
        if kind == "list":
            return value[:-1] if len(value) > 1 else value + ["Excel"]
        if kind == "enum":
            options = [o for o in _enum_options(doc_type, field) if o != value]
            return options[int(c * len(options))]
        if kind == "code":
            return "USD" if value != "USD" else "EUR"
        if kind == "id":
            return value[:-1] + str((int(value[-1]) + 1) % 10) if value[-1].isdigit() else value + "1"
        words = str(value).split()
        return words[0] if len(words) > 1 else str(value)[:-1]

    @staticmethod
    def _invent(kind: str, c: float) -> object:
        if kind == "date":
            return (dt.date(2026, 1, 1) + dt.timedelta(days=int(c * 300))).isoformat()
        if kind in ("money", "number"):
            return round(100 + c * 5000, 2)
        if kind == "code":
            return "USD"
        if kind == "id":
            return f"PO-{int(c * 900000) + 100000}"
        return "not stated"

    @staticmethod
    def _render(answer: dict, faults: set[str], choice: float) -> str:
        if "kv_lines" in faults:

            def show(v: object) -> str:
                if v is None:
                    return "null"
                if isinstance(v, list):
                    return ", ".join(str(x) for x in v)
                return str(v)

            text = "\n".join(f"{k}: {show(v)}" for k, v in answer.items())
        else:
            text = json.dumps(answer, ensure_ascii=False, indent=2 if choice < 0.5 else None)
            if "trailing_comma" in faults:
                text = text.rstrip()[:-1].rstrip() + ",\n}"
            if "single_quotes" in faults:
                text = text.replace('"', "'")
            if "fence" in faults:
                text = f"```json\n{text}\n```"
        if "prose" in faults:
            text = f"Here are the fields I found:\n\n{text}\n\nLet me know if anything is unclear."
        return text

    # --- the adapter method ----------------------------------------------------------------------

    def complete(self, request: Request) -> Reply:
        user_turns = [m.content for m in request.messages if m.role == "user"]
        document = document_from_prompt(user_turns[0]) if user_turns else None
        if document is None or document not in self.answer_key:
            raise KeyError("the mock only answers prompts built by this package, for documents it was given")
        doc_type, gold = self.answer_key[document]
        mode = request.response_format
        faults = self.faults_for_attempt(mode, doc_type, gold, document, user_turns[1:])

        # Schema order, not the gold dict's order, so a dataset read back from disk gives the same replies.
        answer = {name: copy.deepcopy(gold.get(name)) for name in FIELD_KINDS[doc_type]}
        for fault in faults:
            if fault.name not in SYNTAX_FAULTS:
                self._apply_value_fault(fault, doc_type, answer, gold)
        names = {f.name for f in faults}
        style = _rng(self.seed, mode, document, "style", len(user_turns)).random()
        text = self._render(answer, names, style)

        truncated = "truncate" in names
        if truncated:
            cut = next(f for f in faults if f.name == "truncate").choice
            text = text[: max(1, int(len(text) * (0.4 + 0.5 * cut)))]

        input_tokens = sum(count_tokens(m.content) for m in request.messages)
        if request.schema is not None:
            input_tokens += count_tokens(json.dumps(request.schema))  # the schema is sent and billed too
        output_tokens = count_tokens(text)
        jitter = _rng(self.seed, "latency", document, mode, len(user_turns)).random()
        latency = round(250 + 0.4 * input_tokens + 18 * output_tokens + 120 * jitter, 1)
        return Reply(text, input_tokens, output_tokens, latency, truncated, {"faults": sorted(names)})
