"""The four target schemas, as Pydantic models.

Each model forbids extra keys, so a hallucinated field is a validation error. Dates must be ISO
8601 (`2026-03-14`). Money is a plain number in the document's currency, never a string such as
"1,200.00".

`FIELD_KINDS` tells the scorer how to compare each field (see `normalise.py`).
"""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Invoice(_Strict):
    invoice_number: str = Field(description="Invoice identifier as printed, e.g. INV-20431")
    vendor_name: str = Field(description="Name of the business that issued the invoice")
    invoice_date: dt.date = Field(description="Date the invoice was issued, ISO 8601")
    due_date: dt.date | None = Field(default=None, description="Payment due date, ISO 8601")
    currency: Literal["USD", "EUR", "GBP", "INR"] = Field(description="ISO 4217 currency code")
    subtotal: float = Field(description="Amount before tax, as a number")
    tax: float | None = Field(default=None, description="Tax amount, as a number")
    total: float = Field(description="Amount due including tax, as a number")
    po_number: str | None = Field(default=None, description="Purchase order number, if quoted")


class ShippingNotice(_Strict):
    tracking_number: str = Field(description="Carrier tracking number")
    carrier: str = Field(description="Name of the carrier")
    ship_date: dt.date = Field(description="Date the parcel left, ISO 8601")
    estimated_delivery: dt.date | None = Field(default=None, description="Expected delivery, ISO 8601")
    origin_city: str = Field(description="City the parcel left from")
    destination_city: str = Field(description="City the parcel is going to")
    weight_kg: float = Field(description="Total weight in kilograms, as a number")
    package_count: int = Field(description="Number of packages")


class EmploymentType(StrEnum):
    full_time = "full-time"
    part_time = "part-time"
    contract = "contract"


class JobPost(_Strict):
    job_title: str = Field(description="Title of the role")
    company_name: str = Field(description="Hiring organisation")
    location: str = Field(description="City of the role")
    employment_type: EmploymentType = Field(description="full-time, part-time or contract")
    remote: bool = Field(description="True if the role can be done fully remotely")
    salary_min: float | None = Field(default=None, description="Lower end of the yearly salary band")
    salary_max: float | None = Field(default=None, description="Upper end of the yearly salary band")
    currency: Literal["USD", "EUR", "GBP", "INR"] | None = Field(default=None, description="Salary currency")
    skills: list[str] = Field(description="Required skills, one short name each")


class Severity(StrEnum):
    low = "low"
    medium = "medium"
    high = "high"
    urgent = "urgent"


class IssueCategory(StrEnum):
    billing = "billing"
    delivery = "delivery"
    login = "login"
    defect = "defect"
    other = "other"


class SupportTicket(_Strict):
    ticket_id: str = Field(description="Ticket identifier, e.g. TCK-88213")
    account_id: str = Field(description="Account identifier of the person writing in")
    product: str = Field(description="Product the ticket is about")
    issue_category: IssueCategory = Field(description="billing, delivery, login, defect or other")
    severity: Severity = Field(description="low, medium, high or urgent")
    opened_on: dt.date = Field(description="Date the ticket was written, ISO 8601")
    order_number: str | None = Field(default=None, description="Order number, if quoted")
    refund_requested: bool = Field(description="True if the writer asks for money back")


SCHEMAS: dict[str, type[BaseModel]] = {
    "invoice": Invoice,
    "shipping_notice": ShippingNotice,
    "job_post": JobPost,
    "support_ticket": SupportTicket,
}

# How each field is compared. Kinds: id, text, code, date, money, number, int, bool, enum, list.
FIELD_KINDS: dict[str, dict[str, str]] = {
    "invoice": {
        "invoice_number": "id",
        "vendor_name": "text",
        "invoice_date": "date",
        "due_date": "date",
        "currency": "code",
        "subtotal": "money",
        "tax": "money",
        "total": "money",
        "po_number": "id",
    },
    "shipping_notice": {
        "tracking_number": "id",
        "carrier": "text",
        "ship_date": "date",
        "estimated_delivery": "date",
        "origin_city": "text",
        "destination_city": "text",
        "weight_kg": "number",
        "package_count": "int",
    },
    "job_post": {
        "job_title": "text",
        "company_name": "text",
        "location": "text",
        "employment_type": "enum",
        "remote": "bool",
        "salary_min": "money",
        "salary_max": "money",
        "currency": "code",
        "skills": "list",
    },
    "support_ticket": {
        "ticket_id": "id",
        "account_id": "id",
        "product": "text",
        "issue_category": "enum",
        "severity": "enum",
        "opened_on": "date",
        "order_number": "id",
        "refund_requested": "bool",
    },
}


def required_fields(doc_type: str) -> list[str]:
    model = SCHEMAS[doc_type]
    return [name for name, info in model.model_fields.items() if info.is_required()]


def json_schema(doc_type: str) -> dict:
    """The JSON Schema a schema-constrained request sends."""
    return SCHEMAS[doc_type].model_json_schema()


def validate(doc_type: str, obj: object) -> list[dict]:
    """Return Pydantic's error list for `obj`, or [] if it is valid."""
    try:
        SCHEMAS[doc_type].model_validate(obj)
    except ValidationError as exc:
        return [
            {
                "loc": ".".join(str(p) for p in err["loc"]),
                "type": err["type"],
                "msg": err["msg"],
                "null": err.get("input", "") is None,  # a required field given as null
            }
            for err in exc.errors(include_url=False)
        ]
    return []
