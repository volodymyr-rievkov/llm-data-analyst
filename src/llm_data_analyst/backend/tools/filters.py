"""Row filters the model can ask for: a fixed set of operators per column kind, no eval and no query strings."""

import math
import operator
from collections.abc import Callable
from functools import reduce
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from llm_data_analyst.backend.data.dates import parse_dates
from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.domain.models import ColumnKind
from llm_data_analyst.backend.tools.cells import format_number
from llm_data_analyst.backend.tools.columns import resolve_column

Scalar = str | int | float | bool
Operator = Literal["==", "=", "!=", ">", ">=", "<", "<=", "in", "contains"]

_MAX_IN_ITEMS = 100
_NUMBER = "a number"
_DATE = "a date (use YYYY-MM-DD, optionally with a time)"
_FLAG = "true or false"
_TEXT = "text"
_COMPARE: dict[str, Callable[[Any, Any], Any]] = {
    "==": operator.eq,
    "!=": operator.ne,
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
}
_ORDERED = ("==", "!=", ">", ">=", "<", "<=", "in")
_ALLOWED: dict[ColumnKind, tuple[str, ...]] = {
    "number": _ORDERED,
    "date": _ORDERED,
    "boolean": ("==", "!="),
    "text": ("==", "!=", "in", "contains"),
}


class Filter(BaseModel):
    """One condition on one column. All filters of a call must hold (AND)."""

    model_config = ConfigDict(extra="forbid")

    column: str = Field(description="Column name.")
    operator: Operator = Field(
        description="==, !=, >, >=, <, <=, in (value is a list) or contains (text only, case-insensitive substring)."
    )
    value: Scalar | list[Scalar] = Field(
        description="What to compare with. Write dates as YYYY-MM-DD. A date without a time covers the whole day."
    )

    @model_validator(mode="after")
    def _single_equals_means_equals(self) -> "Filter":
        if self.operator == "=":
            self.operator = "=="
        return self


def apply_filters(df: pd.DataFrame, filters: list[Filter]) -> pd.DataFrame:
    """The rows where every filter holds. Null cells never match."""
    mask = pd.Series(data=True, index=df.index)
    for condition in filters:
        mask &= _filter_mask(df, condition)
    return df[mask]


def _filter_mask(df: pd.DataFrame, condition: Filter) -> pd.Series:
    series = df[resolve_column(df, condition.column)]
    kind = column_kind(series)
    _check_operator(kind, condition.operator)
    operands = _operands(kind, condition.operator, condition.value)
    matched = _MASKS[kind](series, condition.operator, operands)
    return (series.notna() & matched).fillna(value=False).astype(bool)


def _check_operator(kind: ColumnKind, op: str) -> None:
    if op not in _ALLOWED[kind]:
        raise _wrong_operator(kind, op)


def _operands(kind: ColumnKind, op: str, value: Scalar | list[Scalar]) -> list[Scalar]:
    """The values to compare with, always as a list (one item unless the operator is `in`)."""
    if op == "in":
        return _check_list(value)
    if isinstance(value, list):
        raise _single_value_only(kind, op)
    return [value]


def _check_list(value: Scalar | list[Scalar]) -> list[Scalar]:
    if not isinstance(value, list):
        raise _needs_list()
    if not value:
        raise _empty_list()
    if len(value) > _MAX_IN_ITEMS:
        raise _too_many(len(value))
    return value


# --- one function per column kind: (column, operator, operands) -> matching rows ---------------


def _number_mask(series: pd.Series, op: str, operands: list[Scalar]) -> pd.Series:
    numbers = [_to_number(item) for item in operands]
    return series.isin(numbers) if op == "in" else _compare(op, series, numbers[0])


def _date_mask(series: pd.Series, op: str, operands: list[Scalar]) -> pd.Series:
    stamps = [_to_timestamp(item) for item in operands]
    if op == "in":
        return reduce(operator.or_, (_date_compare(series, "==", stamp) for stamp in stamps))
    return _date_compare(series, op, stamps[0])


def _boolean_mask(series: pd.Series, op: str, operands: list[Scalar]) -> pd.Series:
    return _compare(op, series, _to_flag(operands[0]))


def _text_mask(series: pd.Series, op: str, operands: list[Scalar]) -> pd.Series:
    texts = [_to_text(item) for item in operands]
    if op == "in":
        return series.isin(texts)
    if op == "contains":
        return series.str.contains(texts[0], case=False, regex=False)
    return _compare(op, series, texts[0])


_MASKS: dict[ColumnKind, Callable[[pd.Series, str, list[Scalar]], pd.Series]] = {
    "number": _number_mask,
    "date": _date_mask,
    "boolean": _boolean_mask,
    "text": _text_mask,
}


def _compare(op: str, column: pd.Series, operand: object) -> pd.Series:
    result: pd.Series = _COMPARE[op](column, operand)
    return result


def _date_compare(series: pd.Series, op: str, stamp: pd.Timestamp) -> pd.Series:
    """A date without a time compares whole days; a date with a time compares exact moments."""
    column = series.dt.normalize() if stamp == stamp.normalize() else series
    return _compare(op, column, stamp)


# --- value conversion ---------------------------------------------------------------------------


def _to_number(value: Scalar) -> float:
    number = _parse_float(value)
    if number is None or not math.isfinite(number):
        raise _not_a(_NUMBER, value)
    return number


def _parse_float(value: Scalar) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _to_timestamp(value: Scalar) -> pd.Timestamp:
    """Same reading as the loader: day first unless the value proves otherwise."""
    parsed = parse_dates(pd.Series([value])) if isinstance(value, str) else None
    if parsed is None:
        raise _not_a(_DATE, value)
    return pd.Timestamp(parsed.iloc[0])


def _to_flag(value: Scalar) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.casefold() in {"true", "false"}:
        return value.casefold() == "true"
    raise _not_a(_FLAG, value)


def _to_text(value: Scalar) -> str:
    if isinstance(value, bool):
        raise _not_a(_TEXT, value)
    return format_number(value) if isinstance(value, float) else str(value)


# --- messages the model reads and learns from ---------------------------------------------------


def _wrong_operator(kind: ColumnKind, op: str) -> ToolError:
    allowed = ", ".join(_ALLOWED[kind])
    return ToolError(f"Operator '{op}' does not work on a {kind} column. Allowed: {allowed}.")


def _single_value_only(kind: ColumnKind, op: str) -> ToolError:
    return ToolError(f"Operator '{op}' on a {kind} column takes a single value, not a list.")


def _needs_list() -> ToolError:
    return ToolError("Operator 'in' needs a list of values.")


def _empty_list() -> ToolError:
    return ToolError("The list for 'in' is empty.")


def _too_many(count: int) -> ToolError:
    return ToolError(f"The list for 'in' has {count} items; at most {_MAX_IN_ITEMS} are allowed.")


def _not_a(what: str, value: object) -> ToolError:
    return ToolError(f"{value!r} is not {what}.")
