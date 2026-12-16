"""Prompt text for each strategy. Kept in one place so the strategies differ only where intended."""

from __future__ import annotations

import re

from .schemas import FIELD_KINDS, required_fields

DOC_OPEN = "<document>"
DOC_CLOSE = "</document>"

SYSTEM = (
    "You extract facts from business documents. Use only what the document states. "
    "Never guess a value that is not there."
)

_LABELS = {
    "invoice": "an invoice",
    "shipping_notice": "a shipping notice",
    "job_post": "a job post",
    "support_ticket": "a support ticket",
}


def _wrap(text: str) -> str:
    return f"{DOC_OPEN}\n{text}\n{DOC_CLOSE}"


def _field_lines(doc_type: str) -> str:
    required = set(required_fields(doc_type))
    return "\n".join(
        f"- {name}" + ("" if name in required else " (may be absent)") for name in FIELD_KINDS[doc_type]
    )


def free_text_prompt(doc_type: str, text: str) -> str:
    return (
        f"The document below is {_LABELS[doc_type]}. Give the value of each of these fields. "
        f"Write null for a field the document does not state.\n\n{_field_lines(doc_type)}\n\n{_wrap(text)}"
    )


def json_mode_prompt(doc_type: str, text: str) -> str:
    return (
        f"The document below is {_LABELS[doc_type]}. Reply with one JSON object that has these keys, "
        f"and use null for a field the document does not state.\n\n{_field_lines(doc_type)}\n\n{_wrap(text)}"
    )


def schema_prompt(doc_type: str, text: str) -> str:
    return (
        f"The document below is {_LABELS[doc_type]}. Reply with one JSON object that matches the "
        f"JSON Schema you were given. Use null for an optional field the document does not state.\n\n"
        f"{_wrap(text)}"
    )


def repair_prompt(problems: list[str]) -> str:
    listed = "\n".join(f"- {p}" for p in problems)
    return (
        "Your reply could not be accepted:\n"
        f"{listed}\n"
        "Reply again with the corrected JSON object only. Keep every value that was right."
    )


def document_from_prompt(prompt: str) -> str | None:
    """The document text inside a prompt built here, or None."""
    m = re.search(re.escape(DOC_OPEN) + r"\n(.*)\n" + re.escape(DOC_CLOSE), prompt, flags=re.S)
    return m[1] if m else None
