import json

import httpx
import pytest

from app.providers import ProviderError
from app.providers.anthropic_provider import AnthropicProvider
from app.tools import tool_schemas


def fake_client(captured):
    def handler(request: httpx.Request):
        captured["headers"], captured["body"] = request.headers, json.loads(request.content)
        return httpx.Response(200, json={"content": [
            {"type": "text", "text": "Checking."},
            {"type": "tool_use", "id": "toolu_1", "name": "lookup_order", "input": {"order_id": "ORD-1001"}}]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_anthropic_request_and_parse_use_tool_use_format():
    cap = {}
    p = AnthropicProvider("test-key-not-real", "claude-sonnet-5-5", client=fake_client(cap))
    turn = p.generate("sys", [{"role": "user", "content": "hi"}], tool_schemas())
    assert cap["body"]["model"] == "claude-sonnet-5-5" and cap["body"]["tools"][0]["input_schema"]["type"] == "object"
    assert cap["headers"]["anthropic-version"] == "2023-06-01" and "x-api-key" in cap["headers"]
    assert turn.tool_calls[0].name == "lookup_order" and turn.tool_calls[0].input == {"order_id": "ORD-1001"}


def test_anthropic_requires_key_and_reports_http_errors():
    with pytest.raises(ProviderError):
        AnthropicProvider("", "m")
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(ProviderError, match="500"):
        AnthropicProvider("k", "m", client=client).generate("s", [], [])
