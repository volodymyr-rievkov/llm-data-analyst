"""The seven tools by name: their schemas for the model, and one safe entry point to run them."""

from typing import Any

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.domain.models import ToolContext, ToolOutput
from llm_data_analyst.backend.tools.cells import NAME_CHARS, format_cell
from llm_data_analyst.backend.tools.chart_tool import CHART
from llm_data_analyst.backend.tools.formatting import cap_text
from llm_data_analyst.backend.tools.inspect_tools import DESCRIBE_COLUMN, PREVIEW_ROWS
from llm_data_analyst.backend.tools.query_tools import AGGREGATE, FIND_ROWS
from llm_data_analyst.backend.tools.stats_tools import CORRELATION, FIND_OUTLIERS
from llm_data_analyst.backend.tools.tool import Tool

TOOLS: dict[str, Tool[Any]] = {
    tool.name: tool for tool in (PREVIEW_ROWS, DESCRIBE_COLUMN, AGGREGATE, FIND_ROWS, FIND_OUTLIERS, CORRELATION, CHART)
}


def tool_schemas() -> list[dict[str, Any]]:
    """OpenAI-style function definitions, generated from the arguments models."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": _strip_titles(tool.args_model.model_json_schema()),
            },
        }
        for tool in TOOLS.values()
    ]


_SCHEMA_MAPS = ("properties", "$defs")
_SCHEMA_LISTS = ("anyOf", "allOf", "oneOf")


def _strip_titles(node: dict[str, Any]) -> dict[str, Any]:
    """Drop the `title` annotation from a schema node and its children; a property named `title` stays."""
    kept = {key: value for key, value in node.items() if not (key == "title" and isinstance(value, str))}
    return {key: _strip_child(key, value) for key, value in kept.items()}


def _strip_child(key: str, value: Any) -> Any:  # noqa: ANN401  # any JSON value
    if key in _SCHEMA_MAPS:
        return {name: _strip_titles(child) for name, child in value.items()}
    if key == "items":
        return _strip_titles(value)
    if key in _SCHEMA_LISTS:
        return [_strip_titles(child) for child in value]
    return value


def execute(name: str, raw_args: dict[str, Any], ctx: ToolContext) -> ToolOutput:
    """Run a tool. Bad input from the model becomes an error output; a bug in a tool still raises."""
    tool = TOOLS.get(name)
    if tool is None:
        return _error(_unknown_tool(name), "unknown tool", ctx)
    try:
        args = tool.args_model.model_validate(raw_args)
    except ValidationError as exc:
        return _error(_invalid_arguments(tool, exc, ctx), f"{tool.name} failed", ctx)
    try:
        return tool.run(ctx, args)
    except ToolError as exc:
        return _error(str(exc), f"{tool.name} failed", ctx)


def _error(message: str, summary: str, ctx: ToolContext) -> ToolOutput:
    return ToolOutput(text=cap_text(f"error: {message}", ctx.settings), summary=summary, is_error=True)


def _unknown_tool(name: str) -> str:
    return f"Unknown tool '{format_cell(name, NAME_CHARS)}'. Valid tools: {', '.join(TOOLS)}."


def _invalid_arguments(tool: Tool[Any], exc: ValidationError, ctx: ToolContext) -> str:
    limit = ctx.settings.max_cell_chars
    problems = [f"- {format_cell(_describe_problem(problem), limit)}" for problem in exc.errors()]
    header = f"Invalid arguments for {tool.name}:"
    return "\n".join([header, *problems, _valid_arguments(tool)])


def _describe_problem(problem: ErrorDetails) -> str:
    where = ".".join(str(part) for part in problem["loc"]) or "arguments"
    return f"{where}: {problem['msg']}"


def _valid_arguments(tool: Tool[Any]) -> str:
    return f"Valid arguments for {tool.name}: {', '.join(tool.args_model.model_fields)}."
