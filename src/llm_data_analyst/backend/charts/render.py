"""Draws the five chart kinds from plain lists and returns PNG bytes. Colours follow specs/data-tools/SPEC.md."""

import io
import math
from collections.abc import Sequence
from dataclasses import dataclass

from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

OTHER_LABEL = "Other"

_FIGURE_INCHES = (8, 5)
_DPI = 100  # the picture size is the figure size in inches times this
_MAX_TICKS = 12
_MAX_LABEL_CHARS = 24
MAX_TITLE_CHARS = 100
_ROTATE_ABOVE = 6
_GROUP_WIDTH = 0.8  # total width of the side-by-side bars of one category

_SURFACE = "#ffffff"
_INK = "#191919"
_INK_SOFT = "#666666"
_GRID = "#e6e6e6"
_SERIES = "#257de0"
_NEUTRAL = "#9c9c9c"  # the "Other" slice and any slice past the palette: never a repeated hue
_CATEGORICAL = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")


@dataclass(frozen=True)
class Labels:
    title: str
    x: str = ""
    y: str = ""
    legend: str = ""  # the legend title of a split chart


def render_bar(categories: Sequence[str], values: Sequence[float], labels: Labels) -> bytes:
    figure, axes = _canvas(labels)
    axes.bar(range(len(values)), values, color=_SERIES, width=0.7)
    _name_categories(axes, categories)
    return _to_png(figure)


def render_line(categories: Sequence[str], values: Sequence[float], labels: Labels) -> bytes:
    figure, axes = _canvas(labels)
    axes.plot(range(len(values)), values, color=_SERIES, linewidth=2, marker="o", markersize=4)
    _name_categories(axes, categories)
    return _to_png(figure)


def render_grouped_bar(
    categories: Sequence[str], series: Sequence[tuple[str, Sequence[float]]], labels: Labels
) -> bytes:
    figure, axes = _canvas(labels)
    width = _GROUP_WIDTH / len(series)
    for index, (name, values) in enumerate(series):
        shift = (index - (len(series) - 1) / 2) * width
        axes.bar(
            [position + shift for position in range(len(values))],
            values,
            width=width,
            color=_CATEGORICAL[index],
            label=name,
        )
    _name_categories(axes, categories)
    _legend(figure, labels)
    return _to_png(figure)


def render_lines(categories: Sequence[str], series: Sequence[tuple[str, Sequence[float]]], labels: Labels) -> bytes:
    figure, axes = _canvas(labels)
    for index, (name, values) in enumerate(series):
        axes.plot(
            range(len(values)), values, color=_CATEGORICAL[index], linewidth=2, marker="o", markersize=4, label=name
        )
    _name_categories(axes, categories)
    _legend(figure, labels)
    return _to_png(figure)


def render_pie(categories: Sequence[str], values: Sequence[float], labels: Labels) -> bytes:
    figure = _figure()
    axes = figure.subplots()
    colors = [_slice_color(index, name) for index, name in enumerate(categories)]
    axes.pie(
        values, colors=colors, startangle=90, counterclock=False, wedgeprops={"edgecolor": _SURFACE, "linewidth": 2}
    )
    axes.set_title(_short(labels.title, MAX_TITLE_CHARS), color=_INK, loc="left")
    total = math.fsum(values)
    names = [
        f"{_short(name, _MAX_LABEL_CHARS)} ({value / total:.0%})"
        for name, value in zip(categories, values, strict=True)
    ]
    legend = figure.legend(axes.patches, names, loc="center right", frameon=False)
    for text in legend.get_texts():
        text.set_color(_INK)
    return _to_png(figure)


def render_hist(values: Sequence[float], bins: int, labels: Labels) -> bytes:
    figure, axes = _canvas(labels)
    axes.hist(values, bins=bins, color=_SERIES, edgecolor=_SURFACE)
    return _to_png(figure)


def render_scatter(xs: Sequence[float], ys: Sequence[float], labels: Labels) -> bytes:
    figure, axes = _canvas(labels)
    axes.scatter(xs, ys, s=18, color=_SERIES, alpha=0.7, linewidths=0)
    return _to_png(figure)


# --- shared pieces ------------------------------------------------------------------------------


def _figure() -> Figure:
    figure = Figure(figsize=_FIGURE_INCHES, dpi=_DPI, facecolor=_SURFACE, layout="constrained")
    FigureCanvasAgg(figure)  # gives the figure a renderer; no pyplot, so no global state
    return figure


def _canvas(labels: Labels) -> tuple[Figure, Axes]:
    """A white figure with one quiet axes: no top/right frame, a light grid, soft axis text."""
    figure = _figure()
    axes = figure.subplots()
    axes.set_title(_short(labels.title, MAX_TITLE_CHARS), color=_INK, loc="left")
    axes.set_xlabel(_short(labels.x, MAX_TITLE_CHARS), color=_INK_SOFT)
    axes.set_ylabel(_short(labels.y, MAX_TITLE_CHARS), color=_INK_SOFT)
    axes.set_axisbelow(True)
    axes.grid(axis="y", color=_GRID, linewidth=1)
    axes.tick_params(colors=_INK_SOFT)
    for side in ("top", "right"):
        axes.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axes.spines[side].set_color(_GRID)
    return figure, axes


def _name_categories(axes: Axes, categories: Sequence[str]) -> None:
    """Label every n-th position so long lists stay readable; slant them when there are many."""
    step = math.ceil(len(categories) / _MAX_TICKS)
    positions = range(0, len(categories), step)
    axes.set_xticks(list(positions))
    slanted = len(categories) > _ROTATE_ABOVE
    axes.set_xticklabels(
        [_short(categories[i], _MAX_LABEL_CHARS) for i in positions],
        rotation=45 if slanted else 0,
        ha="right" if slanted else "center",
    )


def _legend(figure: Figure, labels: Labels) -> None:
    """Outside the plot on the right, so it never covers a bar or a line."""
    legend = figure.legend(loc="outside right upper", title=_short(labels.legend, MAX_TITLE_CHARS), frameon=False)
    legend.get_title().set_color(_INK)
    for text in legend.get_texts():
        text.set_color(_INK)


def _slice_color(index: int, name: str) -> str:
    if name == OTHER_LABEL or index >= len(_CATEGORICAL):
        return _NEUTRAL
    return _CATEGORICAL[index]


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _to_png(figure: Figure) -> bytes:
    buffer = io.BytesIO()
    figure.savefig(buffer, format="png")
    return buffer.getvalue()
