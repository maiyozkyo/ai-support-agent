"""LLM provider interface.

Both providers speak the Anthropic Messages "content block" shape, so the agent
loop is identical whether it runs against the offline mock or the real API.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(RuntimeError):
    pass


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMTurn:
    text: str | None
    tool_calls: list[ToolCall]
    content: list[dict[str, Any]] = field(default_factory=list)  # raw assistant blocks


class LLMProvider(Protocol):
    name: str

    def generate(self, system: str, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMTurn: ...
