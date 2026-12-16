"""The vendor-neutral adapter contract.

A strategy builds a `Request` and gets back a `Reply`. It never sees which model answered. To add a
model, write a class with a `name` and a `complete(request) -> Reply` method. See
docs/your-own-model.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

ResponseFormat = Literal["text", "json", "json_schema"]


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class Request:
    messages: tuple[Message, ...]
    response_format: ResponseFormat = "text"
    schema: dict | None = None  # JSON Schema; required when response_format is "json_schema"
    schema_name: str = "extraction"
    max_output_tokens: int = 600

    def __post_init__(self) -> None:
        if self.response_format == "json_schema" and self.schema is None:
            raise ValueError("a json_schema request needs a schema")
        if not self.messages:
            raise ValueError("a request needs at least one message")


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    truncated: bool = False  # the model stopped at max_output_tokens
    meta: dict = field(default_factory=dict)


@runtime_checkable
class ModelAdapter(Protocol):
    name: str

    def complete(self, request: Request) -> Reply: ...
