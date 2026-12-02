import csv
import re

from llm_data_analyst.frontend.assets import SAMPLE_CSV

COLUMNS = [
    "order_id",
    "date",
    "city",
    "category",
    "product",
    "quantity",
    "unit_price",
    "discount",
    "payment",
    "returned",
]
CYRILLIC = re.compile("[\u0400-\u04ff]+")


def test_file_exists_and_is_small() -> None:
    assert SAMPLE_CSV.name == "sample_sales.csv"
    assert 0 < SAMPLE_CSV.stat().st_size <= 30_000


def test_header_has_the_ten_columns_in_order() -> None:
    with SAMPLE_CSV.open(encoding="utf-8", newline="") as file:
        assert next(csv.reader(file)) == COLUMNS


def test_has_200_rows(rows: list[dict[str, str]]) -> None:
    assert len(rows) == 200


def test_cities_are_cyrillic(rows: list[dict[str, str]]) -> None:
    cities = {row["city"] for row in rows}

    assert len(cities) == 6
    assert all(CYRILLIC.fullmatch(city) for city in cities)


def test_quantity_has_one_outlier(rows: list[dict[str, str]]) -> None:
    outlier = next(row for row in rows if row["order_id"] == "137")
    others = [int(row["quantity"]) for row in rows if row["order_id"] != "137"]

    assert outlier["quantity"] == "250"
    assert max(others) <= 10
    assert min(others) >= 1


def test_discount_has_eight_empty_cells(rows: list[dict[str, str]]) -> None:
    assert sum(row["discount"] == "" for row in rows) == 8


def test_returned_is_true_or_false_with_twenty_true(rows: list[dict[str, str]]) -> None:
    values = [row["returned"] for row in rows]

    assert set(values) == {"true", "false"}
    assert values.count("true") == 20


def test_payment_values(rows: list[dict[str, str]]) -> None:
    assert {row["payment"] for row in rows} == {"card", "cash", "online"}


def test_dates_cover_twelve_months_of_2025(rows: list[dict[str, str]]) -> None:
    months = {row["date"][:7] for row in rows}

    assert months == {f"2025-{month:02d}" for month in range(1, 13)}
