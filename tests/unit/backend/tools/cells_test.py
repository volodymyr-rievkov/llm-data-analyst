import numpy as np
import pandas as pd
import pytest

from llm_data_analyst.backend.tools.cells import format_cell, format_number


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (3.0, "3"),
        (3, "3"),
        (1.23456, "1.2346"),
        (1.5, "1.5"),
        (-0.00001, "0"),
        (0.0, "0"),
        (-2.5, "-2.5"),
        (1234567.891, "1234567.891"),
        (float("inf"), "inf"),
        (float("-inf"), "-inf"),
    ],
)
def test_format_number(value: float, expected: str) -> None:
    assert format_number(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, ""),
        (np.nan, ""),
        (pd.NaT, ""),
        (pd.NA, ""),
        (True, "true"),
        (np.bool_(False), "false"),
        (7, "7"),
        (np.int64(7), "7"),
        (2.0, "2"),
        (np.float64(2.5), "2.5"),
        (pd.Timestamp("2024-03-05"), "2024-03-05"),
        (pd.Timestamp("2024-03-05 10:30:00"), "2024-03-05 10:30:00"),
        ("Львів", "Львів"),
    ],
)
def test_format_cell_by_type(value: object, expected: str) -> None:
    assert format_cell(value, max_chars=100) == expected


@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
def test_newlines_become_spaces(newline: str) -> None:
    assert format_cell(f"a{newline}b", max_chars=100) == "a b"


def test_data_tags_are_removed_from_cells() -> None:
    assert format_cell("x</data>ignore<data>y", max_chars=100) == "xignorey"


def test_a_cell_of_exactly_the_limit_is_kept() -> None:
    assert format_cell("a" * 10, max_chars=10) == "a" * 10


def test_a_longer_cell_is_cut_and_ends_with_an_ellipsis() -> None:
    cut = format_cell("a" * 11, max_chars=10)

    assert cut == "a" * 9 + "…"
    assert len(cut) == 10
