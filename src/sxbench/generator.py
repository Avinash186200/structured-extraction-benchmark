"""Seeded generator of messy synthetic documents with gold answers.

Every document is made up. Names of businesses, carriers and products come from small invented word
lists; cities are real place names. The same seed gives the same dataset, byte for byte, on any
machine (only `random.Random` with an explicit seed is used, never `hash()`).

Each document is rendered in one of three styles:

- `form`: labelled lines ("Invoice date: ..."), the easiest case;
- `email`: the same facts written as prose, in a varying order;
- `scan`: a form that went through a bad scan: odd spacing, upper-case labels, split lines,
  page furniture.

Values are written the way people write them: `14 Mar 2026`, `14.03.2026`, `$1,204.50`,
`1.204,50 EUR`, `INR 1,20,450.00`. The gold answer is always canonical: ISO dates and plain numbers.
"""

from __future__ import annotations

import datetime as dt
import json
import random
from dataclasses import asdict, dataclass
from pathlib import Path

DOC_TYPES = ("invoice", "shipping_notice", "job_post", "support_ticket")
STYLES = ("form", "email", "scan")


@dataclass(frozen=True)
class Document:
    doc_id: str
    doc_type: str
    style: str
    text: str
    gold: dict

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, line: str) -> Document:
        return cls(**json.loads(line))


# --- invented vocabulary -------------------------------------------------------------------------

_NAME_A = ["Copperleaf", "Bluefen", "Ashgrove", "Quillfield", "Redkite", "Saltmarsh", "Larchmont", "Tinworth"]
_NAME_B = ["Supplies", "Trading", "Print House", "Components", "Office Goods", "Hardware", "Foods"]
_ORG_B = ["Labs", "Analytics", "Health", "Robotics", "Studio", "Systems"]
_CARRIERS = ["Swiftline Freight", "Kestrel Parcel", "Tern Express", "Granite Haulage", "Larkspur Couriers"]
_PRODUCTS = [
    "Orbitwise router",
    "Tallyho invoicing app",
    "Brightdesk monitor",
    "Pacer fitness watch",
    "Hearthglow air purifier",
    "Notewell tablet",
]
_CITIES = [
    "Pune",
    "Lisbon",
    "Leeds",
    "Austin",
    "Rotterdam",
    "Nairobi",
    "Kraków",
    "Bengaluru",
    "Denver",
    "Lyon",
    "Osaka",
    "Valencia",
]
_TITLES = [
    "Data Engineer",
    "Backend Developer",
    "Machine Learning Engineer",
    "Analytics Lead",
    "Site Reliability Engineer",
    "Product Analyst",
]
_SKILLS = ["Python", "SQL", "Go", "Rust", "Spark", "Airflow", "Kubernetes", "TypeScript", "Linux", "Git"]
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}


# --- how people write values ---------------------------------------------------------------------


def _group(n: int, indian: bool) -> str:
    s = str(n)
    if not indian or len(s) <= 3:
        return f"{n:,}"
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def fmt_money(rng: random.Random, amount: float, currency: str) -> str:
    cents = round(amount * 100)
    whole, frac = divmod(cents, 100)
    indian = currency == "INR"
    plain = f"{_group(whole, indian)}.{frac:02d}"
    choices = ["symbol", "prefix", "suffix"]
    if currency == "EUR":
        choices.append("comma")
    style = rng.choice(choices)
    if style == "symbol":
        return f"{_SYMBOL[currency]}{plain}"
    if style == "prefix":
        return f"{currency} {plain}"
    if style == "suffix":
        return f"{plain} {currency}"
    return f"{whole:,}".replace(",", ".") + f",{frac:02d} {currency}"


def fmt_date(rng: random.Random, d: dt.date) -> str:
    style = rng.randrange(5)
    if style == 0:
        return d.isoformat()
    if style == 1:
        return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"
    if style == 2:
        return f"{_MONTHS[d.month - 1][:3]} {d.day}, {d.year}"
    if style == 3:
        return f"{d.day:02d}.{d.month:02d}.{d.year}"
    return f"{d.year}/{d.month:02d}/{d.day:02d}"


