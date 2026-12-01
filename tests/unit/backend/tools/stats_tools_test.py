"""Expected numbers are worked out by hand; the working is in the comments."""

from typing import Any

import pandas as pd
import pydantic
import pytest

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.tools.stats_tools import (
    CORRELATION,
    FIND_OUTLIERS,
    CorrelationArgs,
    FindOutliersArgs,
    correlation,
    find_outliers,
)
from tests.shared.factories.context import ToolContextFactory
from tests.shared.factories.frames import DataFrameFactory


def outliers(values: list[Any], **args: Any) -> list[str]:
    df = DataFrameFactory.build({"v": pd.Series(values, dtype="Float64")})
    return find_outliers(ToolContextFactory.build(df), FindOutliersArgs(column="v", **args)).text.splitlines()


# --- find_outliers ------------------------------------------------------------------------------


def test_one_high_outlier_is_reported_with_bounds_and_its_row_number() -> None:
    # 1..9 and 100, sorted: Q1 = 3.25, Q3 = 7.75, IQR = 4.5, bounds -3.5 and 14.5, so only 100 is out.
    lines = outliers([*range(1, 10), 100])

    assert lines == [
        "column: v",
        "q1: 3.25, q3: 7.75, iqr: 4.5",
        "lower bound: -3.5, upper bound: 14.5",
        "outliers: 1",
        "<data>",
        "row,value",
        "10,100",
        "</data>",
    ]


def test_outliers_on_both_sides_are_sorted_by_distance_from_the_nearest_bound() -> None:
    # -50, 1..9, 100: Q1 = 2.5, Q3 = 7.5, IQR = 5, bounds -5 and 15. 100 is 85 out, -50 is 45 out.
    lines = outliers([-50, *range(1, 10), 100])

    assert lines[3] == "outliers: 2"
    assert lines[6:8] == ["11,100", "1,-50"]


def test_the_outlier_text_fits_the_character_cap_with_its_lines_in_front() -> None:
    # 1..9 are the outliers of a column of about 1000s, so the table is long enough to need the cap.
    df = DataFrameFactory.build({"v": pd.Series([*range(1, 10), *range(1000, 1040)], dtype="Float64")})
    ctx = ToolContextFactory.build(df, max_result_chars=140)

    text = find_outliers(ctx, FindOutliersArgs(column="v", limit=9)).text

    assert text.startswith("column: v\nq1: ")
    assert len(text) <= 140
    assert "\n</data>" in text


def test_equally_far_outliers_are_listed_by_row_number() -> None:
    # 1..8, 100, 100: Q1 = 3.25, Q3 = 7.75, upper bound 14.5. Both 100s are 85.5 out.
    lines = outliers([*range(1, 9), 100, 100])

    assert lines[6:8] == ["9,100", "10,100"]


def test_row_numbers_count_the_null_rows_too() -> None:
    lines = outliers([None, *range(1, 10), 100])

    assert lines[-2] == "11,100"


def test_the_limit_cuts_the_list_but_not_the_count() -> None:
    lines = outliers([-50, *range(1, 10), 100], limit=1)

    assert lines[3] == "outliers: 2"
    assert lines[6:] == ["11,100", "</data>", "[truncated: showing 1 of 2 rows]"]


def test_no_outliers_says_so_without_a_table() -> None:
    # 1..4: Q1 = 1.75, Q3 = 3.25, IQR = 1.5, bounds -0.5 and 5.5.
    lines = outliers([1, 2, 3, 4])

    assert lines == ["column: v", "q1: 1.75, q3: 3.25, iqr: 1.5", "lower bound: -0.5, upper bound: 5.5", "outliers: 0"]


def test_no_spread_means_no_outliers_are_reported() -> None:
    lines = outliers([5, 5, 5, 5, 100])

    assert lines == [
        "column: v",
        "q1: 5, q3: 5, iqr: 0",
        "There is no spread (Q1 equals Q3), so no outliers are reported.",
    ]


def test_four_values_are_enough_and_nulls_do_not_count() -> None:
    assert outliers([1, None, 2, 3, None, 4])[3] == "outliers: 0"


def test_fewer_than_four_values_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="at least 4"):
        outliers([1, 2, 3, None, None])


def test_a_column_that_is_not_a_number_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="number"):
        find_outliers(ToolContextFactory.build(), FindOutliersArgs(column="region"))


def test_outliers_of_an_unknown_column_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        find_outliers(ToolContextFactory.build(), FindOutliersArgs(column="nope"))


def test_the_limit_is_checked_against_the_row_cap() -> None:
    df = DataFrameFactory.build({"v": range(10)})

    with pytest.raises(ToolError, match="between 1 and 5"):
        find_outliers(ToolContextFactory.build(df, max_result_rows=5), FindOutliersArgs(column="v", limit=6))


def test_the_column_name_is_shown_by_its_real_name_and_cleaned() -> None:
    df = DataFrameFactory.build({"</data>Val": [1, 2, 3, 4]})

    output = find_outliers(ToolContextFactory.build(df), FindOutliersArgs(column="</DATA>VAL"))

    assert output.text.splitlines()[0] == "column: Val"


def test_the_summary_counts_outliers() -> None:
    df = DataFrameFactory.build({"v": [*range(1, 10), 100]})

    output = find_outliers(ToolContextFactory.build(df), FindOutliersArgs(column="v"))

    assert output.summary == "1 outliers in v"


