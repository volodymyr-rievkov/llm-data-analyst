import pandas as pd

from llm_data_analyst.backend.charts.points import histogram_table, sample_pairs


def test_a_histogram_table_has_equal_width_bins_with_counts() -> None:
    # Values 1..9 in two bins: [1, 5) holds 1,2,2,3,3,3 and [5, 9] holds the 9.
    table = histogram_table(pd.Series([1, 2, 2, 3, 3, 3, 9], dtype="float64"), bins=2)

    assert table.columns.tolist() == ["from", "to", "count"]
    assert table.to_dict("list") == {"from": [1.0, 5.0], "to": [5.0, 9.0], "count": [6, 1]}


def test_the_last_bin_includes_the_maximum() -> None:
    table = histogram_table(pd.Series([0.0, 10.0]), bins=2)

    assert table["count"].tolist() == [1, 1]


def test_a_histogram_of_one_repeated_value_still_has_the_asked_bins() -> None:
    table = histogram_table(pd.Series([4.0, 4.0, 4.0]), bins=3)

    assert len(table) == 3
    assert table["count"].sum() == 3


def frame(rows: int) -> pd.DataFrame:
    return pd.DataFrame({"x": range(rows), "y": range(rows)}, dtype="float64")


def test_pairs_under_the_cap_are_all_kept() -> None:
    assert len(sample_pairs(frame(5), max_points=10)) == 5


def test_pairs_exactly_at_the_cap_are_all_kept() -> None:
    pd.testing.assert_frame_equal(sample_pairs(frame(10), max_points=10), frame(10))


def test_pairs_over_the_cap_are_sampled_down_to_it() -> None:
    sampled = sample_pairs(frame(100), max_points=10)

    assert len(sampled) == 10
    assert sampled["x"].is_unique


def test_sampling_is_repeatable_and_keeps_the_original_order() -> None:
    first = sample_pairs(frame(100), max_points=10)
    second = sample_pairs(frame(100), max_points=10)

    pd.testing.assert_frame_equal(first, second)
    assert first.index.is_monotonic_increasing
    assert set(first["x"]) <= set(range(100))
