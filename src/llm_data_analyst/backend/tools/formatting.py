"""Turns a table into capped, fenced CSV text for the model."""

import csv
import io

import pandas as pd

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.delimiters import DATA_CLOSE, DATA_OPEN
from llm_data_analyst.backend.tools.cells import format_cell

_TRUNCATED = "\n[truncated]"


def format_table(df: pd.DataFrame, settings: Settings, total: int | None = None) -> str:
    """Fenced CSV of the first rows that fit the caps. `total` is the real row count if `df` is already cut."""
    total = len(df) if total is None else total
    shown = _rows_that_fit(df, settings, total)
    return cap_text(_render(df, shown, total, settings), settings)


def cap_text(text: str, settings: Settings) -> str:
    """Cut a text to the character cap, marking the cut."""
    limit = settings.max_result_chars
    if len(text) <= limit:
        return text
    return (text[: max(limit - len(_TRUNCATED), 0)] + _TRUNCATED)[:limit]


def _rows_that_fit(df: pd.DataFrame, settings: Settings, total: int) -> int:
    shown = min(len(df), settings.max_result_rows)
    while shown > 0 and len(_render(df, shown, total, settings)) > settings.max_result_chars:
        shown -= 1
    return shown


def _render(df: pd.DataFrame, shown: int, total: int, settings: Settings) -> str:
    body = _to_csv(df.head(shown), settings.max_cell_chars)
    return f"{DATA_OPEN}\n{body}{DATA_CLOSE}{_note(shown, total)}"


def _note(shown: int, total: int) -> str:
    if total == 0:
        return "\n[no rows]"
    if shown < total:
        return f"\n[truncated: showing {shown} of {total} rows]"
    return ""


def _to_csv(df: pd.DataFrame, max_cell_chars: int) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([format_cell(str(name), max_cell_chars) for name in df.columns])
    for row in df.itertuples(index=False, name=None):
        writer.writerow([format_cell(value, max_cell_chars) for value in row])
    return buffer.getvalue()
