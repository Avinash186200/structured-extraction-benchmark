import datetime as dt

import pytest

from sxbench.normalise import (
    Unparsed,
    norm_bool,
    norm_code,
    norm_date,
    norm_enum,
    norm_id,
    norm_int,
    norm_list,
    norm_money,
    norm_number,
    norm_text,
    norm_whitespace,
    parse_amount,
    parse_date,
    values_match,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-03-14", dt.date(2026, 3, 14)),
        ("2026/03/14", dt.date(2026, 3, 14)),
        ("14 March 2026", dt.date(2026, 3, 14)),
        ("14 Mar 2026", dt.date(2026, 3, 14)),
        ("Mar 14, 2026", dt.date(2026, 3, 14)),
        ("March 3rd 2026", dt.date(2026, 3, 3)),
        ("14.03.2026", dt.date(2026, 3, 14)),
        ("13/04/2026", dt.date(2026, 4, 13)),  # day first, because 13 cannot be a month
        ("04/13/2026", dt.date(2026, 4, 13)),  # month first, for the same reason
        ("05/05/2026", dt.date(2026, 5, 5)),  # same either way
        ("  14   March   2026 ", dt.date(2026, 3, 14)),
        ("03/04/2026", None),  # ambiguous: refused
        ("2026-02-30", None),
        ("Smarch 4 2026", None),
        ("yesterday", None),
    ],
)
def test_parse_date(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$1,204.50", 1204.5),
        ("1.204,50 EUR", 1204.5),
        ("EUR 389,12", 389.12),
        ("INR 1,20,450.00", 120450.0),
        ("₹1,20,450.00", 120450.0),
        ("1,200", 1200.0),
        ("1.234.567", 1234567.0),
        ("1204.5", 1204.5),
        ("£0.99", 0.99),
        ("-$5.00", -5.0),
        ("12 apples", None),
        ("", None),
        ("$", None),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


def test_whitespace_and_unicode_form():
    assert norm_whitespace("  a \t b\n c ") == "a b c"
    assert norm_whitespace("ｆｕｌｌ") == "full"  # full-width letters fold under NFKC


@pytest.mark.parametrize(
    ("value", "expected"),
    [("  Bluefen   Labs. ", "bluefen labs"), ("KRAKÓW", "kraków"), ("", None), (None, None)],
)
def test_norm_text(value, expected):
    assert norm_text(value) == expected


def test_norm_text_rejects_non_strings():
    assert isinstance(norm_text(12), Unparsed)


def test_norm_id_keeps_hyphens_and_ignores_case_and_spaces():
    assert norm_id(" inv-20431 ") == "INV-20431"
    assert norm_id("INV 20431") == "INV20431"
    assert norm_id("INV-20431") != norm_id("INV20431")
    assert isinstance(norm_id(True), Unparsed)


def test_norm_code_maps_symbols():
    assert norm_code("€") == "EUR"
    assert norm_code(" usd ") == "USD"
    assert norm_code(None) is None


def test_norm_date():
    assert norm_date("Mar 14, 2026") == "2026-03-14"
    assert norm_date(dt.date(2026, 3, 14)) == "2026-03-14"
    assert isinstance(norm_date("03/04/2026"), Unparsed)
    assert isinstance(norm_date(20260314), Unparsed)
    assert norm_date("  ") is None


def test_norm_money_and_number():
    assert norm_money("$1,913.68") == 1913.68
    assert norm_money(1913.679) == 1913.68
    assert norm_money(True) != 1.0
    assert isinstance(norm_money("lots"), Unparsed)
    assert norm_number(41.7) == 41.7
    assert norm_number("41.7") == 41.7


def test_norm_int():
    assert norm_int(7) == 7
    assert norm_int(7.0) == 7
    assert norm_int("7") == 7
    assert isinstance(norm_int(7.5), Unparsed)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), ("yes", True), ("False", False), ("n", False), (None, None)],
)
def test_norm_bool(value, expected):
    assert norm_bool(value) is expected


def test_norm_bool_rejects_other_text():
    assert isinstance(norm_bool("maybe"), Unparsed)
    assert isinstance(norm_bool(1), Unparsed)


def test_norm_enum():
    assert norm_enum("Full Time") == "full-time"
    assert norm_enum("FULL_TIME") == "full-time"
    assert norm_enum("full-time") == "full-time"


def test_norm_list_is_a_set():
    assert norm_list(["SQL", "python", "Python"]) == ("python", "sql")
    assert norm_list("Python, SQL") == ("python", "sql")
    assert norm_list([]) is None
    assert isinstance(norm_list({"a": 1}), Unparsed)
    assert isinstance(norm_list([1, 2]), Unparsed)


def test_unparsed_never_equals_anything():
    a, b = Unparsed("x"), Unparsed("x")
    assert a != b and a != "x"


def test_values_match_normalised_and_strict():
    assert values_match("money", "$1,913.68", 1913.68)
    assert not values_match("money", "$1,913.68", 1913.68, strict=True)
    assert values_match("money", 240, 240.0, strict=True)  # one number type in JSON
    assert not values_match("bool", 1, True, strict=True)
    assert values_match("date", "Mar 14, 2026", "2026-03-14")
    assert values_match("text", None, None)
    assert not values_match("date", "03/04/2026", "2026-03-04")


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Rs. 1,20,450.00", 120450.0), ("Rs 500", 500.0), ("rs.99.50", 99.5), ("Rs1,200", 1200.0)],
)
def test_rupee_prefixes(text, expected):
    assert parse_amount(text) == expected


def test_rs_inside_a_word_is_not_a_currency():
    assert parse_amount("Mrs 5") is None


def test_rs_as_a_currency_code():
    assert norm_code("Rs.") == "INR"
    assert norm_code("rs") == "INR"


@pytest.mark.parametrize("text", ["4 Sept 2026", "Sept 4, 2026", "4 September 2026", "Sep 4, 2026"])
def test_sept(text):
    assert parse_date(text) == dt.date(2026, 9, 4)


@pytest.mark.parametrize("text", ["1 200,50", "USD1200", "1'200.50", "(1,200.00)", "1.2k", "Rupees 5"])
def test_unsupported_amounts_are_refused(text):
    """Listed as unsupported in docs/methodology.md; refusing beats guessing."""
    assert parse_amount(text) is None


def test_single_dot_thousands_is_read_as_a_decimal():
    """Also listed in the methodology: `1.200` reads as 1.2."""
    assert parse_amount("1.200") == 1.2


@pytest.mark.parametrize(
    "text", ["14th of March 2026", "14-Mar-2026", "2026-03-14T10:00", "14/03/26", "March 2026"]
)
def test_unsupported_dates_are_refused(text):
    assert parse_date(text) is None
