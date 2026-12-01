"""Expected numbers are worked out by hand from DataFrameFactory.sales()."""

from typing import Any

import pandas as pd
import pytest

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.tools.grouping import GroupSpec, aggregate_groups, group_aggregate
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import DataFrameFactory


def run(df: pd.DataFrame | None = None, **fields: Any) -> dict[str, list[Any]]:
    frame = DataFrameFactory.sales() if df is None else df
    return {str(name): values for name, values in aggregate_groups(frame, GroupSpec(**fields)).to_dict("list").items()}


# --- the six aggregations -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("agg", "metric", "expected"),
    [
        ("sum", "qty", {"N": 6, "S": 15, "E": 8}),
        ("count", "price", {"N": 3, "S": 2, "E": 1}),
        ("mean", "price", {"N": 20.0, "S": 50.0, "E": 80.0}),
        ("median", "price", {"N": 20.0, "S": 50.0, "E": 80.0}),
        ("min", "qty", {"N": 1, "S": 4, "E": 8}),
        ("max", "qty", {"N": 3, "S": 6, "E": 8}),
    ],
)
def test_every_aggregation_by_one_column(agg: str, metric: str, expected: dict[str, float]) -> None:
    table = run(group_by=("region",), metric=metric, agg=agg, sort="group_asc")

    assert table == {"region": ["E", "N", "S"], f"{agg}_{metric}": [expected[r] for r in ("E", "N", "S")]}


def test_the_sum_of_a_group_with_only_empty_values_is_empty_not_zero() -> None:
    df = DataFrameFactory.build({"g": ["a", "a", "b"], "v": [None, None, 5]}).astype({"v": "Float64"})

    table = run(df, group_by=("g",), metric="v", agg="sum", sort="group_asc")

    assert pd.isna(table["sum_v"][0])
    assert table["sum_v"][1] == 5


def test_the_overall_sum_of_only_empty_values_is_empty_not_zero() -> None:
    df = DataFrameFactory.build({"v": [None, None]}).astype({"v": "Float64"})

    assert pd.isna(run(df, metric="v", agg="sum")["sum_v"][0])


def test_min_and_max_work_on_dates() -> None:
    assert run(group_by=("region",), metric="day", agg="min", sort="group_asc")["min_day"] == [
        pd.Timestamp("2024-03-01"),
        pd.Timestamp("2024-01-05"),
        pd.Timestamp("2024-02-11"),
    ]
    assert run(group_by=("region",), metric="day", agg="max", sort="group_asc")["max_day"][2] == pd.Timestamp(
        "2025-01-01"
    )


def test_count_without_a_metric_counts_rows_and_is_named_count() -> None:
    assert run(group_by=("region",), agg="count", sort="group_asc") == {"region": ["E", "N", "S"], "count": [1, 3, 3]}


def test_count_of_a_text_metric_counts_non_null_values() -> None:
    assert run(group_by=("region",), metric="product", agg="count", sort="group_asc")["count_product"] == [0, 3, 3]


# --- group columns ------------------------------------------------------------------------------


def test_no_group_column_gives_one_overall_value() -> None:
    assert run(metric="qty", agg="sum") == {"sum_qty": [36]}
    assert run(agg="count") == {"count": [8]}


def test_rows_with_a_null_group_key_are_dropped() -> None:
    assert sum(run(group_by=("region",), agg="count")["count"]) == 7
    assert sum(run(group_by=("product",), agg="count")["count"]) == 7


def test_two_group_columns_with_ties_broken_by_group_order() -> None:
    table = run(group_by=("region", "product"), agg="count")

    assert table == {
        "region": ["N", "S", "N", "S"],
        "product": ["a", "b", "b", "a"],
        "count": [2, 2, 1, 1],
    }


def test_column_names_are_found_case_insensitively_and_reported_as_real_names() -> None:
    table = run(group_by=("REGION",), metric="QTY", agg="sum")

    assert list(table) == ["region", "sum_qty"]


def test_a_value_column_never_overwrites_a_group_column() -> None:
    df = DataFrameFactory.build({"count": pd.Series(["x", "x", "y"], dtype="str")})

    assert run(df, group_by=("count",), agg="count", sort="group_asc") == {"count": ["x", "y"], "count_": [2, 1]}


# --- mean on true/false columns ----------------------------------------------------------------


