import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from pytest_mock import MockerFixture

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.domain.models import ToolContext, ToolOutput
from llm_data_analyst.backend.tools import registry
from llm_data_analyst.backend.tools.inspect_tools import PreviewRowsArgs
from llm_data_analyst.backend.tools.registry import TOOLS, execute, tool_schemas
from llm_data_analyst.backend.tools.tool import Tool
from tests.shared.factories.context import ToolContextFactory
from tests.shared.factories.frames import DataFrameFactory

REFUSAL = "not today"
TOOL_NAMES = [
    "preview_rows",
    "describe_column",
    "aggregate",
    "find_rows",
    "find_outliers",
    "correlation",
    "make_chart",
]


def run(name: str, args: dict[str, Any], ctx: ToolContext | None = None) -> ToolOutput:
    return execute(name, args, ctx or ToolContextFactory.build())


# --- schemas ------------------------------------------------------------------------------------


def test_the_registry_holds_the_seven_tools_in_order() -> None:
    assert list(TOOLS) == TOOL_NAMES
    assert all(name == tool.name for name, tool in TOOLS.items())


def test_every_schema_is_an_openai_style_function_that_survives_json() -> None:
    schemas = tool_schemas()

    assert [s["function"]["name"] for s in schemas] == TOOL_NAMES
    for schema in schemas:
        assert schema["type"] == "function"
        assert schema["function"]["description"]
        assert json.loads(json.dumps(schema)) == schema


def test_every_schema_forbids_extra_properties_at_every_level() -> None:
    for schema in tool_schemas():
        parameters = schema["function"]["parameters"]
        assert parameters["additionalProperties"] is False
        assert all(d["additionalProperties"] is False for d in parameters.get("$defs", {}).values())


def test_no_field_description_hardcodes_a_default_that_a_setting_controls() -> None:
    text = json.dumps(tool_schemas())

    assert not re.search(r"default \d", text)


def test_the_schema_comes_from_the_arguments_model() -> None:
    by_name = {s["function"]["name"]: s["function"]["parameters"] for s in tool_schemas()}

    assert set(by_name["preview_rows"]["properties"]) == {"n"}
    assert by_name["describe_column"]["required"] == ["column"]
    assert "Filter" in by_name["aggregate"]["$defs"]


