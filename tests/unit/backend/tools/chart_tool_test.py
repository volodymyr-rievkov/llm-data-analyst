"""Sums on the `sales` frame: region S=15, E=8, N=6; by month 2025-01=11, 2024-01=10, 2024-03=8, 2024-02=7."""

from typing import Any

import pandas as pd
import pydantic
import pytest

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.domain.models import ToolContext, ToolOutput
from llm_data_analyst.backend.tools.chart_tool import CHART, ChartArgs, make_chart
from tests.shared.factories.context import ToolContextFactory
from tests.shared.factories.frames import DataFrameFactory
from tests.shared.png import png_size


def chart(ctx: ToolContext | None = None, **args: Any) -> ToolOutput:
    return make_chart(ctx or ToolContextFactory.build(), ChartArgs.model_validate(args))


def lines(output: ToolOutput) -> list[str]:
    return output.text.splitlines()


def many_groups(count: int = 6) -> pd.DataFrame:
    """Group g0 has the biggest total (count) down to the smallest."""
    names = [f"g{i}" for i in range(count) for _ in range(count - i)]
    return DataFrameFactory.build({"name": names, "amount": range(len(names))})


# --- what comes back ----------------------------------------------------------------------------


def test_a_bar_chart_returns_one_png_and_the_plotted_numbers() -> None:
    output = chart(kind="bar", x="region", y="qty")

    assert lines(output)[0] == "Chart #1 created: bar, sum of qty by region"
    assert lines(output)[1:] == ["<data>", "region,sum_qty", "S,15", "E,8", "N,6", "</data>"]
    assert [c.id for c in output.charts] == [1]
    assert png_size(output.charts[0].png) == (800, 500)
    assert output.summary == "bar chart: sum of qty by region"
    assert not output.is_error


def test_a_chart_without_y_counts_rows() -> None:
    output = chart(kind="bar", x="region")

    assert lines(output)[0] == "Chart #1 created: bar, count by region"
    assert lines(output)[3:6] == ["N,3", "S,3", "E,1"]


def test_the_chart_number_continues_from_the_charts_already_made() -> None:
    output = chart(ToolContextFactory.build(chart_count=1), kind="bar", x="region")

    assert lines(output)[0].startswith("Chart #2 created")
    assert output.charts[0].id == 2


def test_the_model_title_is_used_trimmed_and_the_description_stays_in_the_text() -> None:
    output = chart(kind="bar", x="region", title="  Мій графік  ")

    assert output.charts[0].title == "Мій графік"
    assert lines(output)[0] == "Chart #1 created: bar, count by region"


def test_a_long_title_is_cut_to_100_characters() -> None:
    assert len(chart(kind="bar", x="region", title="т" * 300).charts[0].title) == 100


def test_a_blank_title_falls_back_to_the_description() -> None:
    assert chart(kind="bar", x="region", title="   ").charts[0].title == "count by region"


def test_filters_apply_before_plotting() -> None:
    output = chart(kind="bar", x="region", y="qty", filters=[{"column": "product", "operator": "==", "value": "a"}])

    assert lines(output)[3:5] == ["N,4", "S,4"]
    assert "S,15" not in output.text


def test_columns_are_found_case_insensitively() -> None:
    assert lines(chart(kind="bar", x="REGION", y="QTY"))[0] == "Chart #1 created: bar, sum of qty by region"


# --- errors -------------------------------------------------------------------------------------


def test_the_chart_limit_stops_a_new_chart() -> None:
    with pytest.raises(ToolError, match="limit of 3"):
        chart(ToolContextFactory.build(chart_count=3), kind="bar", x="region")


def test_one_chart_below_the_limit_is_allowed() -> None:
    assert chart(ToolContextFactory.build(chart_count=2, max_charts=3), kind="bar", x="region").charts


def test_no_rows_after_filtering_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="no rows to plot"):
        chart(kind="bar", x="region", filters=[{"column": "qty", "operator": ">", "value": 1000}])


