"""Date detection for text columns: a strict gate first, then pandas parsing in a single, consistent order."""

import re

import pandas as pd

# Three digit groups joined by - . / or space, e.g. 2024-03-05, 5.3.24, 05/03/2024 14:30.
_GATE = re.compile(r"(\d{1,4})[-./ ](\d{1,2})[-./ ]\d{1,4}(?!\d)")
_ISO_START = re.compile(r"\d{4}\D")
_MAX_MONTH = 12


def parse_dates(values: pd.Series) -> pd.Series | None:
    """Return a naive datetime column, or None if any non-null value is not a date."""
    present = values.dropna()
    if present.empty or not _all_pass_gate(present):
        return None
    day_first = _resolve_day_first(present)
    if day_first is None:
        return None
    parsed = _parse(values.reset_index(drop=True), day_first=day_first)
    if parsed is None:
        return None
    parsed.index = values.index
    parsed.name = values.name
    return parsed


def _all_pass_gate(present: pd.Series) -> bool:
    return all(_GATE.match(value) for value in present)


def _is_iso_style(values: pd.Series) -> pd.Series:
    return values.map(lambda value: isinstance(value, str) and _ISO_START.match(value) is not None).astype(bool)


def _resolve_day_first(present: pd.Series) -> bool | None:
    """Day-first unless a second part above 12 proves month-first; None if both orders are proven."""
    parts = _leading_parts(present[~_is_iso_style(present)])
    day_proven = any(first > _MAX_MONTH for first, _ in parts)
    month_proven = any(second > _MAX_MONTH for _, second in parts)
    if day_proven and month_proven:
        return None
    return not month_proven


def _leading_parts(values: pd.Series) -> list[tuple[int, int]]:
    matches = (_GATE.match(value) for value in values)
    return [(int(match.group(1)), int(match.group(2))) for match in matches if match]


def _parse(values: pd.Series, *, day_first: bool) -> pd.Series | None:
    """ISO-style values are always read year-first, as dateutil would swap their month and day."""
    iso = _is_iso_style(values.fillna(""))
    try:
        parts = [_to_datetime(values[iso], day_first=False), _to_datetime(values[~iso], day_first=day_first)]
    except (ValueError, OverflowError):
        return None
    combined: pd.Series = pd.concat(parts).reindex(values.index)
    return combined


def _to_datetime(values: pd.Series, *, day_first: bool) -> pd.Series:
    parsed = pd.to_datetime(values, format="mixed", dayfirst=day_first, utc=True)
    return parsed.dt.tz_localize(None)
