"""The adapter contract, and the HTTP adapter against a fake transport (no network)."""

import json

import pytest

from sxbench.adapters.base import Message, ModelAdapter, Reply, Request

httpx = pytest.importorskip("httpx")
from sxbench.adapters.http import HttpChatAdapter  # noqa: E402

SCHEMA = {"type": "object", "properties": {"a": {"type": "integer"}}}


def test_request_needs_messages_and_a_schema_for_schema_mode():
    with pytest.raises(ValueError):
        Request((), "text")
    with pytest.raises(ValueError):
        Request((Message("user", "x"),), "json_schema")


def test_any_object_with_name_and_complete_is_an_adapter():
    class Mine:
        name = "mine"

        def complete(self, request):
            return Reply("{}", 1, 1, 0.0)

    assert isinstance(Mine(), ModelAdapter)
    assert not isinstance(object(), ModelAdapter)


def _transport(captured, payload):
    def handler(request):
        captured.append(request)
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(handler)


OK = {
    "choices": [{"message": {"content": '{"a": 1}'}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 42, "completion_tokens": 7},
}


def test_sends_the_key_from_the_environment(monkeypatch):
    monkeypatch.setenv("SXBENCH_TEST_KEY", "fake-key-for-test")
    captured = []
    adapter = HttpChatAdapter(
        "https://llm.example/v1/", "m1", api_key_env="SXBENCH_TEST_KEY", transport=_transport(captured, OK)
    )
    reply = adapter.complete(Request((Message("user", "hi"),), "text"))
    sent = captured[0]
    assert str(sent.url) == "https://llm.example/v1/chat/completions"
    assert sent.headers["authorization"] == "Bearer fake-key-for-test"
    assert reply == Reply('{"a": 1}', 42, 7, reply.latency_ms, False, {"usage_reported": True})
    assert adapter.name == "http:m1"


def test_missing_key_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("SXBENCH_TEST_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SXBENCH_TEST_KEY"):
        HttpChatAdapter("https://llm.example/v1", "m1", api_key_env="SXBENCH_TEST_KEY")


def test_no_key_mode_sends_no_authorization_header():
    captured = []
    adapter = HttpChatAdapter(
        "http://localhost:8000/v1", "m1", api_key_env=None, transport=_transport(captured, OK)
    )
    adapter.complete(Request((Message("user", "hi"),), "text"))
    assert "authorization" not in captured[0].headers


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("text", None),
        ("json", {"type": "json_object"}),
        (
            "json_schema",
            {"type": "json_schema", "json_schema": {"name": "invoice", "schema": SCHEMA, "strict": False}},
        ),
    ],
)
def test_body_maps_response_formats(fmt, expected):
    adapter = HttpChatAdapter("http://localhost/v1", "m1", api_key_env=None)
    schema = SCHEMA if fmt == "json_schema" else None
    body = adapter.body(Request((Message("system", "s"), Message("user", "u")), fmt, schema, "invoice", 300))
    assert body.get("response_format") == expected
    assert body["messages"] == [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    assert body["max_tokens"] == 300 and body["temperature"] == 0


def test_strict_schema_flag():
    adapter = HttpChatAdapter("http://localhost/v1", "m1", api_key_env=None, strict_schema=True)
    body = adapter.body(Request((Message("user", "u"),), "json_schema", SCHEMA))
    assert body["response_format"]["json_schema"]["strict"] is True


def test_truncation_and_missing_usage():
    payload = {"choices": [{"message": {"content": '{"a": '}, "finish_reason": "length"}]}
    adapter = HttpChatAdapter(
        "http://localhost/v1", "m1", api_key_env=None, transport=_transport([], payload)
    )
    reply = adapter.complete(Request((Message("user", "12345678"),), "json"))
    assert reply.truncated
    assert reply.input_tokens == 2 and reply.output_tokens == 2  # counted locally
    assert reply.meta == {"usage_reported": False}


def test_http_errors_are_raised():
    def handler(request):
        return httpx.Response(500, json={"error": "boom"})

    adapter = HttpChatAdapter(
        "http://localhost/v1", "m1", api_key_env=None, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(httpx.HTTPStatusError):
        adapter.complete(Request((Message("user", "x"),), "text"))


def test_the_key_never_reaches_the_reply(monkeypatch):
    monkeypatch.setenv("SXBENCH_TEST_KEY", "fake-key-for-test")
    adapter = HttpChatAdapter(
        "https://llm.example/v1", "m1", api_key_env="SXBENCH_TEST_KEY", transport=_transport([], OK)
    )
    reply = adapter.complete(Request((Message("user", "hi"),), "text"))
    assert "fake-key-for-test" not in json.dumps(reply.__dict__)
