from typing import Any

import pandas as pd
import pytest

from llm_data_analyst.backend.data.kinds import column_kind
from llm_data_analyst.backend.data.loader import load_csv
from llm_data_analyst.backend.domain.errors import DatasetTooLargeError, InvalidCsvError
from tests.shared.factories.frames import CsvFactory

MAX_BYTES = 10_000


def load(raw: bytes) -> pd.DataFrame:
    return load_csv(raw, MAX_BYTES)


def kinds(df: pd.DataFrame) -> list[str]:
    return [column_kind(df[name]) for name in df.columns]


def test_loads_a_simple_file() -> None:
    df = load(CsvFactory.build())

    assert df.columns.tolist() == ["name", "age", "city"]
    assert df["name"].tolist() == CsvFactory.default_columns["name"]
    assert df["age"].tolist() == CsvFactory.default_columns["age"]
    assert kinds(df) == ["text", "number", "text"]


def test_result_has_a_default_index() -> None:
    assert isinstance(load(CsvFactory.build()).index, pd.RangeIndex)


# --- size ---------------------------------------------------------------------------------------


def test_a_file_of_exactly_the_limit_is_accepted() -> None:
    raw = CsvFactory.build()

    assert len(load_csv(raw, len(raw))) == 3


def test_a_file_one_byte_over_the_limit_is_rejected() -> None:
    raw = CsvFactory.build()

    with pytest.raises(DatasetTooLargeError):
        load_csv(raw, len(raw) - 1)


# --- encoding -----------------------------------------------------------------------------------


def test_utf8_with_bom_drops_the_bom() -> None:
    df = load(CsvFactory.build(bom=True))

    assert df.columns.tolist()[0] == "name"


def test_cp1251_text_round_trips() -> None:
    columns: dict[str, list[Any]] = {"місто": ["Львів", "Київ"], "рік": [1256, 482]}

    df = load(CsvFactory.build(columns, encoding="cp1251"))

    assert df.columns.tolist() == ["місто", "рік"]
    assert df["місто"].tolist() == ["Львів", "Київ"]


def test_utf8_cyrillic_round_trips() -> None:
    df = load(CsvFactory.build({"місто": ["Львів"]}))

    assert df["місто"].tolist() == ["Львів"]


def test_undecodable_bytes_are_rejected() -> None:
    with pytest.raises(InvalidCsvError):
        load(b"a,b\n\x98,1\n")


# --- delimiter ----------------------------------------------------------------------------------


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_delimiter_is_detected(delimiter: str) -> None:
    df = load(CsvFactory.build(delimiter=delimiter))

    assert df.columns.tolist() == ["name", "age", "city"]


def test_delimiter_tie_falls_back_to_comma() -> None:
    assert load(b"a,b;c\n1,2;3\n").columns.tolist() == ["a", "b;c"]


def test_a_file_without_delimiters_is_one_column() -> None:
    assert load(b"a\n1\n2\n")["a"].tolist() == [1, 2]


def test_decimal_comma_is_read_with_semicolons() -> None:
    df = load(CsvFactory.build({"id": ["a", "b"], "price": ["12,5", "3"]}, delimiter=";"))

    assert df["price"].tolist() == [12.5, 3.0]


def test_decimal_comma_stays_text_with_commas() -> None:
    df = load(CsvFactory.build({"price": ["12,5", "3"]}))

    assert df["price"].tolist() == ["12,5", "3"]


# --- cells --------------------------------------------------------------------------------------


def test_values_are_trimmed_and_empty_cells_are_null() -> None:
    df = load(b"a,b\n  x ,1\n   ,\n")

    assert df["a"].tolist()[0] == "x"
    assert df["a"].isna().tolist() == [False, True]
    assert df["b"].isna().tolist() == [False, True]


def test_na_like_words_are_text_not_null() -> None:
    df = load(b"a\nNA\nnull\nNaN\nnone\n")

    assert df["a"].tolist() == ["NA", "null", "NaN", "none"]
    assert df["a"].notna().all()


def test_nulls_do_not_change_the_column_kind() -> None:
    df = load(b"n,d,b,t\n1,2024-03-05,true,x\n,,,\n3,2024-03-07,false,y\n")

    assert kinds(df) == ["number", "date", "boolean", "text"]


def test_leading_zero_column_stays_text() -> None:
    df = load(CsvFactory.build({"zip": ["00123", "04567"]}))

    assert df["zip"].tolist() == ["00123", "04567"]


def test_dates_booleans_and_numbers_are_typed() -> None:
    columns = {"day": ["25/03/2024", "04/05/2024"], "ok": ["TRUE", "false"], "x": ["1.5", "2"]}

    df = load(CsvFactory.build(columns))

    assert kinds(df) == ["date", "boolean", "number"]
    assert df["day"].dt.strftime("%Y-%m-%d").tolist() == ["2024-03-25", "2024-05-04"]


def test_one_bad_value_keeps_a_date_column_as_text() -> None:
    df = load(CsvFactory.build({"day": ["2024-03-05", "soon"]}))

    assert kinds(df) == ["text"]


# --- column names -------------------------------------------------------------------------------


def test_column_names_are_stripped() -> None:
    assert load(b" a , b \n1,2\n").columns.tolist() == ["a", "b"]


def test_empty_column_names_use_their_position() -> None:
    assert load(b"a,,c,\n1,2,3,4\n").columns.tolist() == ["a", "column_2", "c", "column_4"]


def test_duplicate_column_names_get_suffixes() -> None:
    assert load(b"a,a,a\n1,2,3\n").columns.tolist() == ["a", "a_2", "a_3"]


def test_a_suffixed_name_never_collides_with_an_existing_one() -> None:
    assert load(b"a,a_2,a\n1,2,3\n").columns.tolist() == ["a", "a_2", "a_3"]


# --- invalid files ------------------------------------------------------------------------------


@pytest.mark.parametrize("raw", [b"", b"\n", b"   \n  \n", b"a,b\n", b"a,b"])
def test_files_without_data_rows_are_rejected(raw: bytes) -> None:
    with pytest.raises(InvalidCsvError):
        load(raw)


def test_a_row_with_too_many_fields_is_rejected() -> None:
    with pytest.raises(InvalidCsvError, match="line"):
        load(b"a,b\n1,2,3\n")


def test_a_row_with_too_few_fields_is_padded_with_nulls() -> None:
    df = load(b"a,b\n1\n2,3\n")

    assert df["b"].isna().tolist() == [True, False]


def test_an_unterminated_quote_is_rejected() -> None:
    with pytest.raises(InvalidCsvError):
        load(b'a,b\n"1,2\n')
