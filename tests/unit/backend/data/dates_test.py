import pandas as pd
import pytest

from llm_data_analyst.backend.data.dates import parse_dates


def text(*values: str | None) -> pd.Series:
    return pd.Series(values, dtype="str")


def parsed(*values: str | None) -> list[str | None]:
    result = parse_dates(text(*values))
    assert result is not None
    return [None if pd.isna(v) else v.isoformat() for v in result]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2024-03-05", "2024-03-05T00:00:00"),
        ("2024/03/05", "2024-03-05T00:00:00"),
        ("2024-03-05 10:30:00", "2024-03-05T10:30:00"),
        ("2024-03-05T10:30:00", "2024-03-05T10:30:00"),
        ("05.03.2024", "2024-03-05T00:00:00"),
        ("05/03/2024 14:30", "2024-03-05T14:30:00"),
        ("5.3.24", "2024-03-05T00:00:00"),
        ("2024 03 05", "2024-03-05T00:00:00"),
    ],
)
def test_supported_styles(value: str, expected: str) -> None:
    assert parsed(value) == [expected]


def test_mixed_styles_in_one_column() -> None:
    assert parsed("2024-03-05", "06.03.2024", "07/03/2024 08:00") == [
        "2024-03-05T00:00:00",
        "2024-03-06T00:00:00",
        "2024-03-07T08:00:00",
    ]


def test_nulls_are_kept_and_never_block_the_type() -> None:
    assert parsed("2024-03-05", None) == ["2024-03-05T00:00:00", None]


def test_a_day_above_twelve_forces_day_first() -> None:
    assert parsed("25/03/2024", "04/05/2024") == ["2024-03-25T00:00:00", "2024-05-04T00:00:00"]


def test_a_second_part_above_twelve_forces_month_first() -> None:
    assert parsed("03/25/2024", "04/05/2024") == ["2024-03-25T00:00:00", "2024-04-05T00:00:00"]


def test_ambiguous_values_are_read_day_first() -> None:
    assert parsed("03/04/2024") == ["2024-04-03T00:00:00"]


def test_both_orders_in_one_column_is_not_a_date_column() -> None:
    assert parse_dates(text("25/03/2024", "03/25/2024")) is None


def test_iso_values_are_not_swapped_next_to_day_first_values() -> None:
    assert parsed("2024-03-05", "05/03/2024") == ["2024-03-05T00:00:00", "2024-03-05T00:00:00"]


def test_iso_values_do_not_decide_the_order() -> None:
    assert parsed("2024-03-25", "05/03/2024") == ["2024-03-25T00:00:00", "2024-03-05T00:00:00"]


def test_offsets_are_converted_to_naive_utc() -> None:
    assert parsed("2024-03-05T10:00:00+02:00", "2024-03-05T10:00:00Z") == [
        "2024-03-05T08:00:00",
        "2024-03-05T10:00:00",
    ]


def test_result_is_a_datetime_column() -> None:
    result = parse_dates(text("2024-03-05"))

    assert result is not None
    assert pd.api.types.is_datetime64_any_dtype(result)
    assert result.dt.tz is None


def test_index_is_preserved() -> None:
    series = pd.Series(["2024-03-05", "2024-03-06"], index=[7, 9], dtype="str")

    result = parse_dates(series)

    assert result is not None
    assert result.index.tolist() == [7, 9]


@pytest.mark.parametrize(
    "value",
    ["March", "May", "2024", "12", "5 March 2024", "31/02/2024", "192.168.1.1", "hello 2024-03-05", "99999-01-01"],
)
def test_other_values_are_not_dates(value: str) -> None:
    assert parse_dates(text(value)) is None


def test_one_bad_value_makes_the_whole_column_text() -> None:
    assert parse_dates(text("2024-03-05", "2024-03-06", "n/a")) is None


def test_a_column_without_values_is_not_a_date_column() -> None:
    assert parse_dates(text(None, None)) is None
