"""Tools that answer a question from the rows: grouped numbers, or the matching rows themselves."""

import pandas as pd
from pydantic import Field

from llm_data_analyst.backend.domain.models import ToolContext, ToolOutput
from llm_data_analyst.backend.tools.columns import resolve_column, resolve_columns
from llm_data_analyst.backend.tools.filters import Filter, apply_filters
from llm_data_analyst.backend.tools.formatting import format_table
from llm_data_analyst.backend.tools.grouping import Agg, DateBucket, GroupSpec, Sort, group_aggregate
from llm_data_analyst.backend.tools.limits import resolve_limit
from llm_data_analyst.backend.tools.tool import Tool, ToolArgs

_FIND_ROWS_DEFAULT_LIMIT = 10
_FILTERS_HELP = "Conditions that must all hold (AND). Leave empty to use every row."


class AggregateArgs(ToolArgs):
    group_by: list[str] = Field(
        default_factory=list,
        max_length=2,
        description="Up to two columns to group by. Leave empty for one overall value.",
    )
    metric: str | None = Field(default=None, description="Column to aggregate. Optional only when agg is 'count'.")
    agg: Agg = Field(
        default="sum",
        description=(
            "How to combine the metric. sum and median need a number column; "
            "mean also takes a true/false column and then gives the percent of true values."
        ),
    )
    filters: list[Filter] = Field(default_factory=list, description=_FILTERS_HELP)
    sort: Sort | None = Field(
        default=None, description="Order of the groups. Default: by date for dates, else largest first."
    )
    limit: int | None = Field(
        default=None, ge=1, description="Most groups to return. Leave empty for the usual number."
    )
    date_bucket: DateBucket | None = Field(default=None, description="Group a date column by day, month or year.")
    as_share: bool = Field(default=False, description="Add each group's percent of the total. Only for sum and count.")


class FindRowsArgs(ToolArgs):
    filters: list[Filter] = Field(default_factory=list, description=_FILTERS_HELP)
    columns: list[str] | None = Field(default=None, description="Columns to show. Leave empty for all columns.")
    sort_by: str | None = Field(default=None, description="Column to sort by. Empty cells always come last.")
    descending: bool = Field(default=False, description="Sort largest first.")
    limit: int | None = Field(default=None, ge=1, description="Most rows to return. Leave empty for the usual number.")


def aggregate(ctx: ToolContext, args: AggregateArgs) -> ToolOutput:
    rows = apply_filters(ctx.df, args.filters)
    spec = GroupSpec(
        group_by=tuple(args.group_by),
        metric=args.metric,
        agg=args.agg,
        date_bucket=args.date_bucket,
        sort=args.sort,
        limit=args.limit,
        as_share=args.as_share,
    )
    result = group_aggregate(rows, spec, ctx.settings)
    prefix = f"rows matched: {len(rows)}\ngroups: {result.total_groups}\n"
    table = format_table(result.table, ctx.settings, total=result.total_groups, prefix=prefix)
    return ToolOutput(text=table, summary=f"{result.total_groups} groups")


def find_rows(ctx: ToolContext, args: FindRowsArgs) -> ToolOutput:
    limit = resolve_limit(args.limit, _FIND_ROWS_DEFAULT_LIMIT, ctx.settings)
    rows = _sorted(apply_filters(ctx.df, args.filters), args.sort_by, descending=args.descending)
    shown = rows[_chosen_columns(rows, args.columns)].head(limit)
    table = format_table(shown, ctx.settings, total=len(rows), prefix=f"rows matched: {len(rows)}\n")
    return ToolOutput(text=table, summary=f"{len(rows)} rows matched")


def _sorted(rows: pd.DataFrame, sort_by: str | None, *, descending: bool) -> pd.DataFrame:
    if sort_by is None:
        return rows
    column = resolve_column(rows, sort_by)
    return rows.sort_values(column, ascending=not descending, kind="stable", na_position="last")


def _chosen_columns(rows: pd.DataFrame, columns: list[str] | None) -> list[str]:
    if columns is None:
        return [str(name) for name in rows.columns]
    return list(dict.fromkeys(resolve_columns(rows, columns)))


AGGREGATE = Tool(
    name="aggregate",
    description=(
        "Compute totals, averages, counts, minimums or maximums, optionally per group (by one or two columns, "
        "or by day, month or year of a date column). Use it for any question about 'how many', 'how much', "
        "'average', 'top', 'share' or 'rate'."
    ),
    args_model=AggregateArgs,
    run=aggregate,
)
FIND_ROWS = Tool(
    name="find_rows",
    description=(
        "List the rows that match filters, optionally sorted and limited to some columns, with the total number "
        "of matches. Use it to look at examples, or for 'which rows' and 'show me' questions."
    ),
    args_model=FindRowsArgs,
    run=find_rows,
)