def flags(groups: list[Any], values: list[Any]) -> pd.DataFrame:
    return pd.DataFrame({"g": pd.Series(groups, dtype="str"), "flag": pd.Series(values, dtype="boolean")})


def test_mean_of_a_boolean_column_is_the_percent_of_true_per_group() -> None:
    df = flags(["a", "a", "a", "b", "b"], [True, False, False, True, True])

    table = run(df, group_by=("g",), metric="flag", agg="mean", sort="group_asc")

    assert table == {"g": ["a", "b"], "pct_true_flag": [33.33, 100.0]}


def test_mean_of_a_boolean_column_overall() -> None:
    df = flags(["a", "a", "b", "b"], [True, False, False, False])

    assert run(df, metric="flag", agg="mean") == {"pct_true_flag": [25.0]}


def test_mean_of_a_boolean_column_ignores_empty_cells() -> None:
    df = flags(["a", "a", "a"], [True, False, None])

    assert run(df, group_by=("g",), metric="flag", agg="mean") == {"g": ["a"], "pct_true_flag": [50.0]}


def test_mean_of_a_boolean_group_with_only_empty_cells_is_empty() -> None:
    df = flags(["a", "b"], [True, None])

    table = run(df, group_by=("g",), metric="flag", agg="mean", sort="group_asc")

    assert table["g"] == ["a", "b"]
    assert table["pct_true_flag"][0] == 100.0
    assert pd.isna(table["pct_true_flag"][1])


def test_the_overall_mean_of_a_boolean_column_with_only_empty_cells_is_empty() -> None:
    df = flags(["a", "b"], [None, None])

    assert pd.isna(run(df, metric="flag", agg="mean")["pct_true_flag"][0])


def test_the_percent_column_never_overwrites_a_group_column() -> None:
    df = pd.DataFrame(
        {"pct_true_flag": pd.Series(["x", "y"], dtype="str"), "flag": pd.Series([True, False], dtype="boolean")}
    )

    table = run(df, group_by=("pct_true_flag",), metric="flag", agg="mean", sort="group_asc")

    assert table == {"pct_true_flag": ["x", "y"], "pct_true_flag_": [100.0, 0.0]}


@pytest.mark.parametrize("agg", ["sum", "median"])
def test_sum_and_median_still_refuse_a_boolean_metric(agg: str) -> None:
    with pytest.raises(ToolError, match="needs a number column, but 'flag' is a boolean"):
        run(flags(["a"], [True]), metric="flag", agg=agg)


def test_mean_of_a_text_column_names_both_kinds() -> None:
    with pytest.raises(ToolError) as error:
        run(metric="region", agg="mean")

    assert str(error.value) == "'mean' needs a number or boolean column, but 'region' is a text column."


def test_a_share_of_a_boolean_mean_is_still_refused() -> None:
    with pytest.raises(ToolError, match="share"):
        run(flags(["a"], [True]), metric="flag", agg="mean", as_share=True)


# --- date buckets -------------------------------------------------------------------------------


def test_month_bucket_labels_and_default_date_order() -> None:
    table = run(group_by=("day",), metric="qty", agg="sum", date_bucket="month")

    assert table == {"day": ["2024-01", "2024-02", "2024-03", "2025-01"], "sum_qty": [10, 7, 8, 11]}


def test_year_bucket() -> None:
    table = run(group_by=("day",), metric="qty", agg="sum", date_bucket="year")

    assert table == {"day": ["2024", "2025"], "sum_qty": [25, 11]}


def test_day_bucket() -> None:
    table = run(group_by=("day",), metric="qty", agg="sum", date_bucket="day")

    assert table["day"][0] == "2024-01-05"
    assert table["sum_qty"][0] == 8


def test_a_date_column_without_a_bucket_is_used_as_is() -> None:
    table = run(group_by=("day",), agg="count")

    assert len(table["day"]) == 6
    assert table["day"][0] == pd.Timestamp("2024-01-05")


def test_the_bucket_applies_to_every_date_column() -> None:
    df = DataFrameFactory.build(
        {
            "a": pd.to_datetime(pd.Series(["2024-01-05", "2024-01-06"])),
            "b": pd.to_datetime(pd.Series(["2023-05-01"] * 2)),
        }
    )

    assert run(df, group_by=("a", "b"), agg="count", date_bucket="year") == {"a": ["2024"], "b": ["2023"], "count": [2]}


