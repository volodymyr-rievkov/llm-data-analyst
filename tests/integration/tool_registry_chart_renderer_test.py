import warnings

import pandas as pd
import pytest

from llm_data_analyst.backend.domain.models import ToolContext
from llm_data_analyst.backend.tools.registry import execute
from tests.shared.factories.config import SettingsFactory
from tests.shared.png import png_size

ONE_CHART_PER_KIND = [
    {"kind": "bar", "x": "Регіон", "y": "Кількість"},
    {"kind": "line", "x": "Дата", "y": "Кількість"},
    {"kind": "pie", "x": "Регіон"},
    {"kind": "hist", "x": "Ціна", "bins": 4},
    {"kind": "scatter", "x": "Кількість", "y": "Ціна"},
]


@pytest.mark.parametrize("args", ONE_CHART_PER_KIND, ids=lambda args: str(args["kind"]))
def test_every_kind_gives_a_real_png_with_cyrillic_text_and_no_warnings(
    sales_context: ToolContext, args: dict[str, object]
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        output = execute("make_chart", args, sales_context)

    assert not output.is_error
    assert [png_size(chart.png) for chart in output.charts] == [(800, 500)]


def test_the_model_gets_the_plotted_numbers_but_not_the_image(sales_context: ToolContext) -> None:
    output = execute("make_chart", {"kind": "bar", "x": "Регіон", "y": "Кількість"}, sales_context)

    assert output.text.splitlines()[0] == "Chart #1 created: bar, sum of Кількість by Регіон"
    assert "PNG" not in output.text
    assert output.charts[0].title == "sum of Кількість by Регіон"


def test_a_pie_over_months_of_dates_is_drawn_from_the_grouped_data(sales_context: ToolContext) -> None:
    args = {"kind": "pie", "x": "Дата", "y": "Кількість", "date_bucket": "month"}

    output = execute("make_chart", args, sales_context)

    assert not output.is_error
    assert "2024-12,12" in output.text


def test_charts_are_numbered_from_the_charts_already_made(sales_context: ToolContext) -> None:
    ctx = ToolContext(df=sales_context.df, settings=sales_context.settings, chart_count=1)

    output = execute("make_chart", {"kind": "bar", "x": "Регіон"}, ctx)

    assert output.charts[0].id == 2


def test_the_chart_limit_comes_back_as_an_error_the_model_can_read() -> None:
    settings = SettingsFactory.build(max_charts=1)
    ctx = ToolContext(df=pd.DataFrame({"g": ["a", "b"]}), settings=settings, chart_count=1)

    output = execute("make_chart", {"kind": "bar", "x": "g"}, ctx)

    assert output.is_error
    assert "limit of 1 charts" in output.text
    assert output.charts == []


def test_a_wrong_chart_request_is_an_error_not_an_exception(sales_context: ToolContext) -> None:
    output = execute("make_chart", {"kind": "line", "x": "Регіон"}, sales_context)

    assert output.is_error
    assert "date or number" in output.text


def test_groups_beyond_the_top_n_are_merged_into_other_for_a_sum(mixed_context: ToolContext) -> None:
    ctx = ToolContext(df=mixed_context.df, settings=SettingsFactory.build(chart_top_n=2))

    output = execute("make_chart", {"kind": "pie", "x": "name", "y": "score"}, ctx)

    assert not output.is_error
    assert "3 more groups are merged into Other" in output.text
    assert "Other,6" in output.text.splitlines()


def test_groups_beyond_the_top_n_are_dropped_for_a_mean(mixed_context: ToolContext) -> None:
    ctx = ToolContext(df=mixed_context.df, settings=SettingsFactory.build(chart_top_n=2))

    output = execute("make_chart", {"kind": "bar", "x": "name", "y": "score", "agg": "mean"}, ctx)

    assert "3 more groups are not shown" in output.text
    assert "Other" not in output.text


def test_a_big_scatter_is_sampled_to_the_point_cap(mixed_context: ToolContext) -> None:
    ctx = ToolContext(df=mixed_context.df, settings=SettingsFactory.build(scatter_max_points=3))

    output = execute("make_chart", {"kind": "scatter", "x": "other", "y": "score"}, ctx)

    assert "points: 3 (sampled from 5)" in output.text.splitlines()


def test_a_histogram_and_a_line_over_stored_dates_draw(mixed_context: ToolContext) -> None:
    assert execute("make_chart", {"kind": "hist", "x": "score", "bins": 3}, mixed_context).charts
    assert execute("make_chart", {"kind": "line", "x": "when", "y": "score"}, mixed_context).charts


CHART_ERRORS = {
    "filters leave no rows": (
        {"kind": "bar", "x": "grp", "filters": [{"column": "score", "operator": ">", "value": 999}]},
        "no rows",
    ),
    "a histogram with y": ({"kind": "hist", "x": "score", "y": "other"}, "no y"),
    "a histogram of text": ({"kind": "hist", "x": "name"}, "number"),
    "a scatter without y": ({"kind": "scatter", "x": "score"}, "needs a y"),
    "a scatter of text": ({"kind": "scatter", "x": "name", "y": "score"}, "number"),
    "a pie over numbers": ({"kind": "pie", "x": "score"}, "text, boolean or date"),
    "a pie of zeros": (
        {"kind": "pie", "x": "grp", "y": "const", "filters": [{"column": "const", "operator": "<", "value": 0}]},
        "no rows",
    ),
    "a text y": ({"kind": "bar", "x": "grp", "y": "name"}, "number"),
    "an unknown column": ({"kind": "bar", "x": "nope"}, "nope"),
    "a series on a pie": ({"kind": "pie", "x": "grp", "series": "flag"}, "only with bar and line"),
    "a series equal to x": ({"kind": "bar", "x": "grp", "series": "GRP"}, "different column"),
    "a number series": ({"kind": "line", "x": "score", "series": "other"}, "text or boolean"),
}


@pytest.mark.parametrize(("args", "fragment"), CHART_ERRORS.values(), ids=CHART_ERRORS.keys())
def test_a_chart_that_cannot_be_drawn_is_an_error_with_no_image(
    mixed_context: ToolContext, args: dict[str, object], fragment: str
) -> None:
    output = execute("make_chart", args, mixed_context)

    assert output.is_error
    assert fragment in output.text
    assert output.charts == []


SPLIT_CHARTS = [
    {"kind": "bar", "x": "Регіон", "y": "Кількість", "series": "Товар"},
    {"kind": "line", "x": "Дата", "y": "Кількість", "series": "Товар"},
]


@pytest.mark.parametrize("args", SPLIT_CHARTS, ids=lambda args: str(args["kind"]))
def test_a_split_chart_gives_a_real_png_with_cyrillic_text_and_no_warnings(
    sales_context: ToolContext, args: dict[str, object]
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        output = execute("make_chart", args, sales_context)

    assert not output.is_error
    assert [png_size(chart.png) for chart in output.charts] == [(800, 500)]


def test_a_split_bar_lists_the_plotted_numbers_per_series(sales_context: ToolContext) -> None:
    output = execute("make_chart", SPLIT_CHARTS[0], sales_context)

    assert output.text.splitlines()[:5] == [
        "Chart #1 created: bar, sum of Кількість by Регіон and Товар",
        "<data>",
        "Регіон,Товар,sum_Кількість",
        "Львів,Кава,10",
        "Львів,Чай,20",
    ]


def test_a_series_with_too_many_values_is_an_error_the_model_can_read() -> None:
    ctx = ToolContext(
        df=pd.DataFrame({"g": range(9), "s": [f"v{i}" for i in range(9)]}), settings=SettingsFactory.build()
    )

    output = execute("make_chart", {"kind": "bar", "x": "g", "series": "s"}, ctx)

    assert output.is_error
    assert "has 9 values, but a chart shows at most 8" in output.text
    assert output.charts == []
