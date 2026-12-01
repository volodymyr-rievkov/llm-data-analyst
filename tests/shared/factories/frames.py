import csv
import io
from collections.abc import Mapping
from typing import Any

import pandas as pd


class CsvFactory:
    """Builds the raw bytes of a CSV file, as an upload would deliver them."""

    default_columns: dict[str, list[Any]] = {  # noqa: RUF012
        "name": ["Anna", "Bohdan", "Chris"],
        "age": [31, 25, 47],
        "city": ["Lviv", "Kyiv", "Odesa"],
    }

    @classmethod
    def build(
        cls,
        columns: dict[str, list[Any]] | None = None,
        delimiter: str = ",",
        encoding: str = "utf-8",
        bom: bool = False,
    ) -> bytes:
        columns = cls.default_columns if columns is None else columns
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(zip(*columns.values(), strict=True))
        raw = buffer.getvalue().encode(encoding)
        return b"\xef\xbb\xbf" + raw if bom else raw

    @classmethod
    def ukrainian_sales(cls) -> bytes:
        """Twelve monthly rows as an old Excel export: cp1251, `;` separated, decimal commas."""
        cities = [
            "Львів",
            "Львів",
            "Київ",
            "Київ",
            "Одеса",
            "Львів",
            "Київ",
            "Одеса",
            "Львів",
            "Київ",
            "Одеса",
            "Львів",
        ]
        columns: dict[str, list[Any]] = {
            "Регіон": cities,
            "Товар": ["Кава", "Чай"] * 6,
            "Кількість": list(range(1, 13)),
            "Ціна": [f"{10 * i},5" if i % 2 else f"{10 * i},0" for i in range(1, 13)],
            "Дата": [f"2024-{month:02d}-10" for month in range(1, 13)],
        }
        return cls.build(columns, delimiter=";", encoding="cp1251")


class DataFrameFactory:
    """Builds a small typed DataFrame, like the loader would return."""

    @classmethod
    def build(cls, columns: Mapping[str, Any] | None = None) -> pd.DataFrame:
        return pd.DataFrame(CsvFactory.default_columns if columns is None else columns)

    @classmethod
    def typed(cls) -> pd.DataFrame:
        """One column of each kind, with a null in every column (the last row has nulls only)."""
        return pd.DataFrame(
            {
                "city": pd.Series(["Lviv", "Kyiv", "a.*b", None], dtype="str"),
                "age": pd.Series([30, 20, 40, None], dtype="Int64"),
                "score": pd.Series([1.5, 2.5, 3.5, None], dtype="float64"),
                "day": pd.to_datetime(
                    pd.Series(["2024-03-05 10:30:00", "2024-03-06 00:00:00", "2024-03-07 23:59:00", None])
                ),
                "ok": pd.Series([True, False, True, None], dtype="boolean"),
            }
        )

    @classmethod
    def sales(cls) -> pd.DataFrame:
        """Eight hand-checkable rows. Row 6 has no region, row 7 has no product, row 4 has no price."""
        return pd.DataFrame(
            {
                "region": pd.Series(["N", "N", "N", "S", "S", "S", None, "E"], dtype="str"),
                "product": pd.Series(["a", "b", "a", "a", "b", "b", "a", None], dtype="str"),
                "qty": pd.Series([1, 2, 3, 4, 5, 6, 7, 8], dtype="Int64"),
                "price": pd.Series([10.0, 20.0, 30.0, 40.0, None, 60.0, 70.0, 80.0], dtype="float64"),
                "day": pd.to_datetime(
                    pd.Series(
                        [
                            "2024-01-05",
                            "2024-01-20",
                            "2024-02-10",
                            "2024-02-11",
                            "2025-01-01",
                            "2025-01-01",
                            "2024-01-05",
                            "2024-03-01",
                        ]
                    )
                ),
            }
        )
