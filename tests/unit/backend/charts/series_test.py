import math

import pandas as pd

from llm_data_analyst.backend.charts.series import SplitSeries, build_series, build_split_series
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


def long_table(rows: list[tuple[object, object, float | None]]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "g": pd.Series([r[0] for r in rows], dtype="object"),
            "who": pd.Series([r[1] for r in rows], dtype="object"),
            "sum_v": pd.Series([r[2] for r in rows], dtype="float64"),
        }
    )


SPLIT = long_table([("a", "m", 4), ("a", "f", 6), ("b", "m", 5), ("c", "f", 1), ("c", "m", 1)])


def split(
    table: pd.DataFrame, *, limit: int | None = None, chronological: bool = False, max_cell_chars: int | None = None
) -> SplitSeries:
    settings = (
        SettingsFactory.build() if max_cell_chars is None else SettingsFactory.build(max_cell_chars=max_cell_chars)
    )
    return build_split_series(table, limit=limit, chronological=chronological, settings=settings)


def test_split_bars_are_ordered_by_total_with_ties_by_x_ascending() -> None:
    result = split(SPLIT)

    assert result.categories == ["a", "b", "c"]  # totals 10, 5, 2
    tied = split(long_table([("z", "m", 3), ("y", "m", 3), ("x", "m", 9)]))
    assert tied.categories == ["x", "y", "z"]


def test_split_names_are_sorted_as_text_and_values_align() -> None:
    result = split(SPLIT)

    assert result.names == ["f", "m"]
    assert result.values[1] == [4, 5, 1]  # noqa: PD011
    assert result.values[0][0] == 6  # noqa: PD011
    assert math.isnan(result.values[0][1])  # noqa: PD011
    assert result.values[0][2] == 1  # noqa: PD011


def test_split_limit_cuts_the_smallest_totals_and_counts_them() -> None:
    result = split(SPLIT, limit=2)

    assert result.categories == ["a", "b"]
    assert result.hidden == 1
    assert result.table["g"].tolist() == ["a", "a", "b"]


def test_split_nothing_is_hidden_within_the_limit() -> None:
    assert split(SPLIT, limit=3).hidden == 0
    assert split(SPLIT, limit=None).hidden == 0


def test_split_chronological_keeps_every_x_in_ascending_order() -> None:
    table = long_table([("2024-03", "m", 1), ("2024-01", "m", 9), ("2024-02", "f", 5)])

    result = split(table, chronological=True)

    assert result.categories == ["2024-01", "2024-02", "2024-03"]
    assert result.hidden == 0


def test_split_a_missing_combination_is_nan() -> None:
    result = split(long_table([("a", "m", 1), ("b", "f", 2)]))

    assert result.categories == ["b", "a"]
    assert result.values[0][0] == 2  # noqa: PD011
    assert math.isnan(result.values[0][1])  # f has no value for a  # noqa: PD011
    assert math.isnan(result.values[1][0])  # m has no value for b  # noqa: PD011
    assert result.values[1][1] == 1  # noqa: PD011


def test_split_groups_without_a_value_are_dropped() -> None:
    result = split(long_table([("a", "m", None), ("b", "m", 2)]))

    assert result.categories == ["b"]
    assert result.table["g"].tolist() == ["b"]


def test_split_table_is_long_in_category_then_name_order() -> None:
    result = split(SPLIT)

    assert result.table.columns.tolist() == ["g", "who", "sum_v"]
    assert list(zip(result.table["g"], result.table["who"], strict=True)) == [
        ("a", "f"),
        ("a", "m"),
        ("b", "m"),
        ("c", "f"),
        ("c", "m"),
    ]
    assert result.table.index.tolist() == [0, 1, 2, 3, 4]


def test_split_categories_and_names_are_shown_like_table_cells() -> None:
    table = long_table([(pd.Timestamp("2024-03-05"), True, 2), (pd.Timestamp("2024-03-04"), False, 1)])

    result = split(table)

    assert result.categories == ["2024-03-05", "2024-03-04"]
    assert result.names == ["false", "true"]


def test_split_cyrillic_names_and_long_cells() -> None:
    table = long_table([("Львів", "жінка", 1), ("z" * 50, "чоловік", 2)])

    result = split(table, max_cell_chars=10)

    assert result.categories == ["z" * 9 + "…", "Львів"]
    assert result.names == ["жінка", "чоловік"]


def test_split_an_empty_table_gives_an_empty_result() -> None:
    result = split(long_table([]))

    assert (result.categories, result.names, result.values, result.hidden) == ([], [], [], 0)  # noqa: PD011
