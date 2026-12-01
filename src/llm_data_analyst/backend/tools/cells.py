"""Turns one value of a table into short, safe text for the model."""

import math
import re
from typing import Any

import numpy as np
import pandas as pd

from llm_data_analyst.backend.delimiters import strip_tags

# Every kind of line break by code point: LF, VT, FF, CR, three separators, NEL, LS and PS.
_BREAK_CODES = (0x0A, 0x0B, 0x0C, 0x0D, 0x1C, 0x1D, 0x1E, 0x85, 0x2028, 0x2029)
_BREAK_CHARS = "".join(chr(code) for code in _BREAK_CODES)
# CR LF is matched first, so a Windows line break becomes one space and not two.
_LINE_BREAKS = re.compile(f"{chr(0x0D)}{chr(0x0A)}|[{_BREAK_CHARS}]")
_ELLIPSIS = "…"
DECIMALS = 4
NAME_CHARS = 60
NOT_AVAILABLE = "n/a"


def format_number(value: float) -> str:
    """Round to the shared number of decimals and drop trailing zeros, so 3.0 reads `3`."""
    if not math.isfinite(value):
        return str(value)
    text = f"{value:.{DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def format_cell(value: Any, max_chars: int) -> str:  # noqa: ANN401
    """Nulls are empty; other values are formatted by type; text is cleaned and cut to `max_chars`."""
    if pd.isna(value):
        return ""
    formatted = _format_scalar(value)
    return formatted if formatted is not None else _clean_text(str(value), max_chars)


def _format_scalar(value: Any) -> str | None:  # noqa: ANN401
    """Booleans, dates and numbers; None for anything else."""
    if isinstance(value, bool | np.bool_):
        return "true" if value else "false"
    if isinstance(value, pd.Timestamp):
        return _format_timestamp(value)
    if isinstance(value, int | np.integer):
        return str(int(value))
    if isinstance(value, float | np.floating):
        return format_number(float(value))
    return None


def _format_timestamp(value: pd.Timestamp) -> str:
    return str(value.date()) if value == value.normalize() else str(value)


def _clean_text(text: str, max_chars: int) -> str:
    """One line, no fence tags, at most `max_chars` characters."""
    text = strip_tags(_LINE_BREAKS.sub(" ", text))
    return text if len(text) <= max_chars else text[: max_chars - 1] + _ELLIPSIS
