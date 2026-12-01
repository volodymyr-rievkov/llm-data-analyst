"""Expected numbers are worked out by hand from DataFrameFactory.sales()."""

from typing import Any

import pandas as pd
import pydantic
import pytest

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.tools.filters import Filter
from llm_data_analyst.backend.tools.query_tools import (
    AGGREGATE,
    FIND_ROWS,
    AggregateArgs,
    FindRowsArgs,
    aggregate,
    find_rows,
)
from tests.shared.factories.context import ToolContextFactory
from tests.shared.factories.frames import DataFrameFactory


def keep(column: str, op: Any, value: Any) -> Filter:
    return Filter(column=column, operator=op, value=value)


def assert_fits_with_closed_fence(text: str, cap: int) -> None:
    assert len(text) <= cap
    assert "\n</data>" in text


# --- aggregate ----------------------------------------------------------------------------------


def test_aggregate_text_fits_the_character_cap_with_its_prefix() -> None:
    df = DataFrameFactory.build({"name": [f"{'n' * 30}{i}" for i in range(30)], "v": list(range(30))})
    ctx = ToolContextFactory.build(df, max_result_chars=200)

    output = aggregate(ctx, AggregateArgs(group_by=["name"], metric="v", agg="sum"))

    assert output.text.startswith("rows matched: 30\ngroups: 30\n<data>")
    assert_fits_with_closed_fence(output.text, 200)


def test_find_rows_text_fits_the_character_cap_with_its_prefix() -> None:
    df = DataFrameFactory.build({f"{'c' * 40}{i}": [1] for i in range(10)})
    ctx = ToolContextFactory.build(df, max_result_chars=150)

    output = find_rows(ctx, FindRowsArgs())

    assert output.text.startswith("rows matched: 1\n<data>")
    assert_fits_with_closed_fence(output.text, 150)


def test_aggregate_groups_and_reports_rows_and_groups() -> None:
    args = AggregateArgs(group_by=["region"], metric="qty", agg="sum")

    output = aggregate(ToolContextFactory.build(), args)

    assert output.text.splitlines() == [
        "rows matched: 8",
        "groups: 3",
        "<data>",
        "region,sum_qty",
        "S,15",
        "E,8",
        "N,6",
        "</data>",
    ]
    assert output.summary == "3 groups"
    assert not output.is_error


def test_aggregate_mean_of_a_boolean_column_returns_the_percent_of_true() -> None:
    df = DataFrameFactory.build(
        {
            "region": pd.Series(["N", "N", "S", "S"], dtype="str"),
            "is_returned": pd.Series([True, False, False, None], dtype="boolean"),
        }
    )
    args = AggregateArgs(group_by=["region"], metric="is_returned", agg="mean", sort="group_asc")

    output = aggregate(ToolContextFactory.build(df), args)

    assert output.text.splitlines()[2:] == ["<data>", "region,pct_true_is_returned", "N,50", "S,0", "</data>"]


def test_aggregate_applies_the_filters_first() -> None:
    args = AggregateArgs(group_by=["region"], metric="qty", agg="sum", filters=[keep("qty", ">", 2)])

    output = aggregate(ToolContextFactory.build(), args)

    assert output.text.splitlines()[0] == "rows matched: 6"
    assert output.text.splitlines()[4:7] == ["S,15", "E,8", "N,3"]


def test_aggregate_with_filters_matching_nothing_is_not_an_error() -> None:
    args = AggregateArgs(group_by=["region"], agg="count", filters=[keep("qty", ">", 1000)])

    output = aggregate(ToolContextFactory.build(), args)

    assert output.text == "rows matched: 0\ngroups: 0\n<data>\nregion,count\n</data>\n[no rows]"
    assert output.summary == "0 groups"


def test_aggregate_without_groups_over_no_rows_counts_zero() -> None:
    args = AggregateArgs(agg="count", filters=[keep("qty", ">", 1000)])

    output = aggregate(ToolContextFactory.build(), args)

    assert output.text.splitlines()[3:5] == ["count", "0"]


def test_aggregate_passes_bucket_sort_and_share_through() -> None:
    args = AggregateArgs(
        group_by=["day"], metric="qty", agg="sum", date_bucket="year", as_share=True, sort="group_desc"
    )

    output = aggregate(ToolContextFactory.build(), args)

    assert output.text.splitlines()[3:6] == ["day,sum_qty,share_pct", "2025,11,30.56", "2024,25,69.44"]


def test_aggregate_says_how_many_groups_were_cut_by_the_limit() -> None:
    args = AggregateArgs(group_by=["region"], metric="qty", agg="sum", limit=1)

    output = aggregate(ToolContextFactory.build(), args)

    assert output.text.splitlines()[1] == "groups: 3"
    assert output.text.endswith("[truncated: showing 1 of 3 rows]")
    assert output.summary == "3 groups"


def test_aggregate_refuses_a_limit_above_the_row_cap() -> None:
    args = AggregateArgs(group_by=["region"], agg="count", limit=11)

    with pytest.raises(ToolError, match="between 1 and 10"):
        aggregate(ToolContextFactory.build(max_result_rows=10), args)


def test_aggregate_without_a_metric_for_sum_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="needs a metric"):
        aggregate(ToolContextFactory.build(), AggregateArgs(group_by=["region"]))


def test_aggregate_with_an_unknown_filter_column_is_a_tool_error() -> None:
    args = AggregateArgs(agg="count", filters=[keep("nope", "==", 1)])

    with pytest.raises(ToolError, match="nope"):
        aggregate(ToolContextFactory.build(), args)


