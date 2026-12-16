import json
import math
from collections import Counter

import pytest

from sxbench import prompts
from sxbench.adapters.base import Message, ModelAdapter, Request
from sxbench.adapters.mock import FAULT_ORDER, FAULT_RATES, Fault, MockModel
from sxbench.schemas import json_schema, validate


def _request(doc, mode, feedback=()):
    builder = {
        "text": prompts.free_text_prompt,
        "json": prompts.json_mode_prompt,
        "json_schema": prompts.schema_prompt,
    }[mode]
    messages = [Message("system", prompts.SYSTEM), Message("user", builder(doc.doc_type, doc.text))]
    for item in feedback:
        messages += [Message("assistant", "{}"), Message("user", item)]
    schema = json_schema(doc.doc_type) if mode == "json_schema" else None
    return Request(tuple(messages), mode, schema, doc.doc_type)


def test_is_a_model_adapter(mock):
    assert isinstance(mock, ModelAdapter)


def test_same_request_same_reply(docs, mock):
    again = MockModel.for_documents(docs)
    for doc in docs[:30]:
        for mode in ("text", "json", "json_schema"):
            assert mock.complete(_request(doc, mode)) == again.complete(_request(doc, mode))


def test_seed_changes_replies(docs):
    a, b = MockModel.for_documents(docs, seed=0), MockModel.for_documents(docs, seed=1)
    replies_a = [a.complete(_request(d, "json")).text for d in docs[:40]]
    replies_b = [b.complete(_request(d, "json")).text for d in docs[:40]]
    assert replies_a != replies_b


def test_no_faults_means_the_gold_answer(docs):
    clean = MockModel.for_documents(docs, rates={m: {} for m in FAULT_RATES})
    for doc in docs[:40]:
        reply = clean.complete(_request(doc, "json_schema"))
        assert json.loads(reply.text) == doc.gold
        assert not reply.truncated


def test_unknown_document_is_refused(mock):
    request = Request((Message("user", "<document>\nnot in the key\n</document>"),), "json")
    with pytest.raises(KeyError):
        mock.complete(request)


@pytest.mark.parametrize("mode", ["text", "json", "json_schema"])
def test_fault_frequencies_follow_the_table(docs, mode):
    """Among documents a fault can touch, it happens at about the documented rate (3 sd)."""
    m = MockModel.for_documents(docs)
    seen, eligible = Counter(), Counter()
    for doc in docs:
        for fault in m.draft_faults(mode, doc.doc_type, doc.gold, doc.text):
            seen[fault.name] += 1
        for name in FAULT_RATES[mode]:
            eligible[name] += bool(m._candidates(name, doc.doc_type, doc.gold))
    for name, rate in FAULT_RATES[mode].items():
        n = eligible[name]
        assert n >= 50, name
        tolerance = 3 * math.sqrt(rate * (1 - rate) / n) + 0.01
        assert abs(seen[name] / n - rate) < tolerance, (name, seen[name], n)


def test_json_modes_never_break_syntax_except_by_truncation(docs, mock):
    for doc in docs:
        for mode in ("json", "json_schema"):
            reply = mock.complete(_request(doc, mode))
            if not reply.truncated:
                json.loads(reply.text)


def test_schema_mode_is_valid_more_often_than_json_mode(docs, mock):
    def valid(mode):
        n = 0
        for d in docs:
            try:
                n += not validate(d.doc_type, json.loads(mock.complete(_request(d, mode)).text))
            except json.JSONDecodeError:
                pass
        return n

    assert valid("json_schema") > valid("json") + 50


def test_each_value_fault_has_its_effect(docs):
    invoice = next(d for d in docs if d.doc_type == "invoice" and d.gold["tax"] is not None)
    job = next(d for d in docs if d.doc_type == "job_post")
    m = MockModel.for_documents(docs)

    def apply(doc, fault):
        answer = dict(doc.gold)
        m._apply_value_fault(fault, doc.doc_type, answer, doc.gold)
        return answer

    assert isinstance(apply(invoice, Fault("money_string", "total", 0.9))["total"], str)
    assert "," in apply(invoice, Fault("money_string", "total", 0.9))["total"]
    assert (
        apply(invoice, Fault("date_format", "invoice_date", 0.1))["invoice_date"]
        != invoice.gold["invoice_date"]
    )
    assert "invoice_date" not in apply(invoice, Fault("missing_field", "invoice_date"))
    assert apply(invoice, Fault("extra_field", "payment_terms"))["payment_terms"] == "Net 30"
    assert apply(invoice, Fault("misread", "total"))["total"] == invoice.gold["subtotal"]
    assert apply(job, Fault("list_as_string", "skills"))["skills"] == ", ".join(job.gold["skills"])
    drift = apply(job, Fault("label_drift", "employment_type", 0.1))["employment_type"]
    assert (
        drift != job.gold["employment_type"]
        and drift.lower().replace(" ", "-") == job.gold["employment_type"]
    )


