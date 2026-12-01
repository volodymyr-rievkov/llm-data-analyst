"""Finds a column by the name the model gave, forgiving case but never guessing."""

import pandas as pd

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.tools.cells import format_cell

_NAME_CHARS = 60


def resolve_column(df: pd.DataFrame, name: str) -> str:
    """The real column name: exact match first, then a unique case-insensitive one."""
    columns = [str(column) for column in df.columns]
    if name in columns:
        return name
    matches = [column for column in columns if column.casefold() == name.casefold()]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise _ambiguous(name, matches)
    raise _unknown(name, columns)


def resolve_columns(df: pd.DataFrame, names: list[str]) -> list[str]:
    return [resolve_column(df, name) for name in names]


def _names(columns: list[str]) -> str:
    return ", ".join(_safe(column) for column in columns)


def _safe(name: str) -> str:
    """Column names come from the file, so they are cleaned like any other cell."""
    return format_cell(name, _NAME_CHARS)


def _ambiguous(name: str, matches: list[str]) -> ToolError:
    return ToolError(f"Column name {_safe(name)} is ambiguous. Matches: {_names(matches)}.")


def _unknown(name: str, columns: list[str]) -> ToolError:
    return ToolError(f"Unknown column {_safe(name)}. Columns: {_names(columns)}.")
