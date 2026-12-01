"""Turns a grouped table into the categories and values of a bar, line or pie chart."""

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
