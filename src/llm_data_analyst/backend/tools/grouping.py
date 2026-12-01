"""Group-and-aggregate core shared by the aggregate tool and the charts. See specs/data-tools/SPEC.md."""

from dataclasses import dataclass
from typing import Any, Literal

import pandas as pd

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.domain.models import ColumnKind
from llm_data_analyst.backend.tools.cells import DECIMALS
from llm_data_analyst.backend.tools.columns import resolve_column, resolve_columns
from llm_data_analyst.backend.tools.limits import resolve_limit

Agg = Literal["sum", "mean", "median", "min", "max", "count"]
DateBucket = Literal["day", "month", "year"]
Sort = Literal["value_desc", "value_asc", "group_asc", "group_desc"]

_MAX_GROUP_COLUMNS = 2
_DEFAULT_LIMIT = 20
_BUCKET_FORMATS = {"day": "%Y-%m-%d", "month": "%Y-%m", "year": "%Y"}
_METRIC_KINDS: dict[str, tuple[ColumnKind, ...]] = {
    "sum": ("number",),
    "mean": ("number", "boolean"),
    "median": ("number",),
    "min": ("number", "date"),
    "max": ("number", "date"),
}
_SHARE_AGGS = ("sum", "count")
_SHARE_DECIMALS = 2


@dataclass(frozen=True)
class GroupSpec:
    """What to group and how. Column names may be written in any case."""

    group_by: tuple[str, ...] = ()
    metric: str | None = None
    agg: Agg = "count"
    date_bucket: DateBucket | None = None
    sort: Sort | None = None
    limit: int | None = None
    as_share: bool = False


@dataclass(frozen=True)
class GroupResult:
    """The groups that fit the limit, and how many groups there were before the cut."""

    table: pd.DataFrame
    total_groups: int


@dataclass(frozen=True)
class _Plan:
    """A spec checked against the real columns: names resolved, value column named."""

    groups: list[str]
    metric: str | None
    agg: Agg
    bucket: DateBucket | None
    sort: Sort
    as_share: bool
    percent: bool
    value_name: str


def group_aggregate(df: pd.DataFrame, spec: GroupSpec, settings: Settings) -> GroupResult:
    """Aggregate, then keep the first `limit` groups."""
    limit = resolve_limit(spec.limit, _DEFAULT_LIMIT, settings)
    table = aggregate_groups(df, spec)
    return GroupResult(table=table.head(limit).reset_index(drop=True), total_groups=len(table))


def aggregate_groups(df: pd.DataFrame, spec: GroupSpec) -> pd.DataFrame:
    """Every group, sorted, with no limit (charts need the rest for their "Other" bucket)."""
    plan = _make_plan(df, spec)
    keys = _bucket_dates(df, plan)
    values = df[plan.metric] if plan.metric else pd.Series(1, index=df.index)
    table = _aggregate(keys, values, plan)
    if plan.as_share:
        table = _add_share(table, plan.value_name)
    return _sort(table, plan).reset_index(drop=True)


# --- checking the spec --------------------------------------------------------------------------


def _make_plan(df: pd.DataFrame, spec: GroupSpec) -> _Plan:
    groups = _resolve_groups(df, spec.group_by)
    metric = _resolve_metric(df, spec)
    percent = _is_percent(df, metric, spec.agg)
    _check_bucket(df, groups, spec.date_bucket)
    _check_share(spec)
    return _Plan(
        groups=groups,
        metric=metric,
        agg=spec.agg,
        bucket=spec.date_bucket,
        sort=spec.sort or _default_sort(df, groups),
        as_share=spec.as_share,
        percent=percent,
        value_name=_value_name(spec.agg, metric, groups, percent=percent),
    )


def _resolve_groups(df: pd.DataFrame, names: tuple[str, ...]) -> list[str]:
    if len(names) > _MAX_GROUP_COLUMNS:
        raise _too_many_groups(len(names))
    groups = resolve_columns(df, list(names))
    if len(set(groups)) != len(groups):
        raise _repeated_group()
    return groups


def _resolve_metric(df: pd.DataFrame, spec: GroupSpec) -> str | None:
    if spec.metric is None:
        if spec.agg != "count":
            raise _needs_metric(spec.agg)
        return None
    metric = resolve_column(df, spec.metric)
    allowed = _METRIC_KINDS.get(spec.agg)
    kind = column_kind(df[metric])
    if allowed is not None and kind not in allowed:
        raise _wrong_metric_kind(spec.agg, metric, kind, " or ".join(allowed))
    return metric


def _is_percent(df: pd.DataFrame, metric: str | None, agg: str) -> bool:
    """A mean of a true/false column is reported as the percent of true."""
    return agg == "mean" and metric is not None and column_kind(df[metric]) == "boolean"