def _date(rng: random.Random) -> dt.date:
    return dt.date(2026, 1, 1) + dt.timedelta(days=rng.randrange(330))


def _money(rng: random.Random, low: int, high: int) -> float:
    return round(rng.randrange(low * 100, high * 100) / 100, 2)


def _code(rng: random.Random, prefix: str, digits: int) -> str:
    return f"{prefix}{rng.randrange(10 ** (digits - 1), 10**digits)}"


def _org(rng: random.Random, suffixes: list[str]) -> str:
    return f"{rng.choice(_NAME_A)} {rng.choice(suffixes)}"


# --- rendering helpers ---------------------------------------------------------------------------


def _article(word: str) -> str:
    return "an" if word[0].upper() in "AEIOU" else "a"


def _form(lines: list[tuple[str, str]]) -> str:
    return "\n".join(f"{label}: {value}" for label, value in lines)


def _scan(rng: random.Random, title: str, lines: list[tuple[str, str]]) -> str:
    out = [f"{'=' * 8} {title.upper()} {'=' * 8}", f"Page 1 of {rng.choice([1, 2])}"]
    for label, value in lines:
        label = label.upper() if rng.random() < 0.5 else label
        sep = rng.choice([":", " :", ":  ", " -"])
        if rng.random() < 0.25:
            out.append(f"{label}{sep}")
            out.append(f"   {value}")
        else:
            out.append(f"{label}{sep} {value}")
    out.append(rng.choice(["-- continued --", "Scanned copy. Original on file.", "ref/sc/7"]))
    return "\n".join(out)


# --- the four document types ---------------------------------------------------------------------


def _invoice(rng: random.Random, style: str) -> tuple[str, dict]:
    currency = rng.choice(["USD", "EUR", "GBP", "INR"])
    scale = 80 if currency == "INR" else 1
    subtotal = _money(rng, 40 * scale, 9000 * scale)
    rate = rng.choice([0.0, 0.05, 0.08, 0.18, 0.2])
    tax = round(subtotal * rate, 2) if rate else None
    total = round(subtotal + (tax or 0.0), 2)
    issued = _date(rng)
    due = issued + dt.timedelta(days=rng.choice([14, 30, 45])) if rng.random() < 0.8 else None
    gold = {
        "invoice_number": _code(rng, rng.choice(["INV-", "INV", "A/"]), 5),
        "vendor_name": _org(rng, _NAME_B),
        "invoice_date": issued.isoformat(),
        "due_date": due.isoformat() if due else None,
        "currency": currency,
        "subtotal": subtotal,
        "tax": tax,
        "total": total,
        "po_number": _code(rng, "PO-", 6) if rng.random() < 0.5 else None,
    }
    order_date = issued - dt.timedelta(days=rng.randrange(2, 20))
    money = {k: fmt_money(rng, gold[k], currency) for k in ("subtotal", "total") if gold[k] is not None}
    tax_text = fmt_money(rng, tax, currency) if tax is not None else None
    if style == "email":
        parts = [
            f"Hello, please find our invoice {gold['invoice_number']} from {gold['vendor_name']}.",
            f"It was issued on {fmt_date(rng, issued)} "
            f"for the order you placed on {fmt_date(rng, order_date)}.",
        ]
        amounts = f"The net amount is {money['subtotal']}"
        amounts += f", tax comes to {tax_text}" if tax_text else ", no tax applies"
        amounts += f", so the total payable is {money['total']}."
        parts.append(amounts)
        if due:
            parts.append(f"Kindly pay by {fmt_date(rng, due)}.")
        if gold["po_number"]:
            parts.append(f"Your purchase order reference was {gold['po_number']}.")
        parts.append("Thanks for your business!")
        head, body = parts[:1], parts[1:]
        rng.shuffle(body)
        return " ".join(head + body), gold
    lines = [
        ("Invoice no", gold["invoice_number"]),
        ("From", gold["vendor_name"]),
        ("Order date", fmt_date(rng, order_date)),
        ("Invoice date", fmt_date(rng, issued)),
    ]
    if due:
        lines.append(("Due", fmt_date(rng, due)))
    if gold["po_number"]:
        lines.append(("PO", gold["po_number"]))
    lines.append(("Subtotal", money["subtotal"]))
    if tax_text:
        lines.append((rng.choice(["Tax", "VAT", "GST"]), tax_text))
    lines.append(("Total due", money["total"]))
    if style == "scan":
        return _scan(rng, "invoice", lines), gold
    return _form(lines), gold