def test_a_bucket_with_a_non_date_group_leaves_it_alone() -> None:
    table = run(group_by=("region", "day"), agg="count", date_bucket="year", sort="group_asc")

    assert table["region"] == ["E", "N", "S", "S"]
    assert table["day"] == ["2024", "2024", "2024", "2025"]


def test_a_bucket_without_a_date_group_column_is_an_error() -> None:
    with pytest.raises(ToolError, match="date"):
        run(group_by=("region",), agg="count", date_bucket="month")
    with pytest.raises(ToolError, match="date"):
        run(agg="count", date_bucket="month")


# --- sorting ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sort", "regions"),
    [
        ("value_desc", ["S", "E", "N"]),
        ("value_asc", ["N", "E", "S"]),
        ("group_asc", ["E", "N", "S"]),
        ("group_desc", ["S", "N", "E"]),
        (None, ["S", "E", "N"]),
    ],
)
def test_sorting(sort: str | None, regions: list[str]) -> None:
    assert run(group_by=("region",), metric="qty", agg="sum", sort=sort)["region"] == regions


@pytest.mark.parametrize("sort", ["value_asc", "value_desc"])
def test_null_values_sort_last_both_ways(sort: str) -> None:
    df = DataFrameFactory.build({"g": pd.Series(["a", "b", "c"], dtype="str"), "v": pd.Series([None, 1.0, 2.0])})

    assert run(df, group_by=("g",), metric="v", agg="mean", sort=sort)["g"][-1] == "a"


# --- share --------------------------------------------------------------------------------------


def test_share_of_a_sum_adds_up_to_one_hundred() -> None:
    table = run(group_by=("region",), metric="qty", agg="sum", as_share=True)

    assert list(table) == ["region", "sum_qty", "share_pct"]
    assert table["share_pct"] == [51.72, 27.59, 20.69]
    assert sum(table["share_pct"]) == pytest.approx(100)


def test_share_of_a_count() -> None:
    assert run(group_by=("region",), agg="count", as_share=True, sort="group_asc")["share_pct"] == [14.29, 42.86, 42.86]


def test_share_is_computed_before_the_limit() -> None:
    spec = GroupSpec(group_by=("region",), metric="qty", agg="sum", as_share=True, limit=1)

    result = group_aggregate(DataFrameFactory.sales(), spec, SettingsFactory.build())

    assert result.table["share_pct"].tolist() == [51.72]
    assert result.total_groups == 3


@pytest.mark.parametrize("agg", ["mean", "median", "min", "max"])
def test_share_is_only_for_sum_and_count(agg: str) -> None:
    with pytest.raises(ToolError, match="share"):
        run(group_by=("region",), metric="qty", agg=agg, as_share=True)


def test_share_of_a_zero_total_is_an_error() -> None:
    df = DataFrameFactory.build({"g": pd.Series(["a", "b"], dtype="str"), "v": pd.Series([0, 0], dtype="Int64")})

    with pytest.raises(ToolError, match="total"):
        run(df, group_by=("g",), metric="v", agg="sum", as_share=True)


def test_share_of_a_negative_total_is_an_error() -> None:
    df = DataFrameFactory.build({"g": pd.Series(["a", "b"], dtype="str"), "v": pd.Series([-5, 2], dtype="Int64")})

    with pytest.raises(ToolError, match="total"):
        run(df, group_by=("g",), metric="v", agg="sum", as_share=True)


def test_share_with_no_groups_is_an_empty_table_not_an_error() -> None:
    df = DataFrameFactory.build({"g": pd.Series([None, None], dtype="str")})

    table = run(df, group_by=("g",), agg="count", as_share=True)

    assert table == {"g": [], "count": [], "share_pct": []}


def test_share_when_the_filters_matched_no_rows_is_an_empty_table_not_an_error() -> None:
    nothing = DataFrameFactory.sales().iloc[0:0]

    table = run(nothing, group_by=("region",), metric="qty", agg="sum", as_share=True)

    assert table == {"region": [], "sum_qty": [], "share_pct": []}


# --- rounding, empty input ----------------------------------------------------------------------