def test_groups_with_no_value_to_plot_is_a_tool_error() -> None:
    df = DataFrameFactory.build({"g": pd.Series([None, None], dtype="str"), "v": [1, 2]})

    with pytest.raises(ToolError, match="no rows to plot"):
        chart(ToolContextFactory.build(df), kind="bar", x="g", y="v")


def test_an_unknown_column_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        chart(kind="bar", x="nope")


def test_a_text_y_for_a_sum_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="number"):
        chart(kind="bar", x="region", y="product")


@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
def test_a_date_y_is_a_tool_error_not_a_crash(kind: str) -> None:
    x = "region" if kind != "line" else "qty"

    with pytest.raises(ToolError, match=r"number column, but 'day' is a date column"):
        chart(kind=kind, x=x, y="day", agg="max")


@pytest.mark.parametrize("kind", ["bar", "line", "pie"])
def test_a_text_y_is_a_tool_error_even_when_counting(kind: str) -> None:
    x = "region" if kind != "line" else "qty"

    with pytest.raises(ToolError, match=r"number column, but 'product' is a text column"):
        chart(kind=kind, x=x, y="product", agg="count")


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "radar", "x": "region"},
        {"kind": "bar"},
        {"kind": "bar", "x": "region", "bins": 0},
        {"kind": "bar", "x": "region", "bins": 51},
        {"kind": "bar", "x": "region", "extra": 1},
    ],
)
def test_arguments_the_schema_forbids(bad: dict[str, Any]) -> None:
    with pytest.raises(pydantic.ValidationError):
        ChartArgs.model_validate(bad)


# --- top N and Other ----------------------------------------------------------------------------


def test_a_bar_keeps_the_top_groups_and_merges_the_rest_into_other_for_counts() -> None:
    # counts g0..g5 = 6,5,4,3,2,1; top 2 kept; the other four add up to 10.
    output = chart(ToolContextFactory.build(many_groups(), chart_top_n=2), kind="bar", x="name")

    assert lines(output)[3:7] == ["name,count", "g0,6", "g1,5", "Other,10"]
    assert "4 more groups are merged into Other" in lines(output)[1]


def test_a_mean_bar_drops_the_rest_instead_of_inventing_an_other_mean() -> None:
    output = chart(ToolContextFactory.build(many_groups(), chart_top_n=2), kind="bar", x="name", y="amount", agg="mean")

    assert "Other" not in output.text
    assert "4 more groups are not shown" in lines(output)[1]


def test_the_chart_text_fits_the_character_cap_with_its_lines_in_front() -> None:
    df = DataFrameFactory.build({"name": [f"{'n' * 30}{i}" for i in range(12)], "v": range(12)})

    text = chart(ToolContextFactory.build(df, chart_top_n=10, max_result_chars=250), kind="bar", x="name", y="v").text

    assert text.startswith("Chart #1 created: bar, sum of v by name\n2 more groups are merged into Other\n")
    assert len(text) <= 250
    assert "\n</data>" in text


def test_no_note_when_every_group_fits() -> None:
    assert "more groups" not in chart(kind="bar", x="region").text


# --- line ---------------------------------------------------------------------------------------


def test_a_line_over_dates_defaults_to_months_and_runs_in_time_order() -> None:
    output = chart(kind="line", x="day", y="qty")

    assert lines(output)[0] == "Chart #1 created: line, sum of qty by day"
    assert lines(output)[2:7] == ["day,sum_qty", "2024-01,10", "2024-02,7", "2024-03,8", "2025-01,11"]


def test_a_line_uses_the_requested_date_bucket() -> None:
    output = chart(kind="line", x="day", y="qty", date_bucket="year")

    assert lines(output)[3:5] == ["2024,25", "2025,11"]