def test_repair_fixes_only_what_the_feedback_names(docs):
    doc = next(d for d in docs if d.doc_type == "invoice")
    m = MockModel.for_documents(docs, fix_rate=1.0)
    draft = [
        Fault("date_format", "invoice_date", 0.1),
        Fault("missing_field", "po_number"),
        Fault("misread", "total"),
    ]
    m.draft_faults = lambda *a: list(draft)
    m.rates = {"json_schema": {}}
    kept = m.faults_for_attempt(
        "json_schema", doc.doc_type, doc.gold, doc.text, ["invoice_date: Input should be a valid date"]
    )
    names = {f.name for f in kept}
    assert "date_format" not in names  # named, so fixed
    assert "missing_field" in names  # not named (an optional field may be absent), so kept
    assert "misread" in names  # still valid, so nobody can name it


def test_syntax_faults_are_fixed_by_a_json_complaint(docs):
    doc = docs[0]
    m = MockModel.for_documents(docs, fix_rate=1.0)
    m.draft_faults = lambda *a: [Fault("trailing_comma"), Fault("truncate", None, 0.5)]
    m.rates = {"json": {}}
    assert (
        m.faults_for_attempt(
            "json", doc.doc_type, doc.gold, doc.text, ["The reply is not a valid JSON object"]
        )
        == []
    )


def test_zero_fix_rate_never_repairs(docs):
    doc = docs[0]
    m = MockModel.for_documents(docs, fix_rate=0.0)
    m.draft_faults = lambda *a: [Fault("date_format", "invoice_date", 0.1)]
    m.rates = {"json_schema": {}}
    kept = m.faults_for_attempt("json_schema", doc.doc_type, doc.gold, doc.text, ["invoice_date: bad"] * 3)
    assert [f.name for f in kept] == ["date_format"]


def test_field_names_match_as_whole_words(docs):
    """Feedback about `subtotal` must not count as feedback about `total`."""
    doc = next(d for d in docs if d.doc_type == "invoice")
    m = MockModel.for_documents(docs, fix_rate=1.0)
    m.draft_faults = lambda *a: [Fault("money_string", "total", 0.1)]
    m.rates = {"json_schema": {}}
    kept = m.faults_for_attempt(
        "json_schema", doc.doc_type, doc.gold, doc.text, ["subtotal: Input should be a number"]
    )
    assert [f.field for f in kept] == ["total"]


def test_tokens_and_latency_are_positive_and_schema_costs_input(docs, mock):
    doc = docs[0]
    plain = mock.complete(_request(doc, "json"))
    schema = mock.complete(_request(doc, "json_schema"))
    assert plain.output_tokens > 0 and plain.latency_ms > 0
    assert schema.input_tokens > plain.input_tokens + 100


def test_fault_order_covers_the_table():
    for rates in FAULT_RATES.values():
        assert set(rates) <= set(FAULT_ORDER)


def test_gold_key_order_does_not_change_replies(docs):
    """A dataset read back from disk may order keys differently; replies must not change."""
    from sxbench.generator import Document

    shuffled = [Document(d.doc_id, d.doc_type, d.style, d.text, dict(sorted(d.gold.items()))) for d in docs]
    a, b = MockModel.for_documents(docs), MockModel.for_documents(shuffled)
    for doc in docs[:60]:
        for mode in ("text", "json", "json_schema"):
            assert a.complete(_request(doc, mode)) == b.complete(_request(doc, mode))


def test_readme_chance_counts(docs, mock):
    """The README quotes these first-reply counts as chance at equal rates; keep them true."""
    counts = {}
    for mode in ("text", "json", "json_schema"):
        faults = [f.name for d in docs for f in mock.draft_faults(mode, d.doc_type, d.gold, d.text)]
        counts[mode] = (faults.count("truncate"), faults.count("misread"))
    assert counts == {"text": (8, 23), "json": (13, 17), "json_schema": (6, 16)}
    assert (
        FAULT_RATES["text"]["truncate"]
        == FAULT_RATES["json"]["truncate"]
        == FAULT_RATES["json_schema"]["truncate"]
    )
    assert (
        FAULT_RATES["text"]["misread"]
        == FAULT_RATES["json"]["misread"]
        == FAULT_RATES["json_schema"]["misread"]
    )
