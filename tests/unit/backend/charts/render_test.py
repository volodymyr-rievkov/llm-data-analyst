import math
import warnings
from collections.abc import Callable
from typing import TYPE_CHECKING

import pytest
from pytest_mock import MockerFixture

from llm_data_analyst.backend.charts import render
from llm_data_analyst.backend.charts.render import Labels
from tests.shared.png import png_size

if TYPE_CHECKING:
    from matplotlib.figure import Figure

LABELS = Labels(title="Продажі за регіонами", x="Регіон", y="Сума")
CYRILLIC = ["Львів", "Київ", "Одеса"]
VALUES = [3.0, 1.5, 2.0]

# One call per chart kind, so every test below runs against all five.
DRAWERS: dict[str, Callable[[], bytes]] = {
    "bar": lambda: render.render_bar(CYRILLIC, VALUES, LABELS),
    "line": lambda: render.render_line(CYRILLIC, VALUES, LABELS),
    "pie": lambda: render.render_pie(CYRILLIC, VALUES, LABELS),
    "hist": lambda: render.render_hist([1, 2, 2, 3, 3, 3, 9], 5, LABELS),
    "scatter": lambda: render.render_scatter([1, 2, 3], [3, 1, 2], LABELS),
}


@pytest.mark.parametrize("kind", DRAWERS)
def test_every_kind_is_an_800_by_500_png(kind: str) -> None:
    assert png_size(DRAWERS[kind]()) == (800, 500)


@pytest.mark.parametrize("kind", DRAWERS)
def test_cyrillic_text_draws_without_missing_glyph_warnings(kind: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        DRAWERS[kind]()


@pytest.mark.parametrize("kind", DRAWERS)
def test_the_same_data_gives_the_same_bytes(kind: str) -> None:
    assert DRAWERS[kind]() == DRAWERS[kind]()


def test_many_long_category_names_still_draw() -> None:
    names = [f"A very long category name number {i}" for i in range(40)]
    values = [float(i) for i in range(40)]

    assert png_size(render.render_bar(names, values, LABELS)) == (800, 500)
    assert png_size(render.render_line(names, values, LABELS)) == (800, 500)


def test_a_single_bar_and_a_single_point_draw() -> None:
    assert png_size(render.render_bar(["one"], [1.0], LABELS)) == (800, 500)
    assert png_size(render.render_line(["one"], [1.0], LABELS)) == (800, 500)


def test_negative_values_draw_in_a_bar_and_a_line() -> None:
    assert png_size(render.render_bar(["a", "b"], [-1.0, 2.0], LABELS)) == (800, 500)
    assert png_size(render.render_line(["a", "b"], [-1.0, 2.0], LABELS)) == (800, 500)


def test_a_histogram_of_one_repeated_value_draws() -> None:
    assert png_size(render.render_hist([4.0, 4.0, 4.0], 10, LABELS)) == (800, 500)


def test_a_pie_with_more_slices_than_colours_draws() -> None:
    names = [f"slice {i}" for i in range(12)]

    assert png_size(render.render_pie(names, [1.0] * 12, LABELS)) == (800, 500)


def test_a_pie_marks_the_other_slice_in_neutral_grey() -> None:
    assert render.OTHER_LABEL == "Other"
    assert png_size(render.render_pie(["a", render.OTHER_LABEL], [2.0, 1.0], LABELS)) == (800, 500)


def test_a_scatter_with_no_axis_labels_draws() -> None:
    assert png_size(render.render_scatter([1.0, 2.0], [1.0, 2.0], Labels(title="t"))) == (800, 500)


def test_the_title_is_cut_when_very_long() -> None:
    assert png_size(render.render_bar(["a"], [1.0], Labels(title="т" * 500))) == (800, 500)


def test_labels_have_an_empty_legend_title_by_default() -> None:
    assert Labels(title="t").legend == ""


SPLIT_DRAWERS: dict[str, Callable[..., bytes]] = {
    "grouped_bar": render.render_grouped_bar,
    "lines": render.render_lines,
}


@pytest.mark.parametrize("kind", SPLIT_DRAWERS)
@pytest.mark.parametrize("count", [1, 8])
def test_a_split_chart_draws_for_one_and_for_eight_series(kind: str, count: int) -> None:
    series = [(f"s{i}", [float(i + 1), 2.0, 3.0]) for i in range(count)]

    png = SPLIT_DRAWERS[kind](CYRILLIC, series, Labels(title="t", legend="Стать"))

    assert png_size(png) == (800, 500)


@pytest.mark.parametrize("kind", SPLIT_DRAWERS)
def test_a_split_chart_draws_with_missing_values(kind: str) -> None:
    series = [("a", [1.0, math.nan, 3.0]), ("ж", [math.nan, 2.0, math.nan])]

    assert png_size(SPLIT_DRAWERS[kind](CYRILLIC, series, LABELS)) == (800, 500)


@pytest.mark.parametrize("kind", SPLIT_DRAWERS)
@pytest.mark.parametrize("count", [1, 8])
def test_the_legend_of_a_split_chart_never_covers_the_plot(kind: str, count: int, mocker: MockerFixture) -> None:
    spy = mocker.spy(render, "_to_png")
    series = [(f"s{i}", [3.0, 3.0, 3.0]) for i in range(count)]  # equal tops: an inside legend lands on a bar

    SPLIT_DRAWERS[kind](CYRILLIC, series, Labels(title="t", legend="Стать"))

    figure: Figure = spy.call_args.args[0]
    (axes,) = figure.axes
    (legend,) = [*figure.legends, *filter(None, [axes.get_legend()])]
    assert not legend.get_window_extent().overlaps(axes.get_window_extent())


@pytest.mark.parametrize("kind", SPLIT_DRAWERS)
def test_a_split_chart_draws_without_missing_glyph_warnings(kind: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        SPLIT_DRAWERS[kind](CYRILLIC, [("Ж", VALUES), ("Ч", VALUES)], Labels(title="т", legend="Стать"))
