import csv
import io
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


class DataFrameFactory:
    """Builds a small typed DataFrame, like the loader would return."""

    @classmethod
    def build(cls, columns: dict[str, list[Any]] | None = None) -> pd.DataFrame:
        return pd.DataFrame(CsvFactory.default_columns if columns is None else columns)
