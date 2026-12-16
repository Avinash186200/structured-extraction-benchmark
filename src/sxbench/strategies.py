"""The five extraction strategies.

| name            | asks the model for                | reads the reply with | on failure                 |
|-----------------|-----------------------------------|----------------------|----------------------------|
| `rules`         | nothing (no model)                | regular expressions  | -                          |
| `free_text`     | the values, in any form           | `scrape`             | -                          |
| `json_mode`     | a JSON object (format guaranteed) | `parse_strict`       | -                          |
| `schema`        | JSON matching a JSON Schema       | `parse_strict`       | -                          |
| `schema_repair` | JSON matching a JSON Schema       | `parse_strict`       | send errors back, retry    |

Every strategy validates its final dict with the Pydantic model, so "schema-valid" means the same
thing for all of them.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from . import prompts, rules
from .adapters.base import Message, ModelAdapter, Reply, Request
from .generator import Document
from .parsing import ParseResult, parse_strict, scrape
from .schemas import FIELD_KINDS, json_schema, validate

STRATEGY_NAMES = ("rules", "free_text", "json_mode", "schema", "schema_repair")
DEFAULT_MAX_RETRIES = 2


def error_category(error: dict) -> str:
    """Group a Pydantic error into the categories the report counts."""
    error_type = error["type"]
    if error_type == "missing" or (error.get("null") and error_type.endswith("_type")):
        return "missing_required"
    if error_type == "extra_forbidden":
        return "extra_field"
    if error_type.startswith("date"):
        return "bad_date"
    if error_type in ("literal_error", "enum"):
        return "bad_label"
    if error_type in ("model_type", "dict_type"):
        return "not_an_object"
    return "wrong_type"


@dataclass
class Attempt:
    input_tokens: int
    output_tokens: int
    latency_ms: float
    truncated: bool
    parse_error: str | None
    signs: list[str]
    error_categories: list[str]


@dataclass
class Outcome:
    doc_id: str
    doc_type: str
    style: str
    strategy: str
    model: str
    prediction: dict | None
    parsed: bool
    valid: bool
    error_categories: list[str]
    attempts: list[Attempt] = field(default_factory=list)
    reply: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> Outcome:
        attempts = [Attempt(**a) for a in raw.get("attempts", [])]
        return cls(**{**raw, "attempts": attempts})


def _check(doc_type: str, parsed: ParseResult) -> tuple[list[dict], list[str]]:
    if not parsed.ok:
        return [], []
    errors = validate(doc_type, parsed.value)
    return errors, sorted({error_category(e) for e in errors})


def _attempt(reply: Reply, parsed: ParseResult, categories: list[str]) -> Attempt:
    return Attempt(
        reply.input_tokens,
        reply.output_tokens,
        reply.latency_ms,
        reply.truncated,
        parsed.error,
        list(parsed.signs),
        categories,
    )


def _outcome(doc: Document, strategy: str, model: str, parsed: ParseResult, categories, attempts, reply):
    return Outcome(
        doc.doc_id,
        doc.doc_type,
        doc.style,
        strategy,
        model,
        parsed.value,
        parsed.ok,
        parsed.ok and not categories,
        categories,
        attempts,
        reply,
    )


def run_rules(doc: Document) -> Outcome:
    value = rules.extract(doc.doc_type, doc.text)
    parsed = ParseResult(value)
    _, categories = _check(doc.doc_type, parsed)
    attempt = Attempt(0, 0, 0.0, False, None, [], categories)
    return _outcome(doc, "rules", "none", parsed, categories, [attempt], "")


def _single(doc: Document, model: ModelAdapter, strategy: str) -> Outcome:
    if strategy == "free_text":
        request = Request(
            (
                Message("system", prompts.SYSTEM),
                Message("user", prompts.free_text_prompt(doc.doc_type, doc.text)),
            ),
            "text",
        )
    elif strategy == "json_mode":
        request = Request(
            (
                Message("system", prompts.SYSTEM),
                Message("user", prompts.json_mode_prompt(doc.doc_type, doc.text)),
            ),
            "json",
        )
    else:
        request = Request(
            (
                Message("system", prompts.SYSTEM),
                Message("user", prompts.schema_prompt(doc.doc_type, doc.text)),
            ),
            "json_schema",
            json_schema(doc.doc_type),
            doc.doc_type,
        )
    reply = model.complete(request)
    if strategy == "free_text":
        parsed = scrape(reply.text, list(FIELD_KINDS[doc.doc_type]))
    else:
        parsed = parse_strict(reply.text)
    _, categories = _check(doc.doc_type, parsed)
    return _outcome(
        doc, strategy, model.name, parsed, categories, [_attempt(reply, parsed, categories)], reply.text
    )


def problems_for(parsed: ParseResult, errors: list[dict], truncated: bool) -> list[str]:
    """The feedback a repair turn sends: what was wrong, in words a model can act on."""
    if not parsed.ok:
        cut = " The reply was cut off before the end." if truncated else ""
        return [f"The reply is not a valid JSON object: {parsed.error}.{cut}"]
    return [f"{e['loc']}: {e['msg']}" if e["loc"] else e["msg"] for e in errors]


def run_schema_repair(doc: Document, model: ModelAdapter, max_retries: int = DEFAULT_MAX_RETRIES) -> Outcome:
    """Schema-constrained request, then up to `max_retries` repair turns. The last reply is final."""
    if max_retries < 0:
        raise ValueError("max_retries must be 0 or more")
    messages = [
        Message("system", prompts.SYSTEM),
        Message("user", prompts.schema_prompt(doc.doc_type, doc.text)),
    ]
    schema = json_schema(doc.doc_type)
    attempts: list[Attempt] = []
    while True:
        reply = model.complete(Request(tuple(messages), "json_schema", schema, doc.doc_type))
        parsed = parse_strict(reply.text)
        errors, categories = _check(doc.doc_type, parsed)
        attempts.append(_attempt(reply, parsed, categories))
        if (parsed.ok and not errors) or len(attempts) > max_retries:
            return _outcome(doc, "schema_repair", model.name, parsed, categories, attempts, reply.text)
        messages += [
            Message("assistant", reply.text),
            Message("user", prompts.repair_prompt(problems_for(parsed, errors, reply.truncated))),
        ]


def run_strategy(
    strategy: str, doc: Document, model: ModelAdapter | None, max_retries: int = DEFAULT_MAX_RETRIES
) -> Outcome:
    if strategy == "rules":
        return run_rules(doc)
    if strategy not in STRATEGY_NAMES:
        raise ValueError(f"unknown strategy {strategy!r}; choose from {', '.join(STRATEGY_NAMES)}")
    if model is None:
        raise ValueError(f"strategy {strategy!r} needs a model")
    if strategy == "schema_repair":
        return run_schema_repair(doc, model, max_retries)
    return _single(doc, model, strategy)
