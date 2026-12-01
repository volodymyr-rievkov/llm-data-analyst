from typing import Any

import pandas as pd
import pydantic
import pytest

from llm_data_analyst.backend.domain.errors import ToolError
from llm_data_analyst.backend.tools.filters import Filter, Operator, apply_filters
from tests.shared.factories.frames import DataFrameFactory


def matching_rows(column: str, op: Operator, value: Any) -> list[int]:
    df = DataFrameFactory.typed()
    return apply_filters(df, [Filter(column=column, operator=op, value=value)]).index.tolist()


# --- number -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "value", "rows"),
    [
        ("==", 30, [0]),
        ("!=", 30, [1, 2]),
        (">", 30, [2]),
        (">=", 30, [0, 2]),
        ("<", 30, [1]),
        ("<=", 30, [0, 1]),
        ("in", [20, 40], [1, 2]),
        ("==", "30", [0]),
        ("==", 30.0, [0]),
        ("in", ["20", 40], [1, 2]),
    ],
)
def test_number_filters(op: Operator, value: Any, rows: list[int]) -> None:
    assert matching_rows("age", op, value) == rows


def test_float_columns_compare_too() -> None:
    assert matching_rows("score", ">", 2) == [1, 2]


@pytest.mark.parametrize("value", ["abc", "nan", "inf", True, ["1"]])
def test_a_number_filter_needs_a_number(value: Any) -> None:
    with pytest.raises(ToolError, match="number"):
        matching_rows("age", "==", value)


# --- date ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "value", "rows"),
    [
        ("==", "2024-03-05", [0]),
        ("!=", "2024-03-05", [1, 2]),
        (">", "2024-03-05", [1, 2]),
        (">=", "2024-03-05", [0, 1, 2]),
        ("<", "2024-03-07", [0, 1]),
        ("<=", "2024-03-07", [0, 1, 2]),
        ("==", "2024-03-05 10:30:00", [0]),
        ("==", "2024-03-05 10:31:00", []),
        (">", "2024-03-05 10:30:00", [1, 2]),
        ("<", "2024-03-05 10:30:00", []),
        ("==", "05.03.2024", [0]),
        ("in", ["2024-03-05", "2024-03-06"], [0, 1]),
    ],
)
def test_date_filters(op: Operator, value: Any, rows: list[int]) -> None:
    assert matching_rows("day", op, value) == rows


@pytest.mark.parametrize("value", ["soon", "March", "2024", True, 5])
def test_a_date_filter_needs_a_date(value: Any) -> None:
    with pytest.raises(ToolError, match="date"):
        matching_rows("day", "==", value)


# --- boolean ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "value", "rows"),
    [
        ("==", True, [0, 2]),
        ("==", "TRUE", [0, 2]),
        ("==", "false", [1]),
        ("!=", True, [1]),
        ("!=", "false", [0, 2]),
    ],
)
def test_boolean_filters(op: Operator, value: Any, rows: list[int]) -> None:
    assert matching_rows("ok", op, value) == rows


@pytest.mark.parametrize("value", ["yes", 1])
def test_a_boolean_filter_needs_true_or_false(value: Any) -> None:
    with pytest.raises(ToolError, match="true or false"):
        matching_rows("ok", "==", value)


# --- text ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "value", "rows"),
    [
        ("==", "Lviv", [0]),
        ("==", "lviv", []),
        ("!=", "Lviv", [1, 2]),
        ("in", ["Lviv", "Kyiv"], [0, 1]),
        ("in", ["lviv"], []),
        ("contains", "LVIV", [0]),
        ("contains", "iv", [0, 1]),
        ("contains", ".*", [2]),
        ("contains", ".", [2]),
        ("contains", "(", []),
        ("==", 5, []),
    ],
)
def test_text_filters(op: Operator, value: Any, rows: list[int]) -> None:
    assert matching_rows("city", op, value) == rows


def test_numbers_are_matched_as_text_in_a_text_column() -> None:
    df = DataFrameFactory.build({"code": pd.Series(["7", "7.5", "x"], dtype="str")})

    assert apply_filters(df, [Filter(column="code", operator="in", value=[7, 7.5])]).index.tolist() == [0, 1]


def test_a_boolean_value_is_not_text() -> None:
    with pytest.raises(ToolError, match="text"):
        matching_rows("city", "==", True)


# --- operators and value shapes -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "op"),
    [
        ("age", "contains"),
        ("day", "contains"),
        ("ok", ">"),
        ("ok", "in"),
        ("ok", "contains"),
        ("city", ">"),
        ("city", "<="),
    ],
)
def test_an_operator_not_allowed_for_the_kind_lists_the_allowed_ones(column: str, op: Operator) -> None:
    with pytest.raises(ToolError, match="Allowed"):
        matching_rows(column, op, "x")


def test_in_needs_a_list() -> None:
    with pytest.raises(ToolError, match="list"):
        matching_rows("city", "in", "Lviv")


def test_in_needs_a_non_empty_list() -> None:
    with pytest.raises(ToolError, match="empty"):
        matching_rows("city", "in", [])


def test_in_accepts_exactly_the_maximum_number_of_items() -> None:
    assert matching_rows("age", "in", list(range(1000, 1100))) == []


def test_in_rejects_more_than_the_maximum_number_of_items() -> None:
    with pytest.raises(ToolError, match="100"):
        matching_rows("age", "in", list(range(1000, 1101)))


def test_other_operators_reject_a_list() -> None:
    with pytest.raises(ToolError, match="single value"):
        matching_rows("city", "==", ["Lviv"])


# --- combining and column lookup ----------------------------------------------------------------


def test_filters_are_combined_with_and() -> None:
    df = DataFrameFactory.typed()
    filters = [Filter(column="age", operator=">", value=20), Filter(column="ok", operator="==", value=True)]

    assert apply_filters(df, filters).index.tolist() == [0, 2]


def test_no_filters_keeps_every_row() -> None:
    assert len(apply_filters(DataFrameFactory.typed(), [])) == 4


def test_a_filter_that_matches_nothing_is_not_an_error() -> None:
    assert matching_rows("age", ">", 1000) == []


def test_null_cells_never_match_not_equal() -> None:
    assert 3 not in matching_rows("age", "!=", 1)
    assert 3 not in matching_rows("city", "!=", "x")
    assert 3 not in matching_rows("day", "!=", "2024-01-01")
    assert 3 not in matching_rows("ok", "!=", True)


def test_the_column_is_found_case_insensitively() -> None:
    assert matching_rows("AGE", "==", 30) == [0]


def test_an_unknown_column_is_a_tool_error() -> None:
    with pytest.raises(ToolError, match="nope"):
        matching_rows("nope", "==", 1)


def test_the_input_frame_is_not_modified() -> None:
    df = DataFrameFactory.typed()

    apply_filters(df, [Filter(column="age", operator=">", value=100)])

    assert len(df) == 4


def test_unknown_operators_and_extra_fields_are_rejected_by_the_model() -> None:
    with pytest.raises(pydantic.ValidationError):
        Filter.model_validate({"column": "age", "operator": "like", "value": 1})
    with pytest.raises(pydantic.ValidationError):
        Filter.model_validate({"column": "age", "operator": "==", "value": 1, "extra": 1})


def test_a_single_equals_sign_means_equals() -> None:
    assert matching_rows("age", "=", 30) == matching_rows("age", "==", 30)
    assert matching_rows("age", "=", 30) != []
