import json
from typing import Any, Literal

from llm_data_analyst.backend.domain.models import (
    AgentResult,
    AssistantTurn,
    Chart,
    ChatMessage,
    StepRecord,
    ToolCall,
)


class ChatMessageFactory:
    @staticmethod
    def build(role: Literal["user", "assistant"] = "user", content: str = "How many rows are there?") -> ChatMessage:
        return ChatMessage(role=role, content=content)


class ToolCallFactory:
    @staticmethod
    def build(
        name: str = "preview_rows",
        arguments: dict[str, Any] | str | None = None,
        id: str = "call_1",  # noqa: A002
    ) -> ToolCall:
        """`arguments` may be a dict (sent as JSON) or a raw string (to model bad JSON)."""
        raw = arguments if isinstance(arguments, str) else json.dumps(arguments or {})
        return ToolCall(id=id, name=name, arguments=raw)


class AssistantTurnFactory:
    @staticmethod
    def text(content: str | None = "There are 8 rows.") -> AssistantTurn:
        return AssistantTurn(content=content)

    @staticmethod
    def calls(*calls: ToolCall, content: str | None = None) -> AssistantTurn:
        return AssistantTurn(content=content, tool_calls=list(calls))


class AgentResultFactory:
    @staticmethod
    def build(answer: str = "There are 8 rows.", *, with_chart: bool = False) -> AgentResult:
        steps = [StepRecord(tool="preview_rows", args={"a": 1}, summary="5 columns", is_error=False)]
        charts = [Chart(id=1, title="Sales", png=b"\x89PNG-bytes")] if with_chart else []
        return AgentResult(answer=answer, steps=steps, charts=charts)
