import asyncio
import time
from typing import Any

import pandas as pd
import pytest
from pytest_mock import MockerFixture

from llm_data_analyst.backend.agent import loop
from llm_data_analyst.backend.agent.language import LANGUAGE_CHECK_PROMPT
from llm_data_analyst.backend.agent.loop import run_agent
from llm_data_analyst.backend.agent.prompts import (
    INVALID_ARGUMENTS_SUMMARY,
    INVALID_ARGUMENTS_TEXT,
    MALFORMED_CALL_TEXT,
    STEP_LIMIT_ANSWER,
    TOOL_LIMIT_TEXT,
    build_system_prompt,
)
from llm_data_analyst.backend.data.summary import describe_dataset
from llm_data_analyst.backend.delimiters import ANSWER_CLOSE, ANSWER_OPEN, DATA_OPEN, QUESTION_CLOSE, QUESTION_OPEN
from llm_data_analyst.backend.domain.errors import (
    AgentTimeoutError,
    InvalidApiKeyError,
    MalformedToolCallError,
    ProviderError,
    ProviderTimeoutError,
    RateLimitedError,
)
from llm_data_analyst.backend.domain.models import AgentResult, Chart, ToolOutput
from llm_data_analyst.backend.tools.registry import tool_schemas
from tests.shared.factories.chat import AssistantTurnFactory, ChatMessageFactory, ToolCallFactory
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import DataFrameFactory
from tests.shared.scripted_llm import ScriptedLLM
from tests.unit.mocks import SlowCallLLM

API_KEY = "test-key"
TOOL_CALL = ToolCallFactory.build("preview_rows", {})


def match_language_request(question: str, answer: str) -> list[dict[str, str]]:
    user = f"{QUESTION_OPEN}\n{question}\n{QUESTION_CLOSE}\n{ANSWER_OPEN}\n{answer}\n{ANSWER_CLOSE}"
    return [{"role": "system", "content": LANGUAGE_CHECK_PROMPT}, {"role": "user", "content": user}]


async def ask(llm: Any, df: pd.DataFrame | None = None, **settings: Any) -> AgentResult:
    frame = DataFrameFactory.sales() if df is None else df
    conversation = [ChatMessageFactory.build()]
    return await run_agent(llm, API_KEY, frame, conversation, SettingsFactory.build(**settings))


async def test_direct_answer_takes_one_step_and_is_stripped() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.text("  Eight rows.\n")])

    result = await ask(llm)

    assert result == AgentResult(answer="Eight rows.", steps=[], charts=[])
    assert len(llm.messages) == 1


async def test_the_first_call_gets_the_system_prompt_the_conversation_the_tools_and_the_key() -> None:
    df = DataFrameFactory.sales()
    info = describe_dataset(df)
    llm = ScriptedLLM([AssistantTurnFactory.text()])

    await ask(llm, df)

    assert llm.messages[0] == [
        {"role": "system", "content": build_system_prompt(info.rows, info.columns)},
        {"role": "user", "content": ChatMessageFactory.build().content},
    ]
    assert llm.tools[0] == tool_schemas()
    assert llm.api_keys == [API_KEY]


async def test_a_tool_call_then_an_answer_records_the_step_and_feeds_the_result_back() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.calls(TOOL_CALL), AssistantTurnFactory.text("Done.")])

    result = await ask(llm)

    assert result.answer == "Done."
    assert [(s.tool, s.args, s.is_error) for s in result.steps] == [("preview_rows", {}, False)]
    assert result.steps[0].summary
    assistant, tool = llm.messages[1][2:4]
    assert assistant == {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": TOOL_CALL.id, "type": "function", "function": {"name": "preview_rows", "arguments": "{}"}}
        ],
    }
    assert tool["role"] == "tool"
    assert tool["tool_call_id"] == TOOL_CALL.id
    assert tool["name"] == "preview_rows"
    assert tool["content"].startswith(DATA_OPEN)


async def test_assistant_content_is_sent_back_as_given() -> None:
    turn = AssistantTurnFactory.calls(TOOL_CALL, content="Let me look.")
    llm = ScriptedLLM([turn, AssistantTurnFactory.text()])

    await ask(llm)

    assert llm.messages[1][2]["content"] == "Let me look."


async def test_several_tool_calls_in_one_reply_run_in_order() -> None:
    first = ToolCallFactory.build("describe_column", {"column": "qty"}, id="a")
    second = ToolCallFactory.build("preview_rows", {"n": 1}, id="b")
    llm = ScriptedLLM([AssistantTurnFactory.calls(first, second), AssistantTurnFactory.text()])

    result = await ask(llm)

    assert [s.tool for s in result.steps] == ["describe_column", "preview_rows"]
    tool_messages = llm.messages[1][3:]
    assert [(m["role"], m["tool_call_id"]) for m in tool_messages] == [("tool", "a"), ("tool", "b")]


