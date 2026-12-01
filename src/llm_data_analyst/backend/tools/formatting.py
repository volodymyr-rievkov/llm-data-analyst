"""Turns a table into capped, fenced CSV text for the model."""

import csv
import io

import pandas as pd

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.delimiters import DATA_CLOSE, DATA_OPEN, strip_tags
from llm_data_analyst.backend.tools.cells import format_cell

_FENCE_NEWLINES = 2  # the two line breaks around the body
_TRUNCATED = "\n[truncated]"


def format_table(
    df: pd.DataFrame, settings: Settings, total: int | None = None, prefix: str = "", max_rows: int | None = None
) -> str:
    """`prefix` plus a fenced CSV of the first rows that fit the caps, so the whole text fits the cap.

    `total` is the real row count if `df` is already cut. `max_rows` replaces the row cap setting.
    The fence is always closed.
    """
    total = len(df) if total is None else total
    room = settings.max_result_chars - len(prefix)
    row_cap = settings.max_result_rows if max_rows is None else max_rows
    shown = _rows_that_fit(df, settings, total, (room, row_cap))
    table = _render(df, shown, total, settings)
    return prefix + (table if len(table) <= room else _squeeze(df, total, settings, room))


def fence_text(body: str, settings: Settings) -> str:
    """Free-form lines (already made from data) wrapped in the data fence, cut to fit the character cap."""
    room = settings.max_result_chars - len(DATA_OPEN) - len(DATA_CLOSE) - _FENCE_NEWLINES
    return f"{DATA_OPEN}\n{_cut(strip_tags(body), room)}\n{DATA_CLOSE}"


def cap_text(text: str, settings: Settings) -> str:
    """Cut a text to the character cap, marking the cut."""
    return _cut(text, settings.max_result_chars)


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return (text[: max(limit - len(_TRUNCATED), 0)] + _TRUNCATED)[: max(limit, 0)]


def _rows_that_fit(df: pd.DataFrame, settings: Settings, total: int, caps: tuple[int, int]) -> int:
    """Most rows within the (characters left, row cap) caps."""
    room, row_cap = caps
    shown = min(len(df), row_cap)
    while shown > 0 and len(_render(df, shown, total, settings)) > room:
        shown -= 1
    return shown


def _squeeze(df: pd.DataFrame, total: int, settings: Settings, room: int) -> str:
    """No row fits: keep as much of the header as there is room for, and still close the fence."""
    tail = f"{DATA_CLOSE}{_note(0, total)}"
    header = _to_csv(df.head(0), settings.max_cell_chars).rstrip("\n")
    kept = max(room - len(DATA_OPEN) - len(tail) - _FENCE_NEWLINES, 0)
    return f"{DATA_OPEN}\n{header[:kept]}\n{tail}"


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
