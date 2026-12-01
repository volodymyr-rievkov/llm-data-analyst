"""The agent loop: ask the model, run the tools it calls, repeat until it answers."""

import asyncio
import dataclasses
import json
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from llm_data_analyst.backend.agent.language import match_language
from llm_data_analyst.backend.agent.prompts import (
    INVALID_ARGUMENTS_SUMMARY,
    INVALID_ARGUMENTS_TEXT,
    MALFORMED_CALL_TEXT,
    STEP_LIMIT_ANSWER,
    TOOL_LIMIT_TEXT,
    build_system_prompt,
)
from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.summary import describe_dataset
from llm_data_analyst.backend.domain.errors import AgentTimeoutError, MalformedToolCallError, ProviderError
from llm_data_analyst.backend.domain.models import (
    AgentResult,
    AssistantTurn,
    Chart,
    ChatMessage,
    StepRecord,
    ToolCall,
    ToolContext,
)
from llm_data_analyst.backend.llm.client import LLMClient, LLMMessage
from llm_data_analyst.backend.tools.registry import execute, tool_schemas


@dataclass
class _Run:
    """The mutable state of one question."""

    messages: list[LLMMessage]
    ctx: ToolContext
    steps: list[StepRecord] = field(default_factory=list)
    charts: list[Chart] = field(default_factory=list)


async def run_agent(
    llm: LLMClient, api_key: str, df: pd.DataFrame, conversation: list[ChatMessage], settings: Settings
) -> AgentResult:
    deadline = asyncio.get_running_loop().time() + settings.agent_timeout_s
    try:
        async with asyncio.timeout_at(deadline):
            result = await _run(llm, api_key, df, conversation, settings)
    except TimeoutError as exc:
        raise AgentTimeoutError from exc
    if not settings.answer_language_check:
        return result
    answer = await _checked(llm, api_key, conversation[-1].content, result.answer, deadline)
    return AgentResult(answer=answer, steps=result.steps, charts=result.charts)


async def _checked(llm: LLMClient, api_key: str, question: str, answer: str, deadline: float) -> str:
    """The answer in the question's language; the unchecked answer when the check runs out of time."""
    try:
        async with asyncio.timeout_at(deadline):
            return await match_language(llm, api_key, question, answer)
    except TimeoutError:
        return answer


async def _run(
    llm: LLMClient, api_key: str, df: pd.DataFrame, conversation: list[ChatMessage], settings: Settings
) -> AgentResult:
    info = describe_dataset(df)
    system = {"role": "system", "content": build_system_prompt(info.rows, info.columns)}
    history = [{"role": m.role, "content": m.content} for m in conversation]
    run = _Run(messages=[system, *history], ctx=ToolContext(df=df, settings=settings))
    tools = tool_schemas()
    for _ in range(settings.max_steps):
        answer = await _run_step(llm, api_key, run, tools, settings)
        if answer is not None:
            return AgentResult(answer=answer, steps=run.steps, charts=run.charts)
    return _limit_reached_result(run, settings)


def _limit_reached_result(run: _Run, settings: Settings) -> AgentResult:
    answer = STEP_LIMIT_ANSWER.format(steps=settings.max_steps)
    return AgentResult(answer=answer, steps=run.steps, charts=run.charts)


async def _run_step(
    llm: LLMClient, api_key: str, run: _Run, tools: list[dict[str, Any]], settings: Settings
) -> str | None:
    """One model call. Returns the final answer, or None when the loop should go on."""
    try:
        turn = await llm.complete(run.messages, tools, api_key=api_key)
    except MalformedToolCallError:
        run.messages.append({"role": "user", "content": MALFORMED_CALL_TEXT})
        return None
    if not turn.tool_calls:
        return _final_answer(turn)
    run.messages.append(_assistant_message(turn))
    handled = turn.tool_calls[: settings.max_tool_calls_per_step]
    skipped = turn.tool_calls[settings.max_tool_calls_per_step :]
    for call in handled:
        await _run_tool_call(call, run)
    for call in skipped:
        run.messages.append(_tool_message(call, TOOL_LIMIT_TEXT))
    return None


def _final_answer(turn: AssistantTurn) -> str:
    answer = (turn.content or "").strip()
    if not answer:
        raise ProviderError
    return answer


def _assistant_message(turn: AssistantTurn) -> LLMMessage:
    calls = [
        {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
        for c in turn.tool_calls
    ]
    return {"role": "assistant", "content": turn.content, "tool_calls": calls}


def _tool_message(call: ToolCall, content: str) -> LLMMessage:
    return {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": content}


def _parse_arguments(raw: str) -> dict[str, Any] | None:
    """The arguments as a dict, or None when they are not a JSON object."""
    try:
        args = json.loads(raw)
    except ValueError:
        return None
    return args if isinstance(args, dict) else None


async def _run_tool_call(call: ToolCall, run: _Run) -> None:
    args = _parse_arguments(call.arguments)
    if args is None:
        run.messages.append(_tool_message(call, INVALID_ARGUMENTS_TEXT))
        run.steps.append(StepRecord(call.name, {}, INVALID_ARGUMENTS_SUMMARY, is_error=True))
        return
    output = await asyncio.to_thread(execute, call.name, args, run.ctx)
    run.messages.append(_tool_message(call, output.text))
    run.steps.append(StepRecord(call.name, args, output.summary, output.is_error))
    run.charts.extend(output.charts)
    run.ctx = dataclasses.replace(run.ctx, chart_count=run.ctx.chart_count + len(output.charts))
