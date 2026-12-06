from .base import LLMProvider, LLMTurn, ProviderError, ToolCall


def make_provider(settings) -> LLMProvider:
    if settings.llm_provider == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(api_key=settings.anthropic_api_key, model=settings.anthropic_model)
    from .mock import ScriptedMockProvider

    return ScriptedMockProvider()


__all__ = ["LLMProvider", "LLMTurn", "ProviderError", "ToolCall", "make_provider"]
