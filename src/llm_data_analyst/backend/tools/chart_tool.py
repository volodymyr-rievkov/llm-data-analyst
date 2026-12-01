"""The make_chart tool: prepares the numbers for one chart, draws it and tells the model what was plotted."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal

import pandas as pd
from pydantic import Field

from llm_data_analyst.backend.charts import render
from llm_data_analyst.backend.charts.points import histogram_table, sample_pairs
from llm_data_analyst.backend.charts.render import Labels
from llm_data_analyst.backend.charts.series import ChartSeries, SplitSeries, build_series, build_split_series
from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.data.stats import pearson
from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.domain.models import Chart, ToolContext, ToolOutput
from llm_data_analyst.backend.tools.cells import NAME_CHARS, NOT_AVAILABLE, format_cell, format_number
from llm_data_analyst.backend.tools.columns import resolve_column
from llm_data_analyst.backend.tools.filters import Filter, apply_filters
from llm_data_analyst.backend.tools.formatting import format_table
from llm_data_analyst.backend.tools.grouping import Agg, DateBucket, GroupSpec, aggregate_groups
from llm_data_analyst.backend.tools.tool import Tool, ToolArgs

MAX_SERIES = 8  # the number of colours in render._CATEGORICAL
_SPLIT_KINDS = ("bar", "line")

ChartKind = Literal["bar", "line", "pie", "hist", "scatter"]

_ALLOWED_X_KINDS = {
    "line": ("date", "number"),
    "pie": ("text", "boolean", "date"),
    "hist": ("number",),
    "scatter": ("number",),
}


class ChartArgs(ToolArgs):
    kind: ChartKind = Field(description="bar and pie compare groups, line shows a trend, hist a distribution.")
    x: str = Field(description="Column for the horizontal axis (or the one to bin, for hist).")
    y: str | None = Field(
        default=None,
        description="Number column to plot. Optional for bar, line and pie (then rows are counted); needed for "
        "scatter; not allowed for hist.",
    )
    agg: Agg = Field(default="sum", description="How to combine y within each group. Ignored for hist and scatter.")
    filters: list[Filter] = Field(
        default_factory=list, description="Conditions that must all hold (AND). Leave empty to use every row."
    )
    date_bucket: DateBucket | None = Field(
        default=None, description="Group a date x by day, month or year. A line over dates defaults to month."
    )
    series: str | None = Field(
        default=None,
        description="Optional second column for bar and line charts: one bar per value side by side, or one line per "
        "value (for example gender or product). Not for pie, hist or scatter.",
    )
    bins: int = Field(default=10, ge=1, le=50, description="Number of bins for hist.")
    title: str | None = Field(default=None, description="Chart title. Leave empty for an automatic one.")


@dataclass(frozen=True)
class _Request:
    """Everything a chart kind needs: the filtered rows, the resolved column names and the labels."""

    rows: pd.DataFrame
    args: ChartArgs
    x: str
    y: str | None
    series: str | None
    labels: Labels
    settings: Settings


@dataclass(frozen=True)
class _Plot:
    """The picture plus the plotted numbers: a note, then a table (or the note alone when there is none)."""

    png: bytes
    note: str = ""
    table: pd.DataFrame | None = None


def make_chart(ctx: ToolContext, args: ChartArgs) -> ToolOutput:
    if ctx.chart_count >= ctx.settings.max_charts:
        raise _chart_limit(ctx.settings.max_charts)
    rows = apply_filters(ctx.df, args.filters)
    if rows.empty:
        raise _nothing_to_plot()
    request = _make_request(rows, args, ctx.settings)
    plot = _PLOTTERS[args.kind](request)
    number = ctx.chart_count + 1
    description = _describe(request)
    lead = f"Chart #{number} created: {args.kind}, {description}\n{plot.note}"
    return ToolOutput(
        text=lead if plot.table is None else format_table(plot.table, ctx.settings, prefix=lead),
        summary=f"{args.kind} chart: {description}",
        charts=[Chart(id=number, title=request.labels.title, png=plot.png)],
    )


def _make_request(rows: pd.DataFrame, args: ChartArgs, settings: Settings) -> _Request:
    x = resolve_column(rows, args.x)
    y = None if args.y is None else resolve_column(rows, args.y)
    series = _resolve_series(rows, args, x)
    request = _Request(rows, args, x, y, series, Labels(title=""), settings)  # names only; the labels are filled next
    title = (args.title or "").strip()[: render.MAX_TITLE_CHARS] or _describe(request)
    labels = Labels(title=title, x=_clean(x), y=_value_label(request), legend=_clean(series or ""))
    return replace(request, labels=labels)


# --- one function per chart kind ----------------------------------------------------------------


def _plot_bar(request: _Request) -> _Plot:
    if request.series is not None:
        return _plot_split(request, chronological=False)
    series = _series(request, _group_table(request))
    return _grouped_plot(render.render_bar(series.categories, series.amounts, request.labels), series)


def _plot_line(request: _Request) -> _Plot:
    _check_x_kind(request)
    if request.series is not None:
        return _plot_split(request, chronological=True)
    series = _series(request, _group_table(request), chronological=True)
    return _grouped_plot(render.render_line(series.categories, series.amounts, request.labels), series)


def _plot_pie(request: _Request) -> _Plot:
    _check_x_kind(request)
    table = _group_table(request)
    _check_pie_values(table[table.columns[-1]])
    series = _series(request, table)
    return _grouped_plot(render.render_pie(series.categories, series.amounts, request.labels), series)


def _plot_hist(request: _Request) -> _Plot:
    if request.y is not None:
        raise _hist_with_y()
    _check_x_kind(request)
    values = request.rows[request.x].dropna().astype("float64")
    if values.empty:
        raise _nothing_to_plot()
    png = render.render_hist(values.tolist(), request.args.bins, request.labels)
    return _Plot(png, table=histogram_table(values, request.args.bins))


def _plot_scatter(request: _Request) -> _Plot:
    if request.y is None:
        raise _scatter_without_y()
    _check_x_kind(request)
    _check_kind(request.rows, request.y, ("number",), "scatter")
    pairs = request.rows[[request.x, request.y]].dropna().astype("float64")
    if pairs.empty:
        raise _nothing_to_plot()
    shown = sample_pairs(pairs, request.settings.scatter_max_points)
    png = render.render_scatter(shown.iloc[:, 0].tolist(), shown.iloc[:, 1].tolist(), request.labels)
    return _Plot(png, note=_scatter_detail(pairs, shown))


_PLOTTERS: dict[str, Callable[[_Request], _Plot]] = {
    "bar": _plot_bar,
    "line": _plot_line,
    "pie": _plot_pie,
    "hist": _plot_hist,
    "scatter": _plot_scatter,
}


# --- grouped charts (bar, line, pie) ------------------------------------------------------------


def _group_table(request: _Request) -> pd.DataFrame:
    """Every group, biggest first. Line charts over dates default to monthly buckets."""
    if request.y is not None:
        _check_kind(request.rows, request.y, ("number",), request.args.kind)
    bucket = request.args.date_bucket
    if bucket is None and request.args.kind == "line" and column_kind(request.rows[request.x]) == "date":
        bucket = "month"
    group_by = (request.x,) if request.series is None else (request.x, request.series)
    spec = GroupSpec(group_by=group_by, metric=request.y, agg=_agg(request), date_bucket=bucket, sort="value_desc")
    return aggregate_groups(request.rows, spec)


def _plot_split(request: _Request, *, chronological: bool) -> _Plot:
    """One bar or line per value of the series column; the data shape is in specs/answer-quality/SPEC.md."""
    split = build_split_series(
        _group_table(request),
        limit=None if chronological else request.settings.chart_top_n,
        chronological=chronological,
        settings=request.settings,
    )
    if not split.categories:
        raise _nothing_to_plot()
    draw = render.render_lines if chronological else render.render_grouped_bar
    png = draw(split.categories, list(zip(split.names, split.values, strict=True)), request.labels)
    return _split_plot(png, split)


def _split_plot(png: bytes, split: SplitSeries) -> _Plot:
    note = f"{split.hidden} more groups are not shown\n" if split.hidden else ""
    return _Plot(png, note=note, table=split.table)


def _series(request: _Request, table: pd.DataFrame, *, chronological: bool = False) -> ChartSeries:
    """Top-N groups, except a chronological series (a trend), which keeps every point."""
    series = build_series(
        table,
        agg=_agg(request),
        limit=None if chronological else request.settings.chart_top_n,
        chronological=chronological,
        settings=request.settings,
    )
    if not series.categories:
        raise _nothing_to_plot()
    return series


def _grouped_plot(png: bytes, series: ChartSeries) -> _Plot:
    if series.hidden == 0:
        return _Plot(png, table=series.table)
    what = "merged into Other" if series.merged else "not shown"
    return _Plot(png, note=f"{series.hidden} more groups are {what}\n", table=series.table)


def _check_pie_values(values: pd.Series) -> None:
    if (values < 0).any():
        raise _negative_pie()
    if values.sum() <= 0:
        raise _empty_pie()


def _scatter_detail(pairs: pd.DataFrame, shown: pd.DataFrame) -> str:
    points = f"points: {len(shown)}"
    if len(shown) < len(pairs):
        points += f" (sampled from {len(pairs)})"
    r = pearson(pairs)
    return f"{points}\npearson r: {NOT_AVAILABLE if r is None else format_number(r)}"


# --- naming -------------------------------------------------------------------------------------


def _agg(request: _Request) -> Agg:
    return request.args.agg if request.y is not None else "count"


def _value_label(request: _Request) -> str:
    kind = request.args.kind
    if kind == "scatter":
        return _clean(request.y or "")
    if kind == "hist" or request.y is None:
        return "count"
    return f"{request.args.agg} of {_clean(request.y)}"


def _describe(request: _Request) -> str:
    kind, x = request.args.kind, _clean(request.x)
    if kind == "hist":
        return f"distribution of {x}"
    if kind == "scatter":
        return f"{_clean(request.y or '')} vs {x}"
    split = "" if request.series is None else f" and {_clean(request.series)}"
    return f"{_value_label(request)} by {x}{split}"


def _clean(name: str) -> str:
    return format_cell(name, NAME_CHARS)


# --- checks -------------------------------------------------------------------------------------


def _resolve_series(rows: pd.DataFrame, args: ChartArgs, x: str) -> str | None:
    """The real series column name after the series checks, or None when there is no series."""
    if args.series is None:
        return None
    if args.kind not in _SPLIT_KINDS:
        raise _series_kind()
    series = resolve_column(rows, args.series)
    if series == x:
        raise _series_is_x()
    _check_series_column(rows[series], series)
    return series


def _check_series_column(values: pd.Series, name: str) -> None:
    kind = column_kind(values)
    if kind not in ("text", "boolean"):
        raise _series_wrong_kind(name, kind)
    count = values.dropna().nunique()
    if count > MAX_SERIES:
        raise _too_many_series(name, count)


def _check_x_kind(request: _Request) -> None:
    _check_kind(request.rows, request.x, _ALLOWED_X_KINDS[request.args.kind], request.args.kind)


def _check_kind(rows: pd.DataFrame, name: str, allowed: tuple[str, ...], chart: str) -> None:
    kind = column_kind(rows[name])
    if kind not in allowed:
        raise _wrong_kind(chart, name, kind, allowed)


def _wrong_kind(chart: str, name: str, kind: str, allowed: tuple[str, ...]) -> ToolError:
    options = f"{', '.join(allowed[:-1])} or {allowed[-1]}" if len(allowed) > 1 else allowed[0]
    return ToolError(f"A {chart} chart needs a {options} column, but '{_clean(name)}' is a {kind} column.")


def _series_kind() -> ToolError:
    return ToolError("series works only with bar and line charts.")


def _series_is_x() -> ToolError:
    return ToolError("series must be a different column from x.")


def _series_wrong_kind(name: str, kind: str) -> ToolError:
    return ToolError(f"series needs a text or boolean column, but '{_clean(name)}' is a {kind} column.")


def _too_many_series(name: str, count: int) -> ToolError:
    return ToolError(
        f"series '{_clean(name)}' has {count} values, but a chart shows at most {MAX_SERIES}. "
        "Filter it to fewer values first."
    )


def _chart_limit(limit: int) -> ToolError:
    return ToolError(f"The limit of {limit} charts for this question is reached. Answer with the charts you have.")


def _nothing_to_plot() -> ToolError:
    return ToolError("There are no rows to plot. Check the filters and the columns.")


def _hist_with_y() -> ToolError:
    return ToolError("A hist chart takes no y column. Leave y empty.")


def _scatter_without_y() -> ToolError:
    return ToolError("A scatter chart needs a y column.")


def _negative_pie() -> ToolError:
    return ToolError("A pie chart cannot show negative values. Use a bar chart instead.")


def _empty_pie() -> ToolError:
    return ToolError("A pie chart needs values that add up to more than zero. Use a bar chart instead.")


CHART = Tool(
    name="make_chart",
    description=(
        "Draw one chart for the user: bar or pie to compare groups, line for a trend over dates or numbers, "
        "hist for a distribution, scatter for two number columns. You get the plotted numbers back, not the image."
    ),
    args_model=ChartArgs,
    run=make_chart,
)
