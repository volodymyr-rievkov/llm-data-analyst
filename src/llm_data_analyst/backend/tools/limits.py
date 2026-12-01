"""The one rule for a `limit` argument, shared by every tool that returns a list of rows or groups."""

from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.domain.errors import ToolError


def resolve_limit(limit: int | None, default: int, settings: Settings) -> int:
    """The tool's default (never above the row cap) when unset; otherwise 1..row cap, or a ToolError."""
    cap = settings.max_result_rows
    if limit is None:
        return min(default, cap)
    if not 1 <= limit <= cap:
        raise _out_of_range(cap)
    return limit


def _out_of_range(cap: int) -> ToolError:
    return ToolError(f"limit must be between 1 and {cap}.")