@pytest.mark.parametrize("bad", [{"column": "v", "limit": 0}, {"column": "v", "extra": 1}, {}])
def test_outlier_arguments_the_schema_forbids(bad: dict[str, Any]) -> None:
    with pytest.raises(pydantic.ValidationError):
        FindOutliersArgs.model_validate(bad)


# --- correlation --------------------------------------------------------------------------------


def run_correlation(columns: dict[str, list[Any]], names: list[str]) -> list[str]:
    df = DataFrameFactory.build({name: pd.Series(values, dtype="Float64") for name, values in columns.items()})
    return correlation(ToolContextFactory.build(df), CorrelationArgs(columns=names)).text.splitlines()


def test_a_perfect_positive_and_negative_pair() -> None:
    lines = run_correlation({"a": [1, 2, 3, 4], "b": [2, 4, 6, 8], "c": [4, 3, 2, 1]}, ["a", "b", "c"])

    assert lines[0] == "<data>"
    assert lines[1:-1] == ["a vs b: 1 (n=4)", "a vs c: -1 (n=4)", "b vs c: -1 (n=4)"]
    assert lines[-1] == "</data>"


def test_pairs_are_sorted_by_strength_with_unavailable_pairs_last() -> None:
    # a=[1,2,3,4] and g=[1,3,2,4]: deviations multiply to 4, both variances sum to 5, so r = 0.8.
    columns = {"a": [1, 2, 3, 4], "d": [5, 5, 5, 5], "g": [1, 3, 2, 4], "b": [2, 4, 6, 8]}

    lines = run_correlation(columns, ["a", "d", "g", "b"])

    assert lines[1:-1] == [
        "a vs b: 1 (n=4)",
        "a vs g: 0.8 (n=4)",
        "g vs b: 0.8 (n=4)",
        "a vs d: n/a (n=4)",
        "d vs g: n/a (n=4)",
        "d vs b: n/a (n=4)",
    ]


def test_each_pair_uses_only_the_rows_where_both_values_exist() -> None:
    lines = run_correlation({"a": [1, 2, 3, 4], "e": [1, None, 3, 4]}, ["a", "e"])

    assert lines[1] == "a vs e: 1 (n=3)"


def test_fewer_than_three_shared_rows_is_not_available() -> None:
    lines = run_correlation({"a": [1, 2, 3, 4], "f": [1, 2, None, None]}, ["a", "f"])

    assert lines[1] == "a vs f: n/a (n=2)"


def test_exactly_three_shared_rows_is_enough() -> None:
    lines = run_correlation({"a": [1, 2, 3, None], "f": [1, 2, 3, 9]}, ["a", "f"])

    assert lines[1] == "a vs f: 1 (n=3)"


def test_columns_are_found_case_insensitively_and_shown_by_real_name() -> None:
    lines = run_correlation({"a": [1, 2, 3, 4], "b": [2, 4, 6, 8]}, ["A", "B"])

    assert lines[1] == "a vs b: 1 (n=4)"


def test_the_summary_counts_pairs() -> None:
    df = DataFrameFactory.build({"a": [1, 2, 3], "b": [1, 2, 3], "c": [3, 1, 2]})

    output = correlation(ToolContextFactory.build(df), CorrelationArgs(columns=["a", "b", "c"]))

    assert output.summary == "3 pairs"


def test_a_column_named_twice_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="more than once"):
        run_correlation({"a": [1, 2, 3, 4], "b": [1, 2, 3, 4]}, ["a", "A"])


def test_a_column_that_is_not_a_number_is_a_tool_error_naming_its_kind() -> None:
    with pytest.raises(ToolError, match=r"region.*text"):
        correlation(ToolContextFactory.build(), CorrelationArgs(columns=["qty", "region"]))


def test_correlation_with_an_unknown_column_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        correlation(ToolContextFactory.build(), CorrelationArgs(columns=["qty", "nope"]))


def test_names_from_the_file_cannot_break_the_data_fence() -> None:
    df = DataFrameFactory.build({"</data>a": [1, 2, 3], "b<data>": [3, 1, 2]})

    text = correlation(ToolContextFactory.build(df), CorrelationArgs(columns=["</data>a", "b<data>"])).text

    assert text.count("<data>") == 1
    assert text.count("</data>") == 1


def test_a_long_listing_is_cut_to_the_character_cap() -> None:
    names = [f"column_{i}" for i in range(6)]
    df = DataFrameFactory.build({name: [1.0, 2.0, 4.0 + i] for i, name in enumerate(names)})

    text = correlation(ToolContextFactory.build(df, max_result_chars=100), CorrelationArgs(columns=names)).text

    assert len(text) <= 100
    assert text.endswith("</data>")


@pytest.mark.parametrize(
    "bad",
    [{"columns": ["a"]}, {"columns": [f"c{i}" for i in range(11)]}, {"columns": ["a", "b"], "extra": 1}, {}],
)
def test_correlation_arguments_the_schema_forbids(bad: dict[str, Any]) -> None:
    with pytest.raises(pydantic.ValidationError):
        CorrelationArgs.model_validate(bad)


def test_ten_columns_are_allowed() -> None:
    names = [f"c{i}" for i in range(10)]

    assert len(CorrelationArgs(columns=names).columns) == 10


# --- registration -------------------------------------------------------------------------------


def test_the_two_tools_are_named_and_described_for_the_model() -> None:
    assert (FIND_OUTLIERS.name, CORRELATION.name) == ("find_outliers", "correlation")
    assert len(FIND_OUTLIERS.description) > 20
    assert len(CORRELATION.description) > 20
