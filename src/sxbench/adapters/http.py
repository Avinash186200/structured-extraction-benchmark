"""Optional adapter for a real model behind an HTTP chat-completions endpoint.

Many hosted APIs and local inference servers accept the same request shape:
`POST {base_url}/chat/completions` with `model`, `messages`, `max_tokens` and an optional
`response_format`. This adapter speaks that shape and nothing else. It is not run in CI and no
numbers in this repo come from it.

- Install the extra: `pip install -e ".[http]"` (adds httpx).
- The API key is read from an environment variable (default `SXBENCH_API_KEY`) when the adapter
  is built. It is never written to disk, never logged, and never put in a run record.
- A local server that needs no key: pass `api_key_env=None`.

Providers differ in which `response_format` values they accept and how strictly they enforce a
schema. Some strict modes also reject schemas with optional fields, which ours have; so
`strict_schema` is off by default. Check yours, and say which settings you used when you report
numbers.
"""

from __future__ import annotations

import os
import time

from ..tokens import count_tokens
from .base import Reply, Request

DEFAULT_KEY_ENV = "SXBENCH_API_KEY"


class HttpChatAdapter:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key_env: str | None = DEFAULT_KEY_ENV,
        timeout_s: float = 60.0,
        strict_schema: bool = False,
        transport=None,  # an httpx transport; tests pass httpx.MockTransport so nothing leaves the machine
    ) -> None:
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise RuntimeError('the http adapter needs httpx: pip install -e ".[http]"') from exc
        headers = {"Content-Type": "application/json"}
        if api_key_env is not None:
            key = os.environ.get(api_key_env)
            if not key:
                raise RuntimeError(f"set the {api_key_env} environment variable to your API key")
            headers["Authorization"] = f"Bearer {key}"
        self.name = f"http:{model}"
        self.model = model
        self.strict_schema = strict_schema
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport
        )

    def body(self, request: Request) -> dict:
        """The JSON body sent for `request`. Public so it can be tested without a network."""
        body: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "max_tokens": request.max_output_tokens,
            "temperature": 0,
        }
        if request.response_format == "json":
            body["response_format"] = {"type": "json_object"}
        elif request.response_format == "json_schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "schema": request.schema,
                    "strict": self.strict_schema,
                },
            }
        return body

    def complete(self, request: Request) -> Reply:
        start = time.perf_counter()
        response = self._client.post("/chat/completions", json=self.body(request))
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        response.raise_for_status()
        data = response.json()
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
        usage = data.get("usage") or {}
        input_tokens = usage.get("prompt_tokens")
        if input_tokens is None:
            input_tokens = sum(count_tokens(m.content) for m in request.messages)
        output_tokens = usage.get("completion_tokens")
        if output_tokens is None:
            output_tokens = count_tokens(text)
        return Reply(
            text,
            int(input_tokens),
            int(output_tokens),
            latency_ms,
            choice.get("finish_reason") == "length",
            {"usage_reported": bool(usage)},
        )

    def close(self) -> None:
        self._client.close()