def test_aggregate_arguments_have_the_documented_defaults() -> None:
    args = AggregateArgs()

    assert (args.group_by, args.metric, args.agg, args.filters) == ([], None, "sum", [])
    assert (args.sort, args.limit, args.date_bucket, args.as_share) == (None, None, None, False)


@pytest.mark.parametrize(
    "bad",
    [
        {"group_by": ["a", "b", "c"]},
        {"agg": "average"},
        {"sort": "random"},
        {"date_bucket": "week"},
        {"limit": 0},
        {"unexpected": 1},
        {"filters": [{"column": "a", "operator": "like", "value": 1}]},
    ],
)
def test_aggregate_rejects_arguments_the_schema_forbids(bad: dict[str, Any]) -> None:
    with pytest.raises(pydantic.ValidationError):
        AggregateArgs.model_validate(bad)


# --- find_rows ----------------------------------------------------------------------------------


def test_find_rows_without_filters_returns_the_rows_with_the_total() -> None:
    output = find_rows(ToolContextFactory.build(), FindRowsArgs())

    lines = output.text.splitlines()
    assert lines[0] == "rows matched: 8"
    assert lines[2:4] == ["region,product,qty,price,day", "N,a,1,10,2024-01-05"]
    assert len(lines) == 12
    assert output.summary == "8 rows matched"


def test_find_rows_filters() -> None:
    output = find_rows(ToolContextFactory.build(), FindRowsArgs(filters=[keep("region", "==", "S")]))

    assert output.text.splitlines()[0] == "rows matched: 3"
    assert output.summary == "3 rows matched"


def test_find_rows_filters_on_dates() -> None:
    output = find_rows(ToolContextFactory.build(), FindRowsArgs(filters=[keep("day", ">=", "2025-01-01")]))

    assert output.summary == "2 rows matched"


def test_find_rows_returns_only_the_chosen_columns_under_their_real_names() -> None:
    output = find_rows(ToolContextFactory.build(), FindRowsArgs(columns=["QTY", "region"], limit=1))

    assert output.text.splitlines()[2:4] == ["qty,region", "1,N"]


def test_find_rows_ignores_a_column_named_twice() -> None:
    output = find_rows(ToolContextFactory.build(), FindRowsArgs(columns=["qty", "QTY"], limit=1))

    assert output.text.splitlines()[2] == "qty"


@pytest.mark.parametrize(
    ("descending", "qty_order"),
    [
        (False, ["1", "2", "3", "4", "6", "7", "8", "5"]),  # prices 10..80, the null price (qty 5) last
        (True, ["8", "7", "6", "4", "3", "2", "1", "5"]),
    ],
)
def test_find_rows_sorts_with_nulls_last_in_both_directions(descending: bool, qty_order: list[str]) -> None:
    args = FindRowsArgs(columns=["qty"], sort_by="price", descending=descending)

    output = find_rows(ToolContextFactory.build(), args)

    assert output.text.splitlines()[3:-1] == qty_order


def test_find_rows_sort_by_can_use_a_column_that_is_not_shown() -> None:
    args = FindRowsArgs(columns=["qty"], sort_by="price", descending=True, limit=2)

    output = find_rows(ToolContextFactory.build(), args)

    assert output.text.splitlines()[3:5] == ["8", "7"]


def test_find_rows_limit_cuts_the_rows_and_keeps_the_real_total() -> None:
    output = find_rows(ToolContextFactory.build(), FindRowsArgs(limit=2))

    assert output.text.splitlines()[0] == "rows matched: 8"
    assert output.text.endswith("[truncated: showing 2 of 8 rows]")
    assert output.summary == "8 rows matched"


def test_find_rows_default_limit_is_ten() -> None:
    df = DataFrameFactory.build({"a": range(30)})

    output = find_rows(ToolContextFactory.build(df), FindRowsArgs())

    assert output.text.endswith("[truncated: showing 10 of 30 rows]")


def test_find_rows_refuses_a_limit_above_the_row_cap() -> None:
    with pytest.raises(ToolError, match="between 1 and 10"):
        find_rows(ToolContextFactory.build(max_result_rows=10), FindRowsArgs(limit=11))


def test_find_rows_matching_nothing_says_so_without_an_error() -> None:
    output = find_rows(ToolContextFactory.build(), FindRowsArgs(filters=[keep("qty", ">", 1000)]))

    assert output.text.endswith("[no rows]")
    assert output.summary == "0 rows matched"
    assert not output.is_error


@pytest.mark.parametrize("bad", [{"columns": ["nope"]}, {"sort_by": "nope"}, {"filters": [keep("nope", "==", 1)]}])
def test_find_rows_with_an_unknown_column_is_a_tool_error(bad: dict[str, Any]) -> None:
    with pytest.raises(ToolError, match="nope"):
        find_rows(ToolContextFactory.build(), FindRowsArgs(**bad))


@pytest.mark.parametrize("bad", [{"limit": 0}, {"unexpected": 1}])
def test_find_rows_rejects_arguments_the_schema_forbids(bad: dict[str, Any]) -> None:
    with pytest.raises(pydantic.ValidationError):
        FindRowsArgs.model_validate(bad)


# --- registration -------------------------------------------------------------------------------


def test_the_two_tools_are_named_and_described_for_the_model() -> None:
    assert (AGGREGATE.name, FIND_ROWS.name) == ("aggregate", "find_rows")
    assert len(AGGREGATE.description) > 20
    assert len(FIND_ROWS.description) > 20
