import pandas as pd
import pytest

from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.data.parsing import parse_column


def text(*values: str | None) -> pd.Series:
    return pd.Series(values, dtype="str")


@pytest.mark.parametrize("values", [("true", "FALSE", "True", None), ("false",)])
def test_boolean_columns(values: tuple[str | None, ...]) -> None:
    result = parse_column(text(*values), decimal_comma=False)

    assert column_kind(result) == "boolean"
    assert result.tolist() == [pd.NA if v is None else v.lower() == "true" for v in values]


def test_integers_become_a_nullable_integer_column() -> None:
    result = parse_column(text("1", "-3", None, "0"), decimal_comma=False)

    assert str(result.dtype) == "Int64"
    assert result.tolist()[:2] == [1, -3]
    assert pd.isna(result.iloc[2])
    assert result.iloc[3] == 0


def test_decimals_become_a_float_column() -> None:
    result = parse_column(text("1234.5", "-0.25", ".5", None, "2"), decimal_comma=False)

    assert result.dtype == "float64"
    assert result.dropna().tolist() == [1234.5, -0.25, 0.5, 2.0]


def test_decimal_comma_is_read_when_allowed() -> None:
    result = parse_column(text("12,5", "3"), decimal_comma=True)

    assert result.tolist() == [12.5, 3.0]


def test_decimal_comma_stays_text_when_not_allowed() -> None:
    result = parse_column(text("12,5", "3"), decimal_comma=False)

    assert column_kind(result) == "text"


@pytest.mark.parametrize(
    "value",
    [
        "00123",
        "-007",
        "1,234",
        "1 234",
        "1e",
        "e5",
        "1e5.5",
        "1e123",
        "NaN",
        "inf",
        "12abc",
        "1.2.3",
        "+",
        "-",
        ".",
        "12345678901234567890",
    ],
)
def test_values_that_only_look_like_numbers_stay_text(value: str) -> None:
    assert column_kind(parse_column(text(value, "1"), decimal_comma=False)) == "text"


@pytest.mark.parametrize("value", ["0", "0.5", "+7", "100"])
def test_plain_numbers_are_accepted(value: str) -> None:
    assert column_kind(parse_column(text(value), decimal_comma=False)) == "number"


@pytest.mark.parametrize(("value", "expected"), [("1e5", 100000.0), ("2.5E-3", 0.0025), ("-1.5e+2", -150.0)])
def test_scientific_notation_is_a_float_number(value: str, expected: float) -> None:
    result = parse_column(text(value, "1"), decimal_comma=False)

    assert column_kind(result) == "number"
    assert str(result.dtype) == "float64"
    assert result.iloc[0] == expected


def test_zero_one_columns_are_numbers_not_booleans() -> None:
    assert column_kind(parse_column(text("0", "1"), decimal_comma=False)) == "number"


def test_dates_are_delegated_to_the_date_parser() -> None:
    result = parse_column(text("2024-03-05", None), decimal_comma=False)

    assert column_kind(result) == "date"


def test_mixed_kinds_stay_text() -> None:
    result = parse_column(text("1", "true", "x"), decimal_comma=False)

    assert result.tolist() == ["1", "true", "x"]


def test_a_column_with_only_nulls_stays_text() -> None:
    result = parse_column(text(None, None), decimal_comma=False)

    assert column_kind(result) == "text"


def test_the_input_series_is_not_modified() -> None:
    series = text("1", "2")

    parse_column(series, decimal_comma=False)

    assert series.tolist() == ["1", "2"]