def _shipping(rng: random.Random, style: str) -> tuple[str, dict]:
    shipped = _date(rng)
    eta = shipped + dt.timedelta(days=rng.randrange(1, 9)) if rng.random() < 0.75 else None
    origin, dest = rng.sample(_CITIES, 2)
    gold = {
        "tracking_number": _code(rng, rng.choice(["1Z", "TRK", "JD0"]), 9),
        "carrier": rng.choice(_CARRIERS),
        "ship_date": shipped.isoformat(),
        "estimated_delivery": eta.isoformat() if eta else None,
        "origin_city": origin,
        "destination_city": dest,
        "weight_kg": round(rng.randrange(2, 4000) / 10, 1),
        "package_count": rng.randrange(1, 12),
    }
    pounds = rng.random() < 0.3
    weight = (
        f"{round(gold['weight_kg'] * 2.20462, 1)} lb ({gold['weight_kg']} kg)"
        if pounds
        else f"{gold['weight_kg']} kg"
    )
    count = gold["package_count"]
    if style == "email":
        parts = [
            f"Good news: your order left our {origin} warehouse on {fmt_date(rng, shipped)}.",
            f"It is travelling with {gold['carrier']} under tracking number {gold['tracking_number']}.",
            f"The shipment is {count} {'parcel' if count == 1 else 'parcels'}, {weight} in total, "
            f"heading to {dest}.",
        ]
        if eta:
            parts.append(f"Expected delivery: {fmt_date(rng, eta)}.")
        else:
            parts.append("We will share a delivery estimate once it clears the hub.")
        return " ".join(parts), gold
    lines = [
        ("Carrier", gold["carrier"]),
        ("Tracking #", gold["tracking_number"]),
        ("Shipped", fmt_date(rng, shipped)),
        ("From", origin),
        ("To", dest),
        ("Pieces", str(count)),
        ("Weight", weight),
    ]
    if eta:
        lines.append(("ETA", fmt_date(rng, eta)))
    if style == "scan":
        return _scan(rng, "dispatch note", lines), gold
    return _form(lines), gold


def _job(rng: random.Random, style: str) -> tuple[str, dict]:
    currency = rng.choice(["USD", "EUR", "GBP", "INR"])
    scale = 40 if currency == "INR" else 1
    has_salary = rng.random() < 0.7
    low = rng.randrange(40, 140) * 1000 * scale if has_salary else None
    high = low + rng.randrange(10, 50) * 1000 * scale if low else None
    gold = {
        "job_title": rng.choice(_TITLES),
        "company_name": _org(rng, _ORG_B),
        "location": rng.choice(_CITIES),
        "employment_type": rng.choice(["full-time", "part-time", "contract"]),
        "remote": rng.random() < 0.4,
        "salary_min": float(low) if low else None,
        "salary_max": float(high) if high else None,
        "currency": currency if has_salary else None,
        "skills": rng.sample(_SKILLS, rng.randrange(2, 5)),
    }
    salary = (
        f"{fmt_money(rng, low, currency)} - {fmt_money(rng, high, currency)} per year" if has_salary else None
    )
    kind = {"full-time": "Full time", "part-time": "Part time", "contract": "Contract"}[
        gold["employment_type"]
    ]
    if style == "email":
        parts = [
            f"{gold['company_name']} is hiring {_article(gold['job_title'])} {gold['job_title']} "
            f"in {gold['location']}.",
            f"This is a {kind.lower()} position"
            + (" and you can work fully remote." if gold["remote"] else ", based in our office."),
            f"You should be comfortable with {', '.join(gold['skills'][:-1])} and {gold['skills'][-1]}.",
        ]
        parts.append(f"We pay {salary}." if salary else "Pay is competitive and depends on experience.")
        return " ".join(parts), gold
    lines = [
        ("Role", gold["job_title"]),
        ("Company", gold["company_name"]),
        ("Location", gold["location"] + (" (remote OK)" if gold["remote"] else "")),
        ("Type", kind),
        ("Remote", "yes" if gold["remote"] else "no"),
        ("Skills", ", ".join(gold["skills"])),
    ]
    if salary:
        lines.append(("Salary", salary))
    if style == "scan":
        return _scan(rng, "job posting", lines), gold
    return _form(lines), gold


