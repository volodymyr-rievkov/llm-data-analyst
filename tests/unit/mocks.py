import asyncio
from typing import Any

from llm_data_analyst.backend.domain.models import AssistantTurn
from llm_data_analyst.backend.llm.client import LLMMessage
from tests.shared.scripted_llm import ScriptedLLM


class FakeClock:
    """A clock tests move by hand, so nothing ever sleeps."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class SlowCallLLM(ScriptedLLM):
    """A ScriptedLLM that sleeps before one given call (0-based), to test deadlines."""

    def __init__(self, script: list[AssistantTurn | Exception], *, slow_call: int, delay_s: float = 5) -> None:
        super().__init__(script)
        self._slow_call = slow_call
        self._delay_s = delay_s
        self.calls = 0

    async def complete(self, messages: list[LLMMessage], tools: list[dict[str, Any]], *, api_key: str) -> AssistantTurn:
        self.calls += 1
        if self.calls - 1 == self._slow_call:
            await asyncio.sleep(self._delay_s)
        return await super().complete(messages, tools, api_key=api_key)