async def test_a_tool_error_is_shown_to_the_model_and_it_can_retry() -> None:
    bad = ToolCallFactory.build("describe_column", {"column": "nope"}, id="bad")
    good = ToolCallFactory.build("describe_column", {"column": "qty"}, id="good")
    llm = ScriptedLLM(
        [AssistantTurnFactory.calls(bad), AssistantTurnFactory.calls(good), AssistantTurnFactory.text("ok")]
    )

    result = await ask(llm)

    assert [s.is_error for s in result.steps] == [True, False]
    assert llm.messages[1][3]["content"].startswith("error: ")
    assert result.answer == "ok"


@pytest.mark.parametrize("raw", ["{not json", "[1, 2]", '"text"', "3", "null", ""])
async def test_arguments_that_are_not_a_json_object_are_recorded_and_not_run(raw: str, mocker: MockerFixture) -> None:
    execute = mocker.patch.object(loop, "execute")
    call = ToolCallFactory.build("preview_rows", raw)
    llm = ScriptedLLM([AssistantTurnFactory.calls(call), AssistantTurnFactory.text()])

    result = await ask(llm)

    execute.assert_not_called()
    step = result.steps[0]
    assert (step.tool, step.args, step.summary, step.is_error) == ("preview_rows", {}, INVALID_ARGUMENTS_SUMMARY, True)
    assert llm.messages[1][3]["content"] == INVALID_ARGUMENTS_TEXT


async def test_an_unknown_tool_is_an_error_step_the_model_can_read() -> None:
    call = ToolCallFactory.build("drop_table", {})
    llm = ScriptedLLM([AssistantTurnFactory.calls(call), AssistantTurnFactory.text()])

    result = await ask(llm)

    assert [(s.tool, s.is_error) for s in result.steps] == [("drop_table", True)]
    assert "preview_rows" in llm.messages[1][3]["content"]


async def test_calls_over_the_per_reply_limit_get_the_limit_text_and_are_not_recorded() -> None:
    calls = [ToolCallFactory.build("preview_rows", {}, id=f"c{i}") for i in range(3)]
    llm = ScriptedLLM([AssistantTurnFactory.calls(*calls), AssistantTurnFactory.text()])

    result = await ask(llm, max_tool_calls_per_step=1)

    assert len(result.steps) == 1
    tool_messages = llm.messages[1][3:]
    assert [m["tool_call_id"] for m in tool_messages] == ["c0", "c1", "c2"]
    assert [m["content"] for m in tool_messages[1:]] == [TOOL_LIMIT_TEXT, TOOL_LIMIT_TEXT]
    assert tool_messages[0]["content"] != TOOL_LIMIT_TEXT


async def test_calls_exactly_at_the_limit_all_run() -> None:
    calls = [ToolCallFactory.build("preview_rows", {}, id=f"c{i}") for i in range(2)]
    llm = ScriptedLLM([AssistantTurnFactory.calls(*calls), AssistantTurnFactory.text()])

    result = await ask(llm, max_tool_calls_per_step=2)

    assert len(result.steps) == 2
    assert TOOL_LIMIT_TEXT not in [m["content"] for m in llm.messages[1]]


async def test_reaching_max_steps_gives_the_fixed_answer_and_keeps_steps() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.calls(TOOL_CALL)] * 2)

    result = await ask(llm, max_steps=2)

    assert result.answer == STEP_LIMIT_ANSWER.format(steps=2)
    assert len(result.steps) == 2
    assert len(llm.messages) == 2


@pytest.mark.parametrize("text", ["", "   \n", None])
async def test_an_empty_final_answer_is_a_provider_error(text: str | None) -> None:
    with pytest.raises(ProviderError):
        await ask(ScriptedLLM([AssistantTurnFactory.text(text)]))


async def test_a_malformed_call_adds_a_retry_message_and_the_loop_recovers() -> None:
    llm = ScriptedLLM([MalformedToolCallError(), AssistantTurnFactory.text("Recovered.")])

    result = await ask(llm)

    assert result.answer == "Recovered."
    assert result.steps == []
    assert llm.messages[1][-1] == {"role": "user", "content": MALFORMED_CALL_TEXT}
    assert len(llm.messages[1]) == len(llm.messages[0]) + 1


async def test_malformed_calls_until_the_steps_run_out_give_the_step_limit_answer() -> None:
    llm = ScriptedLLM([MalformedToolCallError(), MalformedToolCallError()])

    result = await ask(llm, max_steps=2)

    assert result.answer == STEP_LIMIT_ANSWER.format(steps=2)
    assert result.steps == []


async def test_charts_are_collected_in_order_and_numbered_across_steps() -> None:
    chart = {"kind": "bar", "x": "region"}
    first = ToolCallFactory.build("make_chart", chart, id="c1")
    second = ToolCallFactory.build("make_chart", chart, id="c2")
    llm = ScriptedLLM(
        [AssistantTurnFactory.calls(first), AssistantTurnFactory.calls(second), AssistantTurnFactory.text()]
    )

    result = await ask(llm)

    assert [c.id for c in result.charts] == [1, 2]
    assert all(isinstance(c, Chart) and c.png for c in result.charts)
    assert llm.messages[2][-1]["content"].startswith("Chart #2 created")