def test_a_line_keeps_every_point_even_beyond_the_top_n_and_has_no_other() -> None:
    # 4 months on the sales frame; top N is 2, but a trend must not lose points or gain an "Other".
    output = chart(ToolContextFactory.build(chart_top_n=2), kind="line", x="day", y="qty")

    assert lines(output)[2:7] == ["day,sum_qty", "2024-01,10", "2024-02,7", "2024-03,8", "2025-01,11"]
    assert "Other" not in output.text
    assert "more groups" not in output.text


def test_a_line_over_numbers_is_ordered_by_x() -> None:
    output = chart(kind="line", x="qty", y="price")

    assert lines(output)[3] == "1,10"


def test_a_line_over_text_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="date or number"):
        chart(kind="line", x="region")


# --- pie ----------------------------------------------------------------------------------------


def test_a_pie_over_text_draws() -> None:
    output = chart(kind="pie", x="region", y="qty")

    assert png_size(output.charts[0].png) == (800, 500)
    assert lines(output)[3] == "S,15"


def test_a_pie_over_numbers_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="text, boolean or date"):
        chart(kind="pie", x="qty")


def test_a_negative_pie_value_is_a_tool_error() -> None:
    df = DataFrameFactory.build({"g": ["a", "b"], "v": [5, -1]})

    with pytest.raises(ToolError, match="negative"):
        chart(ToolContextFactory.build(df), kind="pie", x="g", y="v")


def test_a_pie_that_adds_up_to_zero_is_a_tool_error() -> None:
    df = DataFrameFactory.build({"g": ["a", "b"], "v": [0, 0]})

    with pytest.raises(ToolError, match="more than zero"):
        chart(ToolContextFactory.build(df), kind="pie", x="g", y="v")


# --- histogram ----------------------------------------------------------------------------------


def test_a_histogram_bins_a_number_column() -> None:
    df = DataFrameFactory.build({"v": [1, 2, 2, 3, 3, 3, 9]})

    output = chart(ToolContextFactory.build(df), kind="hist", x="v", bins=2)

    assert lines(output)[0] == "Chart #1 created: hist, distribution of v"
    assert lines(output)[2:5] == ["from,to,count", "1,5,6", "5,9,1"]


def test_a_histogram_ignores_agg_and_date_bucket() -> None:
    assert chart(kind="hist", x="qty", agg="mean", date_bucket="year").charts


def test_a_histogram_with_a_y_column_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="no y"):
        chart(kind="hist", x="qty", y="price")


def test_a_histogram_of_a_text_column_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="number"):
        chart(kind="hist", x="region")


def test_a_histogram_of_an_all_empty_column_is_a_tool_error() -> None:
    df = DataFrameFactory.build({"v": pd.Series([None, None], dtype="Float64")})

    with pytest.raises(ToolError, match="no rows to plot"):
        chart(ToolContextFactory.build(df), kind="hist", x="v")


# --- scatter ------------------------------------------------------------------------------------


def test_a_scatter_reports_the_points_and_pearson_r() -> None:
    df = DataFrameFactory.build({"a": [1, 2, 3, 4], "b": [2, 4, 6, 8]})

    output = chart(ToolContextFactory.build(df), kind="scatter", x="a", y="b")

    assert lines(output) == ["Chart #1 created: scatter, b vs a", "points: 4", "pearson r: 1"]
    assert png_size(output.charts[0].png) == (800, 500)


def test_a_scatter_skips_rows_with_a_missing_value() -> None:
    # price is empty in one of the 8 rows
    assert lines(chart(kind="scatter", x="qty", y="price"))[1] == "points: 7"


def test_a_scatter_over_the_cap_is_sampled_and_says_so() -> None:
    df = DataFrameFactory.build({"a": range(50), "b": range(50)})

    output = chart(ToolContextFactory.build(df, scatter_max_points=10), kind="scatter", x="a", y="b")

    assert lines(output)[1] == "points: 10 (sampled from 50)"


