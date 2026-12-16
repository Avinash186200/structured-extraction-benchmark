import json

import pytest

from sxbench.adapters.base import Reply, Request
from sxbench.generator import generate
from sxbench.parsing import ParseResult
from sxbench.strategies import (
    STRATEGY_NAMES,
    error_category,
    problems_for,
    run_schema_repair,
    run_strategy,
)


class Scripted:
    """Returns the given replies in order and records every request."""

    name = "scripted"

    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.requests: list[Request] = []

    def complete(self, request: Request) -> Reply:
        self.requests.append(request)
        text = self.replies[min(len(self.requests) - 1, len(self.replies) - 1)]
        return Reply(text, 10, 5, 1.0)


@pytest.fixture(scope="module")
def doc():
    return next(d for d in generate(8, 7) if d.doc_type == "invoice")


def test_repair_stops_at_max_retries(doc):
    model = Scripted("not json")
    out = run_schema_repair(doc, model, max_retries=2)
    assert len(model.requests) == 3
    assert len(out.attempts) == 3
    assert not out.parsed and not out.valid


@pytest.mark.parametrize("retries", [0, 1, 4])
def test_repair_call_count_is_one_plus_retries(doc, retries):
    model = Scripted("{}")
    run_schema_repair(doc, model, max_retries=retries)
    assert len(model.requests) == 1 + retries


def test_repair_stops_as_soon_as_valid(doc):
    model = Scripted("{}", json.dumps(doc.gold), "never sent")
    out = run_schema_repair(doc, model, max_retries=5)
    assert len(model.requests) == 2
    assert out.valid and out.prediction == doc.gold


def test_repair_sends_the_errors_back(doc):
    bad = dict(doc.gold, invoice_date="Mar 4, 2026", payment_terms="Net 30")
    model = Scripted(json.dumps(bad), json.dumps(doc.gold))
    run_schema_repair(doc, model, max_retries=2)
    second = model.requests[1]
    assert [m.role for m in second.messages] == ["system", "user", "assistant", "user"]
    assert second.messages[2].content == json.dumps(bad)
    feedback = second.messages[3].content
    assert "invoice_date" in feedback and "payment_terms" in feedback


def test_repair_feedback_for_unreadable_reply_says_json(doc):
    model = Scripted('{"invoice_number": "INV', json.dumps(doc.gold))
    run_schema_repair(doc, model, max_retries=1)
    assert "valid JSON" in model.requests[1].messages[-1].content


def test_negative_retries_refused(doc):
    with pytest.raises(ValueError):
        run_schema_repair(doc, Scripted("{}"), max_retries=-1)


def test_each_strategy_asks_for_the_right_format(doc):
    expected = {
        "free_text": "text",
        "json_mode": "json",
        "schema": "json_schema",
        "schema_repair": "json_schema",
    }
    for strategy, fmt in expected.items():
        model = Scripted(json.dumps(doc.gold))
        run_strategy(strategy, doc, model)
        request = model.requests[0]
        assert request.response_format == fmt
        assert (request.schema is not None) == (fmt == "json_schema")
        assert doc.text in request.messages[-1].content


def test_free_text_scrapes_but_json_mode_does_not(doc):
    fenced = "```json\n" + json.dumps(doc.gold) + "\n```"
    assert run_strategy("free_text", doc, Scripted(fenced)).valid
    assert not run_strategy("json_mode", doc, Scripted(fenced)).parsed


def test_rules_need_no_model(doc):
    out = run_strategy("rules", doc, None)
    assert out.model == "none" and out.attempts[0].input_tokens == 0


def test_model_strategies_need_a_model(doc):
    with pytest.raises(ValueError):
        run_strategy("schema", doc, None)


def test_unknown_strategy(doc):
    with pytest.raises(ValueError):
        run_strategy("vibes", doc, Scripted("{}"))


def test_outcome_round_trips(doc):
    from sxbench.strategies import Outcome

    out = run_strategy("schema_repair", doc, Scripted("{}", json.dumps(doc.gold)))
    assert Outcome.from_dict(json.loads(json.dumps(out.to_dict()))) == out


def test_strategy_names():
    assert STRATEGY_NAMES == ("rules", "free_text", "json_mode", "schema", "schema_repair")


@pytest.mark.parametrize(
    ("error", "category"),
    [
        ({"type": "missing"}, "missing_required"),
        ({"type": "string_type", "null": True}, "missing_required"),
        ({"type": "extra_forbidden"}, "extra_field"),
        ({"type": "date_from_datetime_parsing"}, "bad_date"),
        ({"type": "literal_error"}, "bad_label"),
        ({"type": "enum"}, "bad_label"),
        ({"type": "float_parsing"}, "wrong_type"),
        ({"type": "list_type"}, "wrong_type"),
        ({"type": "model_type"}, "not_an_object"),
    ],
)
def test_error_categories(error, category):
    assert error_category(error) == category


def test_problems_for_validation_errors():
    errors = [{"loc": "total", "msg": "bad"}, {"loc": "", "msg": "whole thing bad"}]
    assert problems_for(ParseResult({}), errors, False) == ["total: bad", "whole thing bad"]


def test_problems_for_truncation_mentions_the_cut():
    problems = problems_for(ParseResult(None, "Unterminated string"), [], True)
    assert "cut off" in problems[0] and "valid JSON" in problems[0]


def test_rules_on_form_style_are_exact_for_most_documents(docs):
    from sxbench.metrics import score_fields

    forms = [d for d in docs if d.style == "form"]
    exact = sum(
        score_fields(d.doc_type, d.gold, run_strategy("rules", d, None).prediction).exact for d in forms
    )
    assert exact == len(forms)


def test_rules_miss_prose(docs):
    from sxbench.metrics import prf, score_fields

    emails = [d for d in docs if d.style == "email"]
    f1 = prf([score_fields(d.doc_type, d.gold, run_strategy("rules", d, None).prediction) for d in emails]).f1
    assert f1 < 0.6
