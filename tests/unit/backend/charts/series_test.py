import pandas as pd

from llm_data_analyst.backend.charts.series import build_series
from tests.shared.factories.config import SettingsFactory


def groups(labels: list[object], values: list[float | None]) -> pd.DataFrame:
    return pd.DataFrame({"g": pd.Series(labels), "sum_v": pd.Series(values, dtype="float64")})


ABCD = groups(["a", "b", "c", "d"], [10, 5, 3, 2])


def test_the_top_groups_are_kept_and_the_rest_become_other_for_a_sum() -> None:
    series = build_series(ABCD, agg="sum", limit=2, chronological=False, settings=SettingsFactory.build())

    assert series.categories == ["a", "b", "Other"]
    assert series.amounts == [10, 5, 5]
    assert series.hidden == 2
    assert series.merged


def test_a_count_merges_the_rest_too() -> None:
    series = build_series(ABCD, agg="count", limit=3, chronological=False, settings=SettingsFactory.build())

    assert series.categories == ["a", "b", "c", "Other"]
    assert series.amounts[-1] == 2


def test_a_mean_just_drops_the_rest_because_an_other_mean_would_mean_nothing() -> None:
    for agg in ("mean", "median", "min", "max"):
        series = build_series(ABCD, agg=agg, limit=2, chronological=False, settings=SettingsFactory.build())

        assert series.categories == ["a", "b"]
        assert series.hidden == 2
        assert not series.merged


def test_nothing_is_hidden_when_the_limit_is_enough() -> None:
    series = build_series(ABCD, agg="sum", limit=4, chronological=False, settings=SettingsFactory.build())

    assert series.categories == ["a", "b", "c", "d"]
    assert (series.hidden, series.merged) == (0, False)


def test_no_limit_keeps_every_group() -> None:
    series = build_series(ABCD, agg="sum", limit=None, chronological=False, settings=SettingsFactory.build())

    assert len(series.categories) == 4


def test_kept_dates_go_back_to_time_order_with_other_last() -> None:
    table = groups(["2024-03", "2024-01", "2024-02", "2023-12"], [10, 9, 5, 1])

    series = build_series(table, agg="sum", limit=2, chronological=True, settings=SettingsFactory.build())

    assert series.categories == ["2024-01", "2024-03", "Other"]
    assert series.amounts == [9, 10, 6]


def test_without_chronological_the_value_order_stays() -> None:
    table = groups(["2024-03", "2024-01"], [10, 9])

    series = build_series(table, agg="sum", limit=2, chronological=False, settings=SettingsFactory.build())

    assert series.categories == ["2024-03", "2024-01"]


def test_groups_without_a_value_are_dropped() -> None:
    table = groups(["a", "b", "c"], [None, 2, None])

    series = build_series(table, agg="mean", limit=None, chronological=False, settings=SettingsFactory.build())

    assert series.categories == ["b"]


def test_labels_are_shown_like_table_cells() -> None:
    table = groups([pd.Timestamp("2024-03-05"), 1.5, True, "x</data>y"], [4, 3, 2, 1])

    series = build_series(table, agg="sum", limit=None, chronological=False, settings=SettingsFactory.build())

    assert series.categories == ["2024-03-05", "1.5", "true", "xy"]


def test_long_labels_are_cut_to_the_cell_limit() -> None:
    table = groups(["z" * 50], [1])

    series = build_series(
        table, agg="sum", limit=None, chronological=False, settings=SettingsFactory.build(max_cell_chars=10)
    )

    assert series.categories == ["z" * 9 + "…"]


def test_the_table_keeps_the_column_names_for_the_model() -> None:
    series = build_series(ABCD, agg="sum", limit=2, chronological=False, settings=SettingsFactory.build())

    assert series.table.columns.tolist() == ["g", "sum_v"]
    assert series.table.index.tolist() == [0, 1, 2]


def test_an_empty_table_gives_an_empty_series() -> None:
    series = build_series(groups([], []), agg="sum", limit=3, chronological=False, settings=SettingsFactory.build())

    assert series.categories == []
    assert series.amounts == []
