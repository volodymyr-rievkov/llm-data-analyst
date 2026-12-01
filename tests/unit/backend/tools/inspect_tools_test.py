import pydantic
import pytest

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.tools.inspect_tools import (
    DESCRIBE_COLUMN,
    GET_SCHEMA,
    PREVIEW_ROWS,
    DescribeColumnArgs,
    PreviewRowsArgs,
    describe_column,
    get_schema,
    preview_rows,
)
from llm_data_analyst.backend.tools.tool import NoArgs
from tests.shared.factories.context import ToolContextFactory
from tests.shared.factories.frames import DataFrameFactory

# --- get_schema ---------------------------------------------------------------------------------


def test_get_schema_lists_rows_and_every_column_with_kind_and_nulls() -> None:
    output = get_schema(ToolContextFactory.build(), NoArgs())

    assert output.text.splitlines() == [
        "rows: 8",
        "<data>",
        "name,kind,nulls",
        "region,text,1",
        "product,text,1",
        "qty,number,0",
        "price,number,1",
        "day,date,0",
        "</data>",
    ]
    assert output.summary == "8 rows, 5 columns"
    assert not output.is_error
    assert output.charts == []


def test_get_schema_lists_every_column_even_beyond_the_row_cap() -> None:
    df = DataFrameFactory.build({f"c{i}": [1] for i in range(60)})

    output = get_schema(ToolContextFactory.build(df, max_result_rows=4), NoArgs())

    assert "c59,number,0" in output.text
    assert "truncated" not in output.text


def test_get_schema_notes_when_the_columns_do_not_fit_the_character_cap() -> None:
    df = DataFrameFactory.build({f"c{i}": [1] for i in range(60)})

    output = get_schema(ToolContextFactory.build(df, max_result_chars=200), NoArgs())

    assert len(output.text) <= 200
    assert "of 60 rows]" in output.text.splitlines()[-1]
    assert output.text.splitlines()[-2] == "</data>"


def test_get_schema_takes_no_arguments() -> None:
    with pytest.raises(pydantic.ValidationError):
        NoArgs.model_validate({"unexpected": 1})


# --- preview_rows -------------------------------------------------------------------------------


def test_preview_rows_defaults_to_five_rows_with_nulls_empty_and_dates_short() -> None:
    output = preview_rows(ToolContextFactory.build(), PreviewRowsArgs())

    assert output.text.splitlines() == [
        "<data>",
        "region,product,qty,price,day",
        "N,a,1,10,2024-01-05",
        "N,b,2,20,2024-01-20",
        "N,a,3,30,2024-02-10",
        "S,a,4,40,2024-02-11",
        "S,b,5,,2025-01-01",
        "</data>",
    ]
    assert output.summary == "5 rows"


def test_preview_rows_takes_the_first_n() -> None:
    output = preview_rows(ToolContextFactory.build(), PreviewRowsArgs(n=2))

    assert output.text.count("\n") == 4
    assert output.summary == "2 rows"


def test_preview_rows_asking_for_more_than_exist_returns_all_without_a_note() -> None:
    output = preview_rows(ToolContextFactory.build(), PreviewRowsArgs(n=20))

    assert output.summary == "8 rows"
    assert "limited" not in output.text


def test_preview_rows_clamps_to_the_preview_cap_and_says_so() -> None:
    output = preview_rows(ToolContextFactory.build(max_preview_rows=3), PreviewRowsArgs(n=7))

    assert output.text.startswith("n was limited to 3 (the most rows a preview shows).\n<data>")
    assert output.summary == "3 rows"


def test_preview_rows_note_and_table_fit_the_character_cap() -> None:
    df = DataFrameFactory.build({f"{'c' * 40}{i}": [1, 2] for i in range(10)})

    output = preview_rows(ToolContextFactory.build(df, max_preview_rows=1, max_result_chars=200), PreviewRowsArgs(n=2))

    assert output.text.startswith("n was limited to 1")
    assert len(output.text) <= 200
    assert "\n</data>" in output.text


def test_preview_rows_at_exactly_the_cap_has_no_note() -> None:
    output = preview_rows(ToolContextFactory.build(max_preview_rows=3), PreviewRowsArgs(n=3))

    assert output.text.startswith("<data>")


@pytest.mark.parametrize("n", [0, -1])
def test_preview_rows_needs_at_least_one_row(n: int) -> None:
    with pytest.raises(pydantic.ValidationError):
        PreviewRowsArgs(n=n)


# --- describe_column ----------------------------------------------------------------------------


def test_describe_column_describes_the_resolved_column() -> None:
    output = describe_column(ToolContextFactory.build(), DescribeColumnArgs(column="QTY"))

    assert output.text.splitlines()[0] == "column: qty (number)"
    assert output.summary == "described qty"


def test_describe_column_with_an_unknown_name_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        describe_column(ToolContextFactory.build(), DescribeColumnArgs(column="nope"))


# --- registration -------------------------------------------------------------------------------


def test_the_three_tools_are_named_and_described_for_the_model() -> None:
    assert [tool.name for tool in (GET_SCHEMA, PREVIEW_ROWS, DESCRIBE_COLUMN)] == [
        "get_schema",
        "preview_rows",
        "describe_column",
    ]
    assert all(len(tool.description) > 20 for tool in (GET_SCHEMA, PREVIEW_ROWS, DESCRIBE_COLUMN))
    assert GET_SCHEMA.args_model is NoArgs