def test_floats_are_rounded_to_four_decimals() -> None:
    df = DataFrameFactory.build({"v": [1.0, 2.0, 2.0]})

    assert run(df, metric="v", agg="mean") == {"mean_v": [1.6667]}


def test_no_rows_left_gives_an_empty_table_with_the_right_columns() -> None:
    df = DataFrameFactory.build({"g": pd.Series([None, None], dtype="str")})

    table = aggregate_groups(df, GroupSpec(group_by=("g",), agg="count"))

    assert list(table.columns) == ["g", "count"]
    assert table.empty


def test_an_empty_frame_without_groups_still_counts_zero() -> None:
    assert run(DataFrameFactory.sales().iloc[0:0], agg="count") == {"count": [0]}


# --- validation ---------------------------------------------------------------------------------


def test_an_unknown_group_column_is_an_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        run(group_by=("nope",), agg="count")


def test_an_unknown_metric_is_an_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        run(metric="nope", agg="sum")


def test_at_most_two_group_columns() -> None:
    with pytest.raises(ToolError, match="at most 2"):
        run(group_by=("region", "product", "qty"), agg="count")


def test_a_group_column_cannot_repeat() -> None:
    with pytest.raises(ToolError, match="more than once"):
        run(group_by=("region", "REGION"), agg="count")


@pytest.mark.parametrize("agg", ["sum", "mean", "median", "min", "max"])
def test_every_agg_except_count_needs_a_metric(agg: str) -> None:
    with pytest.raises(ToolError, match="needs a metric"):
        run(group_by=("region",), agg=agg)


@pytest.mark.parametrize("agg", ["sum", "mean", "median"])
@pytest.mark.parametrize("metric", ["region", "day"])
def test_sum_mean_median_need_a_number_metric(agg: str, metric: str) -> None:
    with pytest.raises(ToolError, match="number"):
        run(metric=metric, agg=agg)


@pytest.mark.parametrize("agg", ["min", "max"])
def test_min_and_max_reject_text(agg: str) -> None:
    with pytest.raises(ToolError, match="number or date"):
        run(metric="region", agg=agg)


# --- limit and the result wrapper ---------------------------------------------------------------


def test_limit_cuts_the_table_and_reports_the_real_group_count() -> None:
    spec = GroupSpec(group_by=("region",), metric="qty", agg="sum", limit=2)

    result = group_aggregate(DataFrameFactory.sales(), spec, SettingsFactory.build())

    assert result.table["region"].tolist() == ["S", "E"]
    assert result.total_groups == 3
    assert result.table.index.tolist() == [0, 1]


def test_a_limit_equal_to_the_group_count_cuts_nothing() -> None:
    spec = GroupSpec(group_by=("region",), agg="count", limit=3)

    assert len(group_aggregate(DataFrameFactory.sales(), spec, SettingsFactory.build()).table) == 3


def test_the_default_limit_is_twenty() -> None:
    df = DataFrameFactory.build({"g": range(30)})

    result = group_aggregate(df, GroupSpec(group_by=("g",), agg="count"), SettingsFactory.build(max_result_rows=50))

    assert len(result.table) == 20
    assert result.total_groups == 30


def test_the_default_limit_never_exceeds_the_row_cap() -> None:
    df = DataFrameFactory.build({"g": range(30)})

    result = group_aggregate(df, GroupSpec(group_by=("g",), agg="count"), SettingsFactory.build(max_result_rows=5))

    assert len(result.table) == 5


def test_a_limit_of_exactly_the_row_cap_is_allowed() -> None:
    spec = GroupSpec(group_by=("region",), agg="count", limit=50)

    assert len(group_aggregate(DataFrameFactory.sales(), spec, SettingsFactory.build(max_result_rows=50)).table) == 3


@pytest.mark.parametrize("limit", [0, -1, 51])
def test_a_limit_outside_the_range_is_an_error(limit: int) -> None:
    spec = GroupSpec(group_by=("region",), agg="count", limit=limit)

    with pytest.raises(ToolError, match="between 1 and 50"):
        group_aggregate(DataFrameFactory.sales(), spec, SettingsFactory.build(max_result_rows=50))


def test_the_input_frame_is_not_modified() -> None:
    df = DataFrameFactory.sales()
    before = df.copy()

    run(df, group_by=("day",), metric="qty", agg="sum", date_bucket="month")

    pd.testing.assert_frame_equal(df, before)