def test_a_scatter_with_too_few_rows_for_r_says_n_a() -> None:
    df = DataFrameFactory.build({"a": [1, 2], "b": [3, 4]})

    assert lines(chart(ToolContextFactory.build(df), kind="scatter", x="a", y="b"))[2] == "pearson r: n/a"


def test_a_scatter_needs_y() -> None:
    with pytest.raises(ToolError, match="needs a y"):
        chart(kind="scatter", x="qty")


def test_a_scatter_needs_number_columns() -> None:
    with pytest.raises(ToolError, match="number"):
        chart(kind="scatter", x="region", y="qty")
    with pytest.raises(ToolError, match="number"):
        chart(kind="scatter", x="qty", y="region")


def test_a_scatter_with_no_complete_pairs_is_a_tool_error() -> None:
    df = DataFrameFactory.build(
        {"a": pd.Series([1, None], dtype="Float64"), "b": pd.Series([None, 2], dtype="Float64")}
    )

    with pytest.raises(ToolError, match="no rows to plot"):
        chart(ToolContextFactory.build(df), kind="scatter", x="a", y="b")


# --- registration -------------------------------------------------------------------------------


def test_the_tool_is_named_and_described_for_the_model() -> None:
    assert CHART.name == "make_chart"
    assert "chart" in CHART.description.lower()


# --- series (split bar and line) ----------------------------------------------------------------


def nine_values() -> pd.DataFrame:
    return DataFrameFactory.build({"g": ["a", "b"] * 5, "s": [f"v{i}" for i in range(9)] + [None], "v": range(10)})


def test_a_split_bar_returns_a_long_table_one_png_and_names_the_series() -> None:
    output = chart(kind="bar", x="region", y="qty", series="product")

    assert lines(output) == [
        "Chart #1 created: bar, sum of qty by region and product",
        "<data>",
        "region,product,sum_qty",
        "S,a,4",
        "S,b,11",
        "N,a,4",
        "N,b,2",
        "</data>",
    ]
    assert output.summary == "bar chart: sum of qty by region and product"
    assert output.charts[0].title == "sum of qty by region and product"
    assert [c.id for c in output.charts] == [1]
    assert png_size(output.charts[0].png) == (800, 500)


def test_a_split_bar_without_y_counts_rows() -> None:
    output = chart(kind="bar", x="region", series="product")

    assert lines(output)[0] == "Chart #1 created: bar, count by region and product"


def test_a_split_bar_cuts_the_smallest_groups_and_says_so_without_other() -> None:
    output = chart(ToolContextFactory.build(chart_top_n=1), kind="bar", x="region", y="qty", series="product")

    assert lines(output)[1] == "1 more groups are not shown"
    assert lines(output)[3:6] == ["region,product,sum_qty", "S,a,4", "S,b,11"]
    assert "Other" not in output.text


def test_a_split_line_over_dates_defaults_to_months_and_keeps_every_point() -> None:
    output = chart(ToolContextFactory.build(chart_top_n=1), kind="line", x="day", y="qty", series="product")

    assert lines(output) == [
        "Chart #1 created: line, sum of qty by day and product",
        "<data>",
        "day,product,sum_qty",
        "2024-01,a,8",
        "2024-01,b,2",
        "2024-02,a,7",
        "2025-01,b,11",
        "</data>",
    ]
    assert png_size(output.charts[0].png) == (800, 500)


def test_a_split_line_uses_the_requested_date_bucket() -> None:
    output = chart(kind="line", x="day", y="qty", series="product", date_bucket="year")

    assert lines(output)[3:6] == ["2024,a,15", "2024,b,2", "2025,b,11"]


def test_a_split_chart_takes_a_true_false_series_and_a_given_title() -> None:
    df = DataFrameFactory.build({"g": ["a", "a", "b"], "ok": pd.Series([True, False, True], dtype="boolean")})

    output = chart(ToolContextFactory.build(df), kind="bar", x="g", series="ok", title="My title")

    assert lines(output)[3:6] == ["a,false,1", "a,true,1", "b,true,1"]
    assert output.charts[0].title == "My title"