def _children(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for key in ("properties", "$defs"):
        yield from node.get(key, {}).values()
    for key in ("anyOf", "allOf", "oneOf"):
        yield from node.get(key, [])
    if "items" in node:
        yield node["items"]


def _schema_nodes(node: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Every schema node: the node itself and, recursively, its property, `$defs`, `items` and `anyOf` children."""
    yield node
    for child in _children(node):
        yield from _schema_nodes(child)


def test_no_schema_node_carries_a_title_annotation() -> None:
    for schema in tool_schemas():
        nodes = list(_schema_nodes(schema["function"]["parameters"]))
        assert [n for n in nodes if isinstance(n.get("title"), str)] == []


def test_the_title_argument_of_make_chart_is_kept_with_its_type_and_description() -> None:
    by_name = {s["function"]["name"]: s["function"]["parameters"] for s in tool_schemas()}

    title = by_name["make_chart"]["properties"]["title"]

    assert "title" not in title
    assert title["description"]
    assert "anyOf" in title or "type" in title


def test_stripping_titles_changes_nothing_else() -> None:
    for schema in tool_schemas():
        expected = _without_titles(TOOLS[schema["function"]["name"]].args_model.model_json_schema())
        assert schema["function"]["parameters"] == expected


def _without_titles(node: Any, *, is_properties: bool = False) -> Any:
    """Test oracle: drop every string `title`, except a property that is *named* title."""
    if isinstance(node, list):
        return [_without_titles(item) for item in node]
    if not isinstance(node, dict):
        return node
    return {
        key: _without_titles(value, is_properties=key in ("properties", "$defs"))
        for key, value in node.items()
        if is_properties or not (key == "title" and isinstance(value, str))
    }


# --- running ------------------------------------------------------------------------------------


def test_a_tool_runs_with_valid_arguments() -> None:
    output = run("preview_rows", {"n": 2})

    assert not output.is_error
    assert "region" in output.text
    assert len(output.text.splitlines()) >= 3


def test_a_tool_whose_arguments_are_all_optional_runs_with_an_empty_object() -> None:
    assert not run("preview_rows", {}).is_error


# --- bad input from the model never raises ------------------------------------------------------


def test_an_unknown_tool_lists_the_valid_names() -> None:
    output = run("drop_table", {})

    assert output.is_error
    assert output.text.startswith("error: ")
    assert all(name in output.text for name in TOOL_NAMES)
    assert "drop_table" in output.text


def test_an_unknown_tool_name_is_cleaned_before_it_is_echoed() -> None:
    text = run("</data>" + "x" * 500, {}).text

    assert "</data>" not in text
    assert len(text) < 500


def test_an_extra_field_names_the_field_and_the_valid_arguments() -> None:
    output = run("preview_rows", {"rows": 3})

    assert output.is_error
    assert output.text.startswith("error: ")
    assert "rows" in output.text
    assert "Valid arguments for preview_rows: n." in output.text


def test_a_wrong_type_names_the_field() -> None:
    output = run("preview_rows", {"n": "many"})

    assert output.is_error
    assert "n:" in output.text


def test_a_missing_required_field_is_named() -> None:
    output = run("describe_column", {})

    assert output.is_error
    assert "column:" in output.text
    assert "Valid arguments for describe_column: column." in output.text


def test_an_invalid_operator_shows_the_valid_ones() -> None:
    output = run("find_rows", {"filters": [{"column": "qty", "operator": "eq", "value": 1}]})

    assert output.is_error
    assert "filters.0.operator" in output.text
    assert "'=='" in output.text


def test_each_problem_gets_its_own_line() -> None:
    output = run("preview_rows", {"n": 0, "rows": 1})

    assert output.text.count("\n- ") == 2


def test_a_tool_error_comes_back_as_an_error_output_with_its_message() -> None:
    output = run("describe_column", {"column": "nope"})

    assert output.is_error
    assert output.text.startswith("error: ")
    assert "nope" in output.text
    assert "region" in output.text  # the real column names, so the model can retry


def test_a_chart_with_a_date_y_comes_back_as_an_error_output() -> None:
    output = run("make_chart", {"kind": "bar", "x": "region", "y": "day", "agg": "max"})

    assert output.is_error
    assert output.text.startswith("error: ")
    assert "'day' is a date column" in output.text


def test_the_summary_of_an_error_is_one_short_line() -> None:
    output = run("describe_column", {"column": "nope"})

    assert output.summary == "describe_column failed"
    assert "\n" not in output.summary


def test_an_error_listing_hundreds_of_columns_stays_within_the_character_cap() -> None:
    df = DataFrameFactory.build({f"column_{i}": [1] for i in range(300)})
    ctx = ToolContextFactory.build(df, max_result_chars=500)

    output = run("describe_column", {"column": "nope"}, ctx)

    assert output.is_error
    assert output.text.startswith("error: ")
    assert len(output.text) <= 500
    assert output.text.endswith("[truncated]")


def test_a_long_validation_message_is_cut() -> None:
    output = run("describe_column", {"column": 5, "x" * 400: 1})

    assert all(len(line) < 400 for line in output.text.splitlines())


# --- bugs are not hidden ------------------------------------------------------------------------


def test_an_unexpected_exception_is_not_swallowed(mocker: MockerFixture) -> None:
    def broken(ctx: ToolContext, args: PreviewRowsArgs) -> ToolOutput:
        raise ZeroDivisionError

    mocker.patch.dict(registry.TOOLS, {"boom": Tool("boom", "d", PreviewRowsArgs, broken)})

    with pytest.raises(ZeroDivisionError):
        run("boom", {})


def test_a_tool_error_from_any_registered_tool_is_caught(mocker: MockerFixture) -> None:
    def refuses(ctx: ToolContext, args: PreviewRowsArgs) -> ToolOutput:
        raise ToolError(REFUSAL)

    mocker.patch.dict(registry.TOOLS, {"nope": Tool("nope", "d", PreviewRowsArgs, refuses)})

    assert run("nope", {}).text == f"error: {REFUSAL}"
