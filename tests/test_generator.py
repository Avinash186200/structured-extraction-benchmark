from collections import Counter

from sxbench.generator import DOC_TYPES, STYLES, Document, fmt_date, fmt_money, generate
from sxbench.normalise import parse_amount, parse_date
from sxbench.runner import dataset_fingerprint
from sxbench.schemas import validate

# Pinned so that any change to the generator is a visible, deliberate change.
FINGERPRINT_SEED_7_N_200 = "243d297088d1"


def test_same_seed_same_dataset():
    assert [d.to_json() for d in generate(50, 3)] == [d.to_json() for d in generate(50, 3)]


def test_different_seed_different_dataset():
    assert [d.text for d in generate(20, 1)] != [d.text for d in generate(20, 2)]


def test_fingerprint_is_pinned(docs):
    assert dataset_fingerprint(docs).startswith(FINGERPRINT_SEED_7_N_200)


def test_prefix_is_stable():
    """The first k documents do not depend on n."""
    assert [d.to_json() for d in generate(10, 7)] == [d.to_json() for d in generate(40, 7)[:10]]


def test_every_gold_answer_is_schema_valid(docs):
    assert [d.doc_id for d in docs if validate(d.doc_type, d.gold)] == []


def test_types_and_styles_are_balanced(docs):
    assert Counter(d.doc_type for d in docs) == {t: 50 for t in DOC_TYPES}
    combos = Counter((d.doc_type, d.style) for d in docs)
    assert set(combos) == {(t, s) for t in DOC_TYPES for s in STYLES}
    assert min(combos.values()) >= 16


def test_ids_are_unique(docs):
    assert len({d.doc_id for d in docs}) == len(docs)


def test_identifiers_appear_in_the_text(docs):
    id_fields = ("invoice_number", "tracking_number", "ticket_id", "account_id", "po_number", "order_number")
    for d in docs:
        for field in id_fields:
            if d.gold.get(field):
                assert d.gold[field] in d.text, (d.doc_id, field)


def test_json_round_trip(docs):
    assert all(Document.from_json(d.to_json()) == d for d in docs[:20])


def test_zero_documents():
    assert generate(0) == []


def test_written_money_reads_back_to_the_amount():
    import random

    rng = random.Random(0)
    for amount in (0.5, 12.0, 999.99, 1204.5, 120450.0, 9876543.21):
        for currency in ("USD", "EUR", "GBP", "INR"):
            for _ in range(5):
                text = fmt_money(rng, amount, currency)
                assert parse_amount(text) == amount, text


def test_written_dates_read_back_to_the_date():
    import datetime as dt
    import random

    rng = random.Random(0)
    day = dt.date(2026, 1, 1)
    for i in range(0, 365, 7):
        d = day + dt.timedelta(days=i)
        for _ in range(5):
            text = fmt_date(rng, d)
            assert parse_date(text) == d, text


def test_indian_grouping():
    import random

    rng = random.Random(0)
    seen = {fmt_money(rng, 120450.0, "INR") for _ in range(30)}
    assert any("1,20,450.00" in s for s in seen)