def test_a_split_chart_works_with_cyrillic_columns_and_names() -> None:
    df = DataFrameFactory.build({"група": ["Дім", "Дім", "Сад", "Сад"], "стать": ["ж", "ч"] * 2, "бал": [1, 2, 3, 4]})

    output = chart(ToolContextFactory.build(df), kind="bar", x="ГРУПА", y="бал", series="Стать")

    assert lines(output)[0] == "Chart #1 created: bar, sum of бал by група and стать"
    assert lines(output)[3:7] == ["Сад,ж,3", "Сад,ч,4", "Дім,ж,1", "Дім,ч,2"]
    assert png_size(output.charts[0].png) == (800, 500)


def test_a_split_chart_number_continues_from_the_charts_already_made() -> None:
    output = chart(ToolContextFactory.build(chart_count=1), kind="bar", x="region", series="product")

    assert lines(output)[0].startswith("Chart #2 created")
    assert output.charts[0].id == 2


@pytest.mark.parametrize("kind", ["pie", "hist", "scatter"])
def test_series_is_refused_for_other_chart_kinds(kind: str) -> None:
    with pytest.raises(ToolError, match=r"^series works only with bar and line charts\.$"):
        chart(kind=kind, x="qty", y="price", series="product")


def test_series_must_differ_from_x_even_in_another_case() -> None:
    with pytest.raises(ToolError, match=r"^series must be a different column from x\.$"):
        chart(kind="bar", x="region", series="REGION")


@pytest.mark.parametrize(("series", "kind"), [("qty", "number"), ("day", "date")])
def test_series_needs_a_text_or_boolean_column(series: str, kind: str) -> None:
    message = f"series needs a text or boolean column, but '{series}' is a {kind} column."

    with pytest.raises(ToolError) as error:
        chart(kind="bar", x="region", series=series)

    assert str(error.value) == message


def test_series_with_more_than_eight_values_is_refused() -> None:
    with pytest.raises(ToolError) as error:
        chart(ToolContextFactory.build(nine_values()), kind="bar", x="g", series="s")

    assert str(error.value) == "series 's' has 9 values, but a chart shows at most 8. Filter it to fewer values first."


def test_series_with_eight_values_or_filtered_down_is_allowed() -> None:
    df = nine_values()
    filters = [{"column": "s", "operator": "!=", "value": "v8"}]

    assert chart(ToolContextFactory.build(df), kind="bar", x="g", series="s", filters=filters).charts


def test_the_series_checks_run_in_the_order_of_the_spec() -> None:
    with pytest.raises(ToolError, match="different column"):
        chart(kind="bar", x="qty", series="qty")
    with pytest.raises(ToolError, match="text or boolean"):
        chart(ToolContextFactory.build(nine_values()), kind="bar", x="g", series="v")
    with pytest.raises(ToolError, match="at most 8"):
        chart(ToolContextFactory.build(nine_values()), kind="line", x="g", series="s")


def test_the_existing_line_x_check_still_applies_with_a_series() -> None:
    with pytest.raises(ToolError, match="line chart needs a date or number column"):
        chart(kind="line", x="region", series="product")


def test_an_unknown_series_column_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        chart(kind="bar", x="region", series="nope")


def test_a_split_chart_with_nothing_to_plot_is_a_tool_error() -> None:
    df = DataFrameFactory.build({"g": ["a", "b"], "s": ["m", "f"], "v": pd.Series([None, None], dtype="float64")})

    with pytest.raises(ToolError, match="no rows to plot"):
        chart(ToolContextFactory.build(df), kind="bar", x="g", y="v", series="s")


def test_the_series_argument_is_described_for_the_model() -> None:
    assert "bar and line" in ChartArgs.model_json_schema()["properties"]["series"]["description"]
