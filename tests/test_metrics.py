import pytest

from sxbench.metrics import PRF, field_prf, percentile, prf, score_fields, wilson

GOLD = {
    "ticket_id": "TCK-10001",
    "account_id": "ACC-20002",
    "product": "Notewell tablet",
    "issue_category": "defect",
    "severity": "high",
    "opened_on": "2026-03-14",
    "order_number": None,
    "refund_requested": True,
}


def test_perfect_prediction():
    s = score_fields("support_ticket", GOLD, dict(GOLD))
    assert (s.tp, s.fp, s.fn) == (7, 0, 0)
    assert s.outcomes["order_number"] == "both_null"
    assert s.exact


def test_hand_computed_case():
    pred = dict(GOLD)
    pred["severity"] = "low"  # wrong: FP and FN
    del pred["product"]  # missing: FN
    pred["order_number"] = "ORD-999999"  # invented: FP
    pred["sentiment"] = "angry"  # extra key: FP
    pred["opened_on"] = "14 March 2026"  # same date, other format: correct when normalised
    s = score_fields("support_ticket", GOLD, pred)
    assert s.outcomes["severity"] == "wrong"
    assert s.outcomes["product"] == "missing"
    assert s.outcomes["order_number"] == "spurious"
    assert s.outcomes["opened_on"] == "correct"
    assert s.extra_keys == ("sentiment",)
    # 7 gold values: 5 correct (ticket, account, category, opened_on, refund)
    assert (s.tp, s.fp, s.fn) == (5, 3, 2)
    total = prf([s])
    assert total.precision == pytest.approx(5 / 8)
    assert total.recall == pytest.approx(5 / 7)
    assert total.f1 == pytest.approx(2 * (5 / 8) * (5 / 7) / (5 / 8 + 5 / 7))
    assert not s.exact


def test_strict_compare_counts_format_as_wrong():
    pred = dict(GOLD, opened_on="14 March 2026")
    assert score_fields("support_ticket", GOLD, pred, strict=True).outcomes["opened_on"] == "wrong"
    assert score_fields("support_ticket", GOLD, pred).outcomes["opened_on"] == "correct"


def test_unparsed_reply_misses_everything():
    s = score_fields("support_ticket", GOLD, None)
    assert (s.tp, s.fp, s.fn) == (0, 0, 7)
    assert not s.exact


def test_blank_values_count_as_absent():
    s = score_fields("support_ticket", GOLD, dict(GOLD, product="  ", order_number=""))
    assert s.outcomes["product"] == "missing"
    assert s.outcomes["order_number"] == "both_null"


def test_extra_key_with_null_value_is_ignored():
    assert score_fields("support_ticket", GOLD, dict(GOLD, sentiment=None)).exact


def test_extra_key_alone_breaks_exact_match():
    s = score_fields("support_ticket", GOLD, dict(GOLD, sentiment="calm"))
    assert s.tp == 7 and not s.exact


def test_micro_average_sums_counts_first():
    a = score_fields("support_ticket", GOLD, dict(GOLD))
    b = score_fields("support_ticket", GOLD, None)
    total = prf([a, b])
    assert (total.tp, total.fp, total.fn) == (7, 0, 7)
    assert total.recall == pytest.approx(0.5)
    assert total.precision == pytest.approx(1.0)


def test_field_prf():
    a = score_fields("support_ticket", GOLD, dict(GOLD, severity="low"))
    b = score_fields("support_ticket", GOLD, dict(GOLD))
    c = field_prf([a, b], "severity")
    assert (c.tp, c.fp, c.fn) == (1, 1, 1)
    assert c.f1 == pytest.approx(0.5)


def test_empty_counts_give_zero_not_an_error():
    assert PRF(0, 0, 0).f1 == 0.0
    assert PRF(0, 0, 0).precision == 0.0


@pytest.mark.parametrize(
    ("k", "n", "lo", "hi"),
    [(5, 10, 0.2366, 0.7634), (0, 10, 0.0, 0.2775), (10, 10, 0.7225, 1.0), (98, 100, 0.9300, 0.9945)],
)
def test_wilson_matches_textbook_values(k, n, lo, hi):
    got = wilson(k, n)
    assert got[0] == pytest.approx(lo, abs=1e-4)
    assert got[1] == pytest.approx(hi, abs=1e-4)


def test_wilson_empty():
    assert wilson(0, 0) == (0.0, 0.0)


def test_percentile_nearest_rank():
    values = list(range(1, 101))
    assert percentile(values, 95) == 95
    assert percentile(values, 100) == 100
    assert percentile([3.0], 95) == 3.0
    assert percentile([], 95) == 0.0
