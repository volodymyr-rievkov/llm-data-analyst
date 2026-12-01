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
