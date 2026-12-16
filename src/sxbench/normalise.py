"""Normalisation-aware comparison of field values.

A reply that says `"total": "$1,913.68"` and gold that says `1913.68` agree on the fact and disagree
on the format. The scorer reports both views:

- **strict**: the JSON values must be equal as they stand;
- **normalised**: both sides go through `normalise(kind, value)` first.

Each normaliser returns a canonical value, `None` for "no value", or an `Unparsed` marker that never
equals anything else. The rules are written out in docs/methodology.md.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, eq=False)
class Unparsed:
    """A value that was present but could not be read. Never equal to a canonical value."""

    raw: str


_MONTHS = {
    name: i
    for i, full in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
    for name in (full, full[:3])
}
_MONTHS["sept"] = 9
_SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}
_TRUE = {"true", "yes", "y", "1"}
_FALSE = {"false", "no", "n", "0"}


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def norm_whitespace(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def norm_text(value: object) -> str | Unparsed | None:
    """Case, spacing, Unicode form and trailing full stops do not matter."""
    if _is_blank(value):
        return None
    if not isinstance(value, str):
        return Unparsed(repr(value))
    return norm_whitespace(value).casefold().rstrip(".").strip()


def norm_id(value: object) -> str | Unparsed | None:
    """Identifiers: case and spaces do not matter; hyphens and digits do."""
    if _is_blank(value):
        return None
    if isinstance(value, bool) or not isinstance(value, str | int):
        return Unparsed(repr(value))
    return "".join(str(value).split()).upper()


def norm_code(value: object) -> str | Unparsed | None:
    """Currency codes; a lone symbol such as `€` maps to its code."""
    if _is_blank(value):
        return None
    if not isinstance(value, str):
        return Unparsed(repr(value))
    text = value.strip()
    if text.casefold().rstrip(".") == "rs":
        return "INR"
    return _SYMBOLS.get(text, text.upper())


def _date_from_parts(year: int, month: int, day: int) -> dt.date | None:
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def parse_date(text: str) -> dt.date | None:
    """Read the date formats people write. Returns None when unreadable or ambiguous.

    `03/04/2026` is ambiguous (3 April or March 4) and is rejected. `13/04/2026` is not.
    """
    s = norm_whitespace(text).casefold().replace(",", " ")
    s = " ".join(s.split())
    if m := re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s):
        return _date_from_parts(int(m[1]), int(m[2]), int(m[3]))
    if m := re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", s):  # dotted is day first
        return _date_from_parts(int(m[3]), int(m[2]), int(m[1]))
    if m := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s):
        a, b, year = int(m[1]), int(m[2]), int(m[3])
        if a > 12 >= b:
            return _date_from_parts(year, b, a)
        if b > 12 >= a:
            return _date_from_parts(year, a, b)
        if a == b:
            return _date_from_parts(year, a, b)
        return None
    if m := re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)? ([a-z]+) (\d{4})", s):
        month = _MONTHS.get(m[2])
        return _date_from_parts(int(m[3]), month, int(m[1])) if month else None
    if m := re.fullmatch(r"([a-z]+) (\d{1,2})(?:st|nd|rd|th)? (\d{4})", s):
        month = _MONTHS.get(m[1])
        return _date_from_parts(int(m[3]), month, int(m[2])) if month else None
    return None


def norm_date(value: object) -> str | Unparsed | None:
    if _is_blank(value):
        return None
    if isinstance(value, dt.date):
        return value.isoformat()
    if not isinstance(value, str):
        return Unparsed(repr(value))
    parsed = parse_date(value)
    return parsed.isoformat() if parsed else Unparsed(value)


def parse_amount(text: str) -> float | None:
    """Read `$1,204.50`, `1.204,50 EUR`, `INR 1,20,450.00`, `Rs. 1,200`, `1204.5`. None if unreadable.

    Separator rule: if both `,` and `.` appear, the last one is the decimal mark. A lone `,` followed
    by exactly two digits at the end is a decimal comma; any other `,` groups thousands. Several dots
    group thousands; a single dot is a decimal point.
    """
    s = norm_whitespace(text)
    for symbol in _SYMBOLS:
        s = s.replace(symbol, " ")
    s = re.sub(r"\b(?:USD|EUR|GBP|INR|usd|eur|gbp|inr)\b", " ", s)
    s = re.sub(r"\b[Rr][Ss]\.?(?=[\s\d]|$)", " ", s).strip()  # Rs and Rs. are rupees
    negative = s.startswith("-")
    s = s.lstrip("-").strip()
    if not re.fullmatch(r"[\d.,]+", s) or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        if s.count(",") == 1 and re.search(r",\d{2}$", s):
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        number = float(s)
    except ValueError:
        return None
    return -number if negative else number


def _norm_numeric(value: object, places: int) -> float | Unparsed | None:
    if _is_blank(value):
        return None
    if isinstance(value, bool):
        return Unparsed(repr(value))
    if isinstance(value, int | float):
        return round(float(value), places)
    if isinstance(value, str):
        parsed = parse_amount(value)
        return round(parsed, places) if parsed is not None else Unparsed(value)
    return Unparsed(repr(value))


def norm_money(value: object) -> float | Unparsed | None:
    """Money: rounded to cents, symbols and codes ignored."""
    return _norm_numeric(value, 2)


def norm_number(value: object) -> float | Unparsed | None:
    """Measurements such as weight, rounded to 3 places."""
    return _norm_numeric(value, 3)


def norm_int(value: object) -> int | Unparsed | None:
    number = _norm_numeric(value, 6)
    if isinstance(number, float):
        return int(number) if number == int(number) else Unparsed(repr(value))
    return number


def norm_bool(value: object) -> bool | Unparsed | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        key = value.strip().casefold()
        if key in _TRUE:
            return True
        if key in _FALSE:
            return False
    return Unparsed(repr(value))


def norm_enum(value: object) -> str | Unparsed | None:
    """`Full time`, `full_time` and `FULL-TIME` are the same label."""
    if _is_blank(value):
        return None
    if not isinstance(value, str):
        return Unparsed(repr(value))
    return re.sub(r"[\s_]+", "-", norm_whitespace(value).casefold())


def norm_list(value: object) -> tuple[str, ...] | Unparsed | None:
    """A list of short names compared as a set: order, case and duplicates do not matter.

    A single string with commas is split, because that is a common way to get lists wrong.
    """
    if value is None:
        return None
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return Unparsed(repr(value))
    items = set()
    for item in value:
        text = norm_text(item)
        if isinstance(text, Unparsed):
            return Unparsed(repr(value))
        if text:
            items.add(text)
    return tuple(sorted(items)) or None


NORMALISERS = {
    "text": norm_text,
    "id": norm_id,
    "code": norm_code,
    "date": norm_date,
    "money": norm_money,
    "number": norm_number,
    "int": norm_int,
    "bool": norm_bool,
    "enum": norm_enum,
    "list": norm_list,
}


def normalise(kind: str, value: object) -> object:
    return NORMALISERS[kind](value)


def values_match(kind: str, predicted: object, gold: object, *, strict: bool = False) -> bool:
    """True if `predicted` states the same fact as `gold`. Both None also counts as a match."""
    if strict:
        # JSON has one number type, so 240 and 240.0 are equal; true and 1 are not.
        return predicted == gold and isinstance(predicted, bool) == isinstance(gold, bool)
    return normalise(kind, predicted) == normalise(kind, gold)
