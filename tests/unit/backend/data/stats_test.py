import pandas as pd
import pytest

from llm_data_analyst.backend.data.stats import pearson


def pairs(first: list[float | None], second: list[float | None]) -> pd.DataFrame:
    return pd.DataFrame({"a": first, "b": second}).dropna().astype("float64")


def test_a_perfect_positive_line_is_one() -> None:
    assert pearson(pairs([1, 2, 3, 4], [2, 4, 6, 8])) == 1.0


def test_a_perfect_negative_line_is_minus_one() -> None:
    assert pearson(pairs([1, 2, 3, 4], [8, 6, 4, 2])) == -1.0


def test_a_known_partial_correlation() -> None:
    # Deviations multiply to 4 and both variances sum to 5, so r = 4 / 5.
    assert pearson(pairs([1, 2, 3, 4], [1, 3, 2, 4])) == pytest.approx(0.8)


def test_exactly_three_rows_are_enough() -> None:
    assert pearson(pairs([1, 2, 3], [3, 2, 1])) == -1.0


def test_fewer_than_three_rows_is_not_available() -> None:
    assert pearson(pairs([1, 2], [1, 2])) is None
    assert pearson(pairs([], [])) is None


def test_a_constant_column_is_not_available() -> None:
    assert pearson(pairs([1, 2, 3, 4], [5, 5, 5, 5])) is None
