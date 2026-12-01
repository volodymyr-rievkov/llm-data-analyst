"""Plain-text statistics for one column, by column kind."""

from collections.abc import Callable
from typing import Any

import pandas as pd

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.domain.models import ColumnKind
from llm_data_analyst.backend.tools.cells import NOT_AVAILABLE, format_cell
from llm_data_analyst.backend.tools.formatting import format_table

_TOP_VALUES = 10
_CATEGORY_KINDS: tuple[ColumnKind, ...] = ("boolean", "text")


def describe_series(name: str, series: pd.Series, settings: Settings) -> str:
    """Header, count and nulls, then the lines that fit the column's kind (a top-values table for categories)."""
    kind = column_kind(series)
    lines = [
        f"column: {format_cell(name, settings.max_cell_chars)} ({kind})",
        f"count: {series.count()}",
        f"nulls: {series.isna().sum()}",
    ]
    if kind in _CATEGORY_KINDS:
        lines += [f"distinct: {series.nunique()}", "top values:"]
        return format_table(_top_values(series), settings, prefix="\n".join(lines) + "\n")
    return "\n".join([*lines, *_KIND_LINES[kind](series, settings)])


def _number_lines(series: pd.Series, settings: Settings) -> list[str]:
    stats = {
        "min": series.min(),
        "max": series.max(),
        "mean": series.mean(),
        "median": series.median(),
        "std": series.std(),
    }
    return _labelled(stats, settings)


def _date_lines(series: pd.Series, settings: Settings) -> list[str]:
    stats = {"earliest": series.min(), "latest": series.max(), "distinct": series.nunique()}
    return _labelled(stats, settings)


def _top_values(series: pd.Series) -> pd.DataFrame:
    """Most common first; ties in value order, so the same column always gives the same list."""
    counts = series.value_counts().sort_index().sort_values(ascending=False, kind="stable")
    return counts.head(_TOP_VALUES).rename_axis("value").reset_index()


def _labelled(stats: dict[str, Any], settings: Settings) -> list[str]:
    return [f"{label}: {_show(value, settings)}" for label, value in stats.items()]


def _show(value: Any, settings: Settings) -> str:  # noqa: ANN401
    return NOT_AVAILABLE if pd.isna(value) else format_cell(value, settings.max_cell_chars)


_KIND_LINES: dict[ColumnKind, Callable[[pd.Series, Settings], list[str]]] = {
    "number": _number_lines,
    "date": _date_lines,
}
