"""Getting a JSON object out of a reply: the strict way and the scraping way.

`parse_strict` is what JSON mode and schema-constrained output allow you to do: the whole reply must
be one JSON object. `scrape` is what people write when the reply is free text: look inside code
fences, cut from the first `{` to the last `}`, drop trailing commas, and if all else fails read
`key: value` lines. Scraping rescues many replies. It also hides problems, because a half-read reply
still produces a dict. Each result records the signs it saw, so the report can count them.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

_FENCE = re.compile(r"```[a-zA-Z]*\s*\n?(.*?)```", re.S)
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")
_KV = re.compile(r"""^\s*["']?([A-Za-z_][A-Za-z0-9_]*)["']?\s*[:=]\s*(.*?)\s*,?\s*$""")
_NULLS = {"", "null", "none", "n/a", "not stated", "-"}


@dataclass(frozen=True)
class ParseResult:
    value: dict | None
    error: str | None = None
    signs: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.value is not None


def parse_strict(text: str) -> ParseResult:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        return ParseResult(None, f"{exc.msg} at character {exc.pos}")
    if not isinstance(value, dict):
        return ParseResult(None, f"got a JSON {type(value).__name__}, not an object")
    return ParseResult(value)


def _kv_value(raw: str) -> str | None:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        raw = raw[1:-1]
    return None if raw.strip().casefold() in _NULLS else raw


def scrape(text: str, fields: list[str]) -> ParseResult:
    """Best-effort JSON from a free-text reply. `fields` limits the `key: value` fallback."""
    signs: list[str] = []
    body = text
    if m := _FENCE.search(body):
        signs.append("fence")
        if text[: m.start()].strip() or text[m.end() :].strip():
            signs.append("prose")
        body = m[1]
    start, end = body.find("{"), body.rfind("}")
    if start != -1 and end > start:
        if "fence" not in signs and (body[:start].strip() or body[end + 1 :].strip()):
            signs.append("prose")
        candidate = body[start : end + 1]
        result = parse_strict(candidate)
        if result.ok:
            return ParseResult(result.value, None, tuple(signs))
        fixed = _TRAILING_COMMA.sub(r"\1", candidate)
        if fixed != candidate:
            result = parse_strict(fixed)
            if result.ok:
                return ParseResult(result.value, None, (*signs, "trailing_comma"))
    wanted = set(fields)
    found: dict = {}
    for line in body.splitlines():
        m = _KV.match(line)
        if m and m[1] in wanted and m[1] not in found:
            found[m[1]] = _kv_value(m[2])
    if found:
        return ParseResult(found, None, (*signs, "kv_lines"))
    return ParseResult(None, "no JSON object and no field lines found", tuple(signs))
