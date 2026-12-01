"""The port the agent depends on, so the provider can change without touching it."""

from typing import Any, Protocol

from llm_data_analyst.backend.domain.models import AssistantTurn

LLMMessage = dict[str, Any]


class LLMClient(Protocol):
    async def complete(self, messages: list[LLMMessage], tools: list[dict[str, Any]], *, api_key: str) -> AssistantTurn:
        """Return the model's next turn; raise an `AnalystError` subclass on any failure."""
        ...