def _check_bucket(df: pd.DataFrame, groups: list[str], bucket: DateBucket | None) -> None:
    if bucket is not None and not _date_groups(df, groups):
        raise _bucket_without_date()


def _check_share(spec: GroupSpec) -> None:
    if spec.as_share and spec.agg not in _SHARE_AGGS:
        raise _share_agg(spec.agg)


def _date_groups(df: pd.DataFrame, groups: list[str]) -> list[str]:
    return [name for name in groups if column_kind(df[name]) == "date"]


def _default_sort(df: pd.DataFrame, groups: list[str]) -> Sort:
    return "group_asc" if _date_groups(df, groups) else "value_desc"


def _value_name(agg: str, metric: str | None, groups: list[str], *, percent: bool = False) -> str:
    """`sum_qty`, `pct_true_flag`, or `count` with no metric; never the same as a group column."""
    name = "count" if metric is None else f"{'pct_true' if percent else agg}_{metric}"
    while name in groups:
        name += "_"
    return name


# --- the work -----------------------------------------------------------------------------------


def _bucket_dates(df: pd.DataFrame, plan: _Plan) -> pd.DataFrame:
    """The group columns only, with date columns turned into day/month/year labels if asked."""
    keys = df[plan.groups].copy()
    if plan.bucket is None:
        return keys
    for name in _date_groups(df, plan.groups):
        keys[name] = keys[name].dt.strftime(_BUCKET_FORMATS[plan.bucket])
    return keys


def _aggregate(keys: pd.DataFrame, values: pd.Series, plan: _Plan) -> pd.DataFrame:
    """One row per group (null keys are dropped by groupby); one row in total with no group columns."""
    if plan.groups:
        grouped = values.groupby([keys[name] for name in plan.groups], sort=False, dropna=True)
        table = _reduce(grouped, plan.agg).rename(plan.value_name).reset_index()
    else:
        table = pd.DataFrame({plan.value_name: [_reduce(values, plan.agg)]})
    return _round(table, plan)


def _reduce(values: Any, agg: str) -> Any:  # noqa: ANN401
    """Apply `agg` to a series or its groups; a sum of only empty values stays empty, not 0."""
    return values.sum(min_count=1) if agg == "sum" else values.agg(agg)


def _round(table: pd.DataFrame, plan: _Plan) -> pd.DataFrame:
    name = plan.value_name
    if plan.percent:
        table[name] = (table[name].astype("Float64") * 100).round(_SHARE_DECIMALS)
    elif pd.api.types.is_float_dtype(table[name]):
        table[name] = table[name].round(DECIMALS)
    return table


def _add_share(table: pd.DataFrame, value_name: str) -> pd.DataFrame:
    if table.empty:
        return table.assign(share_pct=pd.Series(dtype="float64"))
    total = table[value_name].sum()
    if not total > 0:
        raise _bad_total()
    table["share_pct"] = (table[value_name] / total * 100).round(_SHARE_DECIMALS)
    return table


def _sort(table: pd.DataFrame, plan: _Plan) -> pd.DataFrame:
    """Ties in a value sort keep group order, so the same question always gives the same table."""
    if not plan.groups:
        return table
    if plan.sort == "group_asc":
        return table.sort_values(plan.groups, kind="stable")
    if plan.sort == "group_desc":
        return table.sort_values(plan.groups, ascending=False, kind="stable")
    by_group = table.sort_values(plan.groups, kind="stable")
    return by_group.sort_values(plan.value_name, ascending=plan.sort == "value_asc", kind="stable", na_position="last")


# --- messages the model reads and learns from ---------------------------------------------------


def _too_many_groups(count: int) -> ToolError:
    return ToolError(f"group_by takes at most {_MAX_GROUP_COLUMNS} columns, got {count}.")


def _repeated_group() -> ToolError:
    return ToolError("group_by names the same column more than once.")


def _needs_metric(agg: str) -> ToolError:
    return ToolError(f"'{agg}' needs a metric column. Only 'count' can work without one.")


def _wrong_metric_kind(agg: str, metric: str, kind: str, allowed: str) -> ToolError:
    return ToolError(f"'{agg}' needs a {allowed} column, but '{metric}' is a {kind} column.")


def _bucket_without_date() -> ToolError:
    return ToolError("date_bucket needs a date column in group_by.")


def _share_agg(agg: str) -> ToolError:
    return ToolError(f"A share only makes sense for 'sum' or 'count', not '{agg}'.")


def _bad_total() -> ToolError:
    return ToolError("A share needs a total above zero, but the total of all groups is not.")
