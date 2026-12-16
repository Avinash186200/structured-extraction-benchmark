"""A rules-only baseline: regular expressions, no model.

It is written the way a team writes rules for the one layout it has seen: labelled lines such as
`Invoice date: 14 Mar 2026`, with the value on the same line. Identifiers with a fixed shape
(`INV-12345`, `TCK-12345`) and a few keywords are searched anywhere. It does not try to read prose,
and it misses a value that a bad scan pushed onto the next line. That is on purpose: it shows the
floor, what you get with no model, on documents that do not all look like the form you wrote rules
for. The same author wrote the generator, so on the `form` style these rules are close to a best case.
"""

from __future__ import annotations

import re

from .normalise import parse_amount, parse_date

_SEP = r"[ \t]*(?::|[ \t]-)[ \t]*"  # same line only: a value pushed to the next line is missed


def _label(text: str, *labels: str) -> str | None:
    """Value after the first line that starts with one of `labels` (any case)."""
    names = "|".join(re.escape(label) for label in labels)
    m = re.search(rf"^[ \t]*(?:{names}){_SEP}(\S.*?)[ \t]*$", text, flags=re.I | re.M)
    return m[1] if m else None


def _find(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text)
    return m[0] if m else None


def _date(value: str | None) -> str | None:
    parsed = parse_date(value) if value else None
    return parsed.isoformat() if parsed else None


def _amount(value: str | None) -> float | None:
    parsed = parse_amount(value) if value else None
    return round(parsed, 2) if parsed is not None else None


def _currency(text: str) -> str | None:
    if m := re.search(r"\b(USD|EUR|GBP|INR)\b", text):
        return m[1]
    for symbol, code in (("$", "USD"), ("€", "EUR"), ("£", "GBP"), ("₹", "INR")):
        if symbol in text:
            return code
    return None


def _invoice(text: str) -> dict:
    return {
        "invoice_number": _find(r"\b(?:INV-?\d{5}|A/\d{5})\b", text),
        "vendor_name": _label(text, "From", "Vendor"),
        "invoice_date": _date(_label(text, "Invoice date", "Date")),
        "due_date": _date(_label(text, "Due", "Due date")),
        "currency": _currency(text),
        "subtotal": _amount(_label(text, "Subtotal", "Net")),
        "tax": _amount(_label(text, "Tax", "VAT", "GST")),
        "total": _amount(_label(text, "Total due", "Total")),
        "po_number": _find(r"\bPO-\d{6}\b", text),
    }


def _shipping(text: str) -> dict:
    weight = _label(text, "Weight")
    kg = re.search(r"([\d.]+)\s*kg", weight) if weight else None
    pieces = _label(text, "Pieces", "Packages")
    return {
        "tracking_number": _label(text, "Tracking #", "Tracking"),
        "carrier": _label(text, "Carrier"),
        "ship_date": _date(_label(text, "Shipped", "Ship date")),
        "estimated_delivery": _date(_label(text, "ETA", "Estimated delivery")),
        "origin_city": _label(text, "From"),
        "destination_city": _label(text, "To"),
        "weight_kg": float(kg[1]) if kg else None,
        "package_count": int(pieces) if pieces and pieces.isdigit() else None,
    }


_KINDS = {"full time": "full-time", "part time": "part-time", "contract": "contract"}


def _job(text: str) -> dict:
    salary = _label(text, "Salary")
    low = high = None
    if salary and " - " in salary:
        left, right = salary.split(" - ", 1)
        low, high = _amount(left), _amount(right.replace("per year", ""))
    location = _label(text, "Location")
    remote = _label(text, "Remote")
    skills = _label(text, "Skills")
    kind = _label(text, "Type")
    return {
        "job_title": _label(text, "Role", "Title"),
        "company_name": _label(text, "Company"),
        "location": re.sub(r"\s*\(.*\)$", "", location) if location else None,
        "employment_type": _KINDS.get(kind.casefold()) if kind else None,
        "remote": remote.casefold() == "yes" if remote else None,
        "salary_min": low,
        "salary_max": high,
        "currency": _currency(salary) if salary else None,
        "skills": [s.strip() for s in skills.split(",")] if skills else None,
    }


_CATEGORY_WORDS = (
    ("billing", r"charged|invoice|payment"),
    ("delivery", r"arrived|tracking|delivery"),
    ("login", r"log in|password|sign in"),
    ("defect", r"stopped working|broken|switch on"),
)


def _ticket(text: str) -> dict:
    category = next((name for name, words in _CATEGORY_WORDS if re.search(words, text, re.I)), "other")
    priority = _label(text, "Priority")
    return {
        "ticket_id": _find(r"\bTCK-\d{5}\b", text),
        "account_id": _find(r"\bACC-\d{5}\b", text),
        "product": _label(text, "Product"),
        "issue_category": category,
        "severity": priority.casefold() if priority else None,
        "opened_on": _date(_label(text, "Opened", "Date")),
        "order_number": _find(r"\bORD-\d{6}\b", text),
        "refund_requested": bool(re.search(r"\brefund\b", text, re.I)),
    }


_EXTRACTORS = {"invoice": _invoice, "shipping_notice": _shipping, "job_post": _job, "support_ticket": _ticket}


def extract(doc_type: str, text: str) -> dict:
    return _EXTRACTORS[doc_type](text)