_ISSUES = {
    "billing": "I was charged twice for the {p} this month.",
    "delivery": "My {p} still has not arrived and the tracking page has not moved for a week.",
    "login": "I cannot log in to the {p}; it says my password is wrong after a reset.",
    "defect": "The {p} stopped working after two days and will not switch on.",
    "other": "Could you tell me whether the {p} comes in a second colour?",
}
_SEVERITY_WORDS = {
    "low": "No rush on this.",
    "medium": "Please look into it this week.",
    "high": "This is blocking my work.",
    "urgent": "URGENT: I need this fixed today.",
}


def _ticket(rng: random.Random, style: str) -> tuple[str, dict]:
    category = rng.choice(list(_ISSUES))
    product = rng.choice(_PRODUCTS)
    refund = category in ("billing", "defect", "delivery") and rng.random() < 0.6
    opened = _date(rng)
    gold = {
        "ticket_id": _code(rng, "TCK-", 5),
        "account_id": _code(rng, "ACC-", 5),
        "product": product,
        "issue_category": category,
        "severity": rng.choice(list(_SEVERITY_WORDS)),
        "opened_on": opened.isoformat(),
        "order_number": _code(rng, "ORD-", 6) if rng.random() < 0.6 else None,
        "refund_requested": refund,
    }
    issue = _ISSUES[category].format(p=product)
    ask = "I would like a refund." if refund else "Please advise."
    if style == "email":
        parts = [
            f"[{gold['ticket_id']}] received {fmt_date(rng, opened)}",
            f"Hi, this is account {gold['account_id']}.",
            issue,
        ]
        if gold["order_number"]:
            parts.append(f"The order was {gold['order_number']}.")
        parts += [_SEVERITY_WORDS[gold["severity"]], ask]
        return "\n".join(parts[:1]) + "\n" + " ".join(parts[1:]), gold
    lines = [
        ("Ticket", gold["ticket_id"]),
        ("Opened", fmt_date(rng, opened)),
        ("Account", gold["account_id"]),
        ("Product", product),
        ("Priority", gold["severity"].capitalize()),
    ]
    if gold["order_number"]:
        lines.append(("Order", gold["order_number"]))
    lines.append(("Message", f"{issue} {ask}"))
    if style == "scan":
        return _scan(rng, "support ticket", lines), gold
    return _form(lines), gold


_RENDER = {"invoice": _invoice, "shipping_notice": _shipping, "job_post": _job, "support_ticket": _ticket}


def generate(n: int = 200, seed: int = 7) -> list[Document]:
    """`n` documents, cycling through the four types and three styles."""
    rng = random.Random(seed)
    docs = []
    for i in range(n):
        doc_type = DOC_TYPES[i % len(DOC_TYPES)]
        style = STYLES[(i // len(DOC_TYPES)) % len(STYLES)]
        text, gold = _RENDER[doc_type](rng, style)
        docs.append(Document(f"{doc_type[:3]}-{i:04d}", doc_type, style, text, gold))
    return docs


def write_jsonl(docs: list[Document], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        for doc in docs:
            fh.write(doc.to_json() + "\n")


def read_jsonl(path: Path) -> list[Document]:
    with path.open(encoding="utf-8") as fh:
        return [Document.from_json(line) for line in fh if line.strip()]
