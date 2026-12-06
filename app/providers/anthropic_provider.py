"""Anthropic Messages API provider (tool use).

Wired to the documented request/response format (POST /v1/messages with `tools`,
`tool_use` and `tool_result` content blocks). It needs ANTHROPIC_API_KEY and has
not been run live in this demo: verify with your own key before relying on it.
The key is read from the environment only and is never logged.
"""
from __future__ import annotations

from typing import Any

import httpx

from .base import LLMTurn, ProviderError, ToolCall

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None, max_tokens: int = 1024):
        if not api_key:
            raise ProviderError("ANTHROPIC_API_KEY is not set")
        self._api_key = api_key
        self.model = model
        self.max_tokens = max_tokens
        self._client = client or httpx.Client(timeout=30)

    def build_request(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": system,
            "messages": messages,
            "tools": tools,
            "tool_choice": {"type": "auto"},
        }

    def generate(self, system, messages, tools) -> LLMTurn:
        headers = {"x-api-key": self._api_key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        try:
            resp = self._client.post(API_URL, headers=headers, json=self.build_request(system, messages, tools))
        except httpx.HTTPError as exc:
            raise ProviderError(f"request failed: {type(exc).__name__}") from exc
        if resp.status_code != 200:
            raise ProviderError(f"Anthropic API returned HTTP {resp.status_code}")
        return self.parse_response(resp.json())

    @staticmethod
    def parse_response(data: dict[str, Any]) -> LLMTurn:
        blocks = data.get("content", [])
        text = " ".join(b["text"] for b in blocks if b.get("type") == "text") or None
        calls = [ToolCall(id=b["id"], name=b["name"], input=b.get("input", {})) for b in blocks if b.get("type") == "tool_use"]
        return LLMTurn(text=text, tool_calls=calls, content=blocks)