async def test_the_chart_limit_message_reaches_the_model() -> None:
    chart = {"kind": "bar", "x": "region"}
    calls = [ToolCallFactory.build("make_chart", chart, id=f"c{i}") for i in range(2)]
    llm = ScriptedLLM([AssistantTurnFactory.calls(*calls), AssistantTurnFactory.text()])

    result = await ask(llm, max_charts=1)

    assert len(result.charts) == 1
    assert [s.is_error for s in result.steps] == [False, True]
    assert "limit of 1 charts" in llm.messages[1][-1]["content"]


async def test_the_dataset_frame_is_not_modified() -> None:
    df = DataFrameFactory.sales()
    before = df.copy()
    call = ToolCallFactory.build("find_rows", {"sort_by": "qty", "limit": 2})
    llm = ScriptedLLM([AssistantTurnFactory.calls(call), AssistantTurnFactory.text()])

    await ask(llm, df)

    pd.testing.assert_frame_equal(df, before)


class SlowLLM:
    async def complete(self, messages: Any, tools: Any, *, api_key: str) -> Any:
        await asyncio.sleep(5)


async def test_the_overall_deadline_raises_agent_timeout() -> None:
    with pytest.raises(AgentTimeoutError):
        await ask(SlowLLM(), agent_timeout_s=0.05, llm_timeout_s=0.01)


@pytest.mark.parametrize("error", [InvalidApiKeyError(), RateLimitedError(), ProviderError(), ProviderTimeoutError()])
async def test_llm_errors_propagate_unchanged(error: Exception) -> None:
    with pytest.raises(type(error)) as caught:
        await ask(ScriptedLLM([error]))

    assert caught.value is error


async def test_a_slow_tool_does_not_block_the_event_loop(mocker: MockerFixture) -> None:
    def slow_execute(*args: Any, **kwargs: Any) -> ToolOutput:
        time.sleep(0.3)
        return ToolOutput(text="ok", summary="slow")

    mocker.patch.object(loop, "execute", slow_execute)
    ticks = 0

    async def ticker() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(ticker())
    llm = ScriptedLLM([AssistantTurnFactory.calls(TOOL_CALL), AssistantTurnFactory.text()])
    await ask(llm)
    task.cancel()

    assert ticks >= 10


async def test_check_off_makes_no_extra_call() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.text("Eight rows.")])

    await ask(llm, answer_language_check=False)

    assert len(llm.messages) == 1


async def test_check_on_adds_one_call_without_tools_and_returns_its_text() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.text("Eight rows."), AssistantTurnFactory.text("Вісім рядків.")])

    result = await ask(llm, answer_language_check=True)

    assert result == AgentResult(answer="Вісім рядків.", steps=[], charts=[])
    assert len(llm.messages) == 2
    assert llm.tools[1] == []
    expected = match_language_request(ChatMessageFactory.build().content, "Eight rows.")
    assert llm.messages[1] == expected


async def test_check_keeps_steps_and_charts_and_is_not_a_step() -> None:
    llm = ScriptedLLM(
        [
            AssistantTurnFactory.calls(TOOL_CALL),
            AssistantTurnFactory.text("Done."),
            AssistantTurnFactory.text("Готово."),
        ]
    )

    result = await ask(llm, answer_language_check=True)

    assert result.answer == "Готово."
    assert [s.tool for s in result.steps] == ["preview_rows"]
    assert result.charts == []


async def test_check_runs_on_the_step_limit_answer() -> None:
    fixed = STEP_LIMIT_ANSWER.format(steps=1)
    llm = ScriptedLLM([AssistantTurnFactory.calls(TOOL_CALL), AssistantTurnFactory.text("Translated, 1 step.")])

    result = await ask(llm, answer_language_check=True, max_steps=1)

    assert result.answer == "Translated, 1 step."
    assert llm.messages[1] == match_language_request(ChatMessageFactory.build().content, fixed)


async def test_agent_timeout_means_no_check_call() -> None:
    llm = SlowCallLLM([AssistantTurnFactory.text("Late."), AssistantTurnFactory.text("Unused.")], slow_call=0)

    with pytest.raises(AgentTimeoutError):
        await ask(llm, answer_language_check=True, agent_timeout_s=0.2, llm_timeout_s=0.1)

    assert llm.calls == 1


async def test_a_check_that_times_out_keeps_the_unchecked_answer() -> None:
    llm = SlowCallLLM([AssistantTurnFactory.text("Eight rows."), AssistantTurnFactory.text("Late.")], slow_call=1)

    result = await ask(llm, answer_language_check=True, agent_timeout_s=0.2, llm_timeout_s=0.1)

    assert result == AgentResult(answer="Eight rows.", steps=[], charts=[])


async def test_a_failing_check_keeps_the_unchecked_answer() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.text("Eight rows."), ProviderError()])

    result = await ask(llm, answer_language_check=True)

    assert result.answer == "Eight rows."


async def test_an_invalid_key_in_the_check_propagates() -> None:
    llm = ScriptedLLM([AssistantTurnFactory.text("Eight rows."), InvalidApiKeyError()])

    with pytest.raises(InvalidApiKeyError):
        await ask(llm, answer_language_check=True)
