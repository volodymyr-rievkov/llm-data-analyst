import copy
from typing import Any

from llm_data_analyst.backend.domain.models import AssistantTurn
from llm_data_analyst.backend.llm.client import LLMMessage


class ScriptedLLM:
    """An LLMClient that replays a script and records what it was sent (snapshots, not live lists)."""

    def __init__(self, script: list[AssistantTurn | Exception]) -> None:
        self._script = list(script)
        self.messages: list[list[LLMMessage]] = []
        self.tools: list[list[dict[str, Any]]] = []
        self.api_keys: list[str] = []

    async def complete(self, messages: list[LLMMessage], tools: list[dict[str, Any]], *, api_key: str) -> AssistantTurn:
        self.messages.append(copy.deepcopy(messages))
        self.tools.append(tools)
        self.api_keys.append(api_key)
        if not self._script:
            msg = "ScriptedLLM script is exhausted"
            raise AssertionError(msg)
        item = self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
