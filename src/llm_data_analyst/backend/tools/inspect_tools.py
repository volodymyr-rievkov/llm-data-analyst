"""Tools that look at the dataset without changing the question: first rows, one column."""

from pydantic import Field

from llm_data_analyst.backend.data.summary import PREVIEW_ROWS as DEFAULT_PREVIEW_ROWS
from llm_data_analyst.backend.domain.models import ToolContext, ToolOutput
from llm_data_analyst.backend.tools.column_stats import describe_series
from llm_data_analyst.backend.tools.columns import resolve_column
from llm_data_analyst.backend.tools.formatting import format_table
from llm_data_analyst.backend.tools.tool import Tool, ToolArgs


class PreviewRowsArgs(ToolArgs):
    n: int = Field(default=DEFAULT_PREVIEW_ROWS, ge=1, description="How many rows from the top of the table to show.")


class DescribeColumnArgs(ToolArgs):
    column: str = Field(description="Name of the column to describe, as listed in the dataset description.")


def preview_rows(ctx: ToolContext, args: PreviewRowsArgs) -> ToolOutput:
    shown = min(args.n, ctx.settings.max_preview_rows)
    note = f"n was limited to {shown} (the most rows a preview shows).\n" if shown < args.n else ""
    table = format_table(ctx.df.head(shown), ctx.settings, prefix=note)
    return ToolOutput(text=table, summary=f"{min(shown, len(ctx.df))} rows")


def describe_column(ctx: ToolContext, args: DescribeColumnArgs) -> ToolOutput:
    name = resolve_column(ctx.df, args.column)
    return ToolOutput(text=describe_series(name, ctx.df[name], ctx.settings), summary=f"described {name}")


PREVIEW_ROWS = Tool(
    name="preview_rows",
    description="Show the first rows of the table, to see what real values look like.",
    args_model=PreviewRowsArgs,
    run=preview_rows,
)
DESCRIBE_COLUMN = Tool(
    name="describe_column",
    description=(
        "Describe one column: count, nulls and, by kind, min/max/mean/median/std, the date range, "
        "or the most common values."
    ),
    args_model=DescribeColumnArgs,
    run=describe_column,
)
