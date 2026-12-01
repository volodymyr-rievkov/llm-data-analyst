import dataclasses

import pandas as pd
import pytest

from llm_data_analyst.backend.domain import models
from tests.shared.factories.config import SettingsFactory


def test_column_info_is_frozen() -> None:
    column = models.ColumnInfo(name="age", kind="number")

    with pytest.raises(dataclasses.FrozenInstanceError):
        column.name = "other"  # type: ignore[misc]


def test_dataset_info_holds_rows_columns_and_preview() -> None:
    column = models.ColumnInfo(name="age", kind="number")

    info = models.DatasetInfo(rows=2, columns=[column], preview=[{"age": 1}])

    assert (info.rows, info.columns, info.preview) == (2, [column], [{"age": 1}])


def test_chart_holds_id_title_and_png() -> None:
    chart = models.Chart(id=1, title="Sales", png=b"png")

    assert (chart.id, chart.title, chart.png) == (1, "Sales", b"png")


def test_tool_output_defaults_to_a_success_without_charts() -> None:
    output = models.ToolOutput(text="ok", summary="ok")

    assert output.charts == []
    assert output.is_error is False


def test_tool_output_default_charts_are_not_shared() -> None:
    first = models.ToolOutput(text="a", summary="a")
    second = models.ToolOutput(text="b", summary="b")

    assert first.charts is not second.charts


def test_tool_context_starts_with_no_charts() -> None:
    context = models.ToolContext(df=pd.DataFrame({"a": [1]}), settings=SettingsFactory.build())

    assert context.chart_count == 0


def test_tool_context_is_frozen() -> None:
    context = models.ToolContext(df=pd.DataFrame(), settings=SettingsFactory.build())

    with pytest.raises(dataclasses.FrozenInstanceError):
        context.chart_count = 1  # type: ignore[misc]


def test_chat_message_holds_role_and_content() -> None:
    message = models.ChatMessage(role="user", content="hi")

    assert (message.role, message.content) == ("user", "hi")


def test_tool_call_holds_id_name_and_raw_arguments() -> None:
    call = models.ToolCall(id="c1", name="aggregate", arguments="{bad")

    assert (call.id, call.name, call.arguments) == ("c1", "aggregate", "{bad")


def test_assistant_turn_defaults_to_no_tool_calls() -> None:
    turn = models.AssistantTurn(content="hello")

    assert turn.tool_calls == []


def test_assistant_turn_allows_null_content() -> None:
    assert models.AssistantTurn(content=None).content is None


def test_assistant_turn_default_tool_calls_are_not_shared() -> None:
    assert models.AssistantTurn(content="a").tool_calls is not models.AssistantTurn(content="b").tool_calls


def test_step_record_holds_its_fields() -> None:
    step = models.StepRecord(tool="aggregate", args={"x": 1}, summary="5 groups", is_error=False)

    assert (step.tool, step.args, step.summary, step.is_error) == ("aggregate", {"x": 1}, "5 groups", False)


def test_agent_result_holds_answer_steps_and_charts() -> None:
    chart = models.Chart(id=1, title="t", png=b"p")
    step = models.StepRecord(tool="t", args={}, summary="s", is_error=True)

    result = models.AgentResult(answer="a", steps=[step], charts=[chart])

    assert (result.answer, result.steps, result.charts) == ("a", [step], [chart])


@pytest.mark.parametrize(
    "value",
    [
        models.ChatMessage(role="user", content="x"),
        models.ToolCall(id="1", name="n", arguments="{}"),
        models.AssistantTurn(content="x"),
        models.StepRecord(tool="t", args={}, summary="s", is_error=False),
        models.AgentResult(answer="a", steps=[], charts=[]),
    ],
)
def test_agent_models_are_frozen(value: object) -> None:
    field = next(iter(dataclasses.fields(value))).name  # type: ignore[arg-type]

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(value, field, None)
