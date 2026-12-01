import json

import numpy as np
import pandas as pd
import pytest

from llm_data_analyst.backend.data.loader import load_csv
from llm_data_analyst.backend.data.summary import PREVIEW_ROWS, describe_dataset, to_json_safe
from llm_data_analyst.backend.domain.models import ColumnInfo
from tests.shared.factories.frames import CsvFactory, DataFrameFactory


def test_counts_rows_and_names_the_column_kinds() -> None:
    info = describe_dataset(DataFrameFactory.build())

    assert info.rows == 3
    assert info.columns == [ColumnInfo("name", "text"), ColumnInfo("age", "number"), ColumnInfo("city", "text")]


def test_preview_shows_the_first_rows() -> None:
    columns = {"n": list(range(10))}

    info = describe_dataset(DataFrameFactory.build(columns))

    assert [row["n"] for row in info.preview] == list(range(PREVIEW_ROWS))
    assert info.rows == 10


def test_preview_of_a_short_file_has_all_its_rows() -> None:
    assert len(describe_dataset(DataFrameFactory.build()).preview) == 3


def test_preview_is_json_safe() -> None:
    raw = CsvFactory.build(
        {
            "n": [1, "", 3],
            "x": ["1.5", "", "2"],
            "day": ["2024-03-05", "", "2024-03-07"],
            "ok": ["true", "", "false"],
            "t": ["a", "", "c"],
        }
    )

    info = describe_dataset(load_csv(raw, 10_000))

    json.dumps(info.preview, allow_nan=False)
    assert info.preview[1] == {"n": None, "x": None, "day": None, "ok": None, "t": None}
    assert info.preview[0] == {"n": 1, "x": 1.5, "day": "2024-03-05T00:00:00", "ok": True, "t": "a"}


def test_preview_values_are_plain_python_types() -> None:
    info = describe_dataset(pd.DataFrame({"n": [1], "x": [1.5], "ok": [True]}))

    assert [type(value) for value in info.preview[0].values()] == [int, float, bool]


@pytest.mark.parametrize(
    ("value", "expected"),
    [(np.int64(3), int), (np.float64(1.5), float), (np.bool_(True), bool), (pd.Timestamp("2024-03-05"), str)],
)
def test_to_json_safe_converts_to_plain_types(value: object, expected: type) -> None:
    assert type(to_json_safe(value)) is expected


@pytest.mark.parametrize("value", [None, np.nan, pd.NaT, pd.NA])
def test_to_json_safe_turns_nulls_into_none(value: object) -> None:
    assert to_json_safe(value) is None
