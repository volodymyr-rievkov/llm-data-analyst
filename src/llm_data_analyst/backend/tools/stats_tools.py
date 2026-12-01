"""Tools that look for unusual values and for columns that move together."""

import itertools
from dataclasses import dataclass

import numpy as np
import pandas as pd
from pydantic import Field

from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.domain.models import ToolContext, ToolOutput
from llm_data_analyst.backend.tools.cells import format_cell, format_number
from llm_data_analyst.backend.tools.columns import resolve_column
from llm_data_analyst.backend.tools.formatting import fence_text, format_table
from llm_data_analyst.backend.tools.limits import resolve_limit
from llm_data_analyst.backend.tools.tool import Tool, ToolArgs

_DEFAULT_OUTLIER_LIMIT = 10
_MIN_OUTLIER_VALUES = 4
_MIN_PAIR_ROWS = 3
_IQR_FACTOR = 1.5
_NO_SPREAD = "There is no spread (Q1 equals Q3), so no outliers are reported."
_NOT_AVAILABLE = "n/a"


class FindOutliersArgs(ToolArgs):
    column: str = Field(description="Number column to check for unusually high or low values.")
    limit: int | None = Field(default=None, ge=1, description="Most outliers to list (default 10).")


class CorrelationArgs(ToolArgs):
    columns: list[str] = Field(
        min_length=2,
        max_length=10,
        description="Two to ten different number columns to compare in pairs.",
    )


@dataclass(frozen=True)
class _Fences:
    """The interquartile range rule: a value is an outlier beyond 1.5 times the IQR from the quartiles."""

    q1: float
    q3: float

    @property
    def iqr(self) -> float:
        return self.q3 - self.q1

    @property
    def lower(self) -> float:
        return self.q1 - _IQR_FACTOR * self.iqr

    @property
    def upper(self) -> float:
        return self.q3 + _IQR_FACTOR * self.iqr


# --- find_outliers ------------------------------------------------------------------------------


def find_outliers(ctx: ToolContext, args: FindOutliersArgs) -> ToolOutput:
    limit = resolve_limit(args.limit, _DEFAULT_OUTLIER_LIMIT, ctx.settings)
    name = _number_column(ctx.df, args.column)
    values = ctx.df[name].astype("float64")
    if values.count() < _MIN_OUTLIER_VALUES:
        raise _too_few_values(name)
    fences = _Fences(q1=float(values.quantile(0.25)), q3=float(values.quantile(0.75)))
    label = format_cell(name, ctx.settings.max_cell_chars)
    lines = [f"column: {label}", _quartile_line(fences)]
    if fences.iqr == 0:
        return ToolOutput(text="\n".join([*lines, _NO_SPREAD]), summary=f"no spread in {label}")
    found = _outliers(values, fences)
    lines += [_bounds_line(fences), f"outliers: {len(found)}"]
    if not found.empty:
        lines.append(format_table(found.head(limit), ctx.settings, total=len(found)))
    return ToolOutput(text="\n".join(lines), summary=f"{len(found)} outliers in {label}")


def _outliers(values: pd.Series, fences: _Fences) -> pd.DataFrame:
    """Outlier rows (1-based position in the data), the furthest from the bounds first, ties by row."""
    distance = (fences.lower - values).clip(lower=0) + (values - fences.upper).clip(lower=0)
    table = pd.DataFrame(
        {"row": np.arange(1, len(values) + 1), "value": values.to_numpy(), "distance": distance.to_numpy()}
    )
    found = table[table["distance"] > 0].sort_values("distance", ascending=False, kind="stable")
    return found[["row", "value"]].reset_index(drop=True)


def _quartile_line(fences: _Fences) -> str:
    return f"q1: {format_number(fences.q1)}, q3: {format_number(fences.q3)}, iqr: {format_number(fences.iqr)}"


def _bounds_line(fences: _Fences) -> str:
    return f"lower bound: {format_number(fences.lower)}, upper bound: {format_number(fences.upper)}"


# --- correlation --------------------------------------------------------------------------------


def correlation(ctx: ToolContext, args: CorrelationArgs) -> ToolOutput:
    names = [_number_column(ctx.df, name) for name in args.columns]
    if len(set(names)) != len(names):
        raise _repeated_column()
    pairs = [_pair_line(ctx, a, b) for a, b in itertools.combinations(names, 2)]
    ranked = sorted(pairs, key=lambda pair: -abs(pair[0]) if pair[0] is not None else float("inf"))
    body = "\n".join(line for _, line in ranked)
    return ToolOutput(text=fence_text(body, ctx.settings), summary=f"{len(pairs)} pairs")


def _pair_line(ctx: ToolContext, first: str, second: str) -> tuple[float | None, str]:
    """The Pearson correlation of two columns over the rows where both have a value, and its report line."""
    shared = ctx.df[[first, second]].dropna().astype("float64")
    r = _pearson(shared)
    shown = _NOT_AVAILABLE if r is None else format_number(r)
    limit = ctx.settings.max_cell_chars
    return r, f"{format_cell(first, limit)} vs {format_cell(second, limit)}: {shown} (n={len(shared)})"


def _pearson(shared: pd.DataFrame) -> float | None:
    if len(shared) < _MIN_PAIR_ROWS:
        return None
    r = shared.iloc[:, 0].corr(shared.iloc[:, 1])
    return None if pd.isna(r) else float(r)


# --- shared -------------------------------------------------------------------------------------


def _number_column(df: pd.DataFrame, requested: str) -> str:
    name = resolve_column(df, requested)
    kind = column_kind(df[name])
    if kind != "number":
        raise _not_a_number_column(name, kind)
    return name


def _not_a_number_column(name: str, kind: str) -> ToolError:
    return ToolError(f"'{format_cell(name, 60)}' is a {kind} column. This tool needs number columns.")


def _too_few_values(name: str) -> ToolError:
    return ToolError(
        f"Column '{format_cell(name, 60)}' needs at least {_MIN_OUTLIER_VALUES} values that are not empty."
    )


def _repeated_column() -> ToolError:
    return ToolError("columns names the same column more than once.")


FIND_OUTLIERS = Tool(
    name="find_outliers",
    description=(
        "Find unusually high or low values in a number column with the interquartile range rule. "
        "Reports the bounds, how many outliers there are and the most extreme ones with their row numbers."
    ),
    args_model=FindOutliersArgs,
    run=find_outliers,
)
CORRELATION = Tool(
    name="correlation",
    description=(
        "Measure how strongly pairs of number columns move together (Pearson, from -1 to 1). "
        "Use it for 'is X related to Y' questions."
    ),
    args_model=CorrelationArgs,
    run=correlation,
)
