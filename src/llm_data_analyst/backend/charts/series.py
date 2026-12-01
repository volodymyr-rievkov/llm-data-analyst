"""Turns a grouped table into the categories and values of a bar, line, pie or split chart."""

import math
from dataclasses import dataclass

import pandas as pd

from llm_data_analyst.backend.charts.render import OTHER_LABEL
from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.tools.cells import format_cell

_MERGEABLE_AGGS = frozenset({"sum", "count"})  # an "Other" total only makes sense for these


@dataclass(frozen=True)
class ChartSeries:
    categories: list[str]
    amounts: list[float]
    hidden: int  # groups left out of the chart (merged into Other or dropped)
    merged: bool
    table: pd.DataFrame  # what was plotted, same columns as the input


def build_series(
    table: pd.DataFrame, *, agg: str, limit: int | None, chronological: bool, settings: Settings
) -> ChartSeries:
    """Expects groups sorted by value, label in the first column and value in the last."""
    label, value = table.columns[0], table.columns[-1]
    present = table.dropna(subset=[value])
    kept = present if limit is None else present.head(limit)
    rest = present.iloc[len(kept) :]
    if chronological:
        kept = kept.sort_values(label, kind="stable")
    merged = not rest.empty and agg in _MERGEABLE_AGGS
    if merged:
        other = pd.DataFrame({label: [OTHER_LABEL], value: [rest[value].sum()]})
        kept = pd.concat([kept, other])
    plotted = kept.reset_index(drop=True)
    categories = [format_cell(cell, settings.max_cell_chars) for cell in plotted[label]]
    return ChartSeries(categories, plotted[value].astype("float64").tolist(), len(rest), merged, plotted)


@dataclass(frozen=True)
class SplitSeries:
    categories: list[str]
    names: list[str]
    values: list[list[float]]  # one list per name, aligned with categories
    hidden: int
    table: pd.DataFrame  # the plotted rows in long format: category order, then name order


def build_split_series(
    table: pd.DataFrame, *, limit: int | None, chronological: bool, settings: Settings
) -> SplitSeries:
    """Expects a long table: x in the first column, the series in the second, the value in the last."""
    x, name, value = table.columns[0], table.columns[1], table.columns[-1]
    present = table.dropna(subset=[value])
    order = _category_order(present, x, value, chronological=chronological)
    kept = order if limit is None else order[:limit]
    names = _name_order(present[name], settings)
    plotted = present[present[x].isin(kept)]
    plotted = _in_plot_order(plotted, x, name, kept, [raw for raw, _ in names])
    amounts = {(cell, key): amount for cell, key, amount in zip(plotted[x], plotted[name], plotted[value], strict=True)}
    return SplitSeries(
        categories=[format_cell(cell, settings.max_cell_chars) for cell in kept],
        names=[shown for _, shown in names],
        values=[[amounts.get((cell, raw), math.nan) for cell in kept] for raw, _ in names],
        hidden=len(order) - len(kept),
        table=plotted.reset_index(drop=True),
    )


def _category_order(present: pd.DataFrame, x: str, value: str, *, chronological: bool) -> list[object]:
    """Every x ascending for a trend; otherwise the biggest total first, ties by x ascending."""
    if chronological:
        return sorted(present[x].unique())
    totals = present.groupby(x, sort=True)[value].sum().reset_index()
    return totals.sort_values(value, ascending=False, kind="stable")[x].tolist()


def _name_order(names: pd.Series, settings: Settings) -> list[tuple[object, str]]:
    shown = [(raw, format_cell(raw, settings.max_cell_chars)) for raw in names.unique()]
    return sorted(shown, key=lambda pair: pair[1])


def _in_plot_order(
    rows: pd.DataFrame, x: str, name: str, categories: list[object], names: list[object]
) -> pd.DataFrame:
    category_rank = {raw: rank for rank, raw in enumerate(categories)}
    name_rank = {raw: rank for rank, raw in enumerate(names)}
    keys = pd.DataFrame({"c": rows[x].map(category_rank), "n": rows[name].map(name_rank)}, index=rows.index)
    return rows.loc[keys.sort_values(["c", "n"], kind="stable").index]
