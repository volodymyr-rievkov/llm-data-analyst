"""Turns a column of text into a typed column: boolean, number or date, otherwise it stays text."""

import re
from collections.abc import Callable

import pandas as pd

from llm_data_analyst.backend.data.dates import parse_dates

# Sign, integer digits, decimals and exponent as the spec describes; ids and zip-like values stay text.
_NUMBER = re.compile(r"[+-]?(?:(?:0|[1-9]\d{0,14})(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d{1,2})?")
_BOOLEANS = {"true": True, "false": False}

Parser = Callable[[pd.Series], pd.Series | None]


def parse_column(values: pd.Series, *, decimal_comma: bool) -> pd.Series:
    """Try boolean, number, then date. A column that fits none of them is returned unchanged."""
    if values.isna().all():
        return values
    parsers: tuple[Parser, ...] = (_as_boolean, lambda v: _as_number(v, decimal_comma=decimal_comma), parse_dates)
    for parser in parsers:
        parsed = parser(values)
        if parsed is not None:
            return parsed
    return values


def _as_boolean(values: pd.Series) -> pd.Series | None:
    lowered = values.str.lower()
    if not lowered.dropna().isin(_BOOLEANS).all():
        return None
    return lowered.map(_BOOLEANS).astype("boolean")


def _as_number(values: pd.Series, *, decimal_comma: bool) -> pd.Series | None:
    cleaned = values.str.replace(",", ".", regex=False) if decimal_comma else values
    present = cleaned.dropna()
    if not present.map(lambda value: _NUMBER.fullmatch(value) is not None).all():
        return None
    numbers = pd.to_numeric(cleaned)
    if present.str.contains(r"[.eE]", regex=True).any():
        return numbers.astype("float64")
    return numbers.astype("Int64")
