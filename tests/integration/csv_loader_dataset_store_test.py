import pandas as pd
import pytest

from llm_data_analyst.backend.data.loader import load_csv
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.data.summary import describe_dataset
from llm_data_analyst.backend.domain.errors import DatasetNotFoundError, DatasetTooLargeError, InvalidCsvError
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import CsvFactory

MAX_BYTES = SettingsFactory.build().max_upload_bytes


def load(raw: bytes) -> pd.DataFrame:
    return load_csv(raw, MAX_BYTES)


def test_an_uploaded_file_comes_back_from_the_store_by_its_id() -> None:
    store = DatasetStore(max_datasets=5, ttl_s=60)
    loaded = load(CsvFactory.build())

    dataset_id = store.add(loaded)

    pd.testing.assert_frame_equal(store.get(dataset_id), loaded)


def test_a_cyrillic_semicolon_file_keeps_its_names_and_kinds_in_the_store() -> None:
    store = DatasetStore(max_datasets=5, ttl_s=60)

    stored = store.get(store.add(load(CsvFactory.ukrainian_sales())))

    assert stored.columns.tolist() == ["Регіон", "Товар", "Кількість", "Ціна", "Дата"]
    assert stored["Ціна"].iloc[0] == 10.5
    assert str(stored["Дата"].dtype).startswith("datetime64")
    assert stored["Регіон"].iloc[2] == "Київ"


def test_two_uploads_get_different_ids_and_stay_separate() -> None:
    store = DatasetStore(max_datasets=5, ttl_s=60)
    first = store.add(load(CsvFactory.build({"a": [1, 2]})))
    second = store.add(load(CsvFactory.build({"b": [3, 4, 5]})))

    assert first != second
    assert store.get(first).columns.tolist() == ["a"]
    assert len(store.get(second)) == 3


def test_an_unknown_id_is_not_found() -> None:
    with pytest.raises(DatasetNotFoundError):
        DatasetStore(max_datasets=5, ttl_s=60).get("missing")


def test_the_oldest_upload_is_dropped_when_the_store_is_full() -> None:
    store = DatasetStore(max_datasets=1, ttl_s=60)
    first = store.add(load(CsvFactory.build()))
    second = store.add(load(CsvFactory.build()))

    assert len(store) == 1
    assert len(store.get(second)) == 3
    with pytest.raises(DatasetNotFoundError):
        store.get(first)


def test_an_upload_expires_after_its_time_to_live() -> None:
    now = [0.0]
    store = DatasetStore(max_datasets=5, ttl_s=60, clock=lambda: now[0])
    dataset_id = store.add(load(CsvFactory.build()))

    now[0] = 61.0

    with pytest.raises(DatasetNotFoundError):
        store.get(dataset_id)


NEWLINE = bytes([10])


def lines(*rows: bytes) -> bytes:
    """A file made of the given rows, each ended by a newline."""
    return NEWLINE.join(rows) + NEWLINE


BAD_UPLOADS = {
    "empty": b"",
    "header only": lines(b"a,b"),
    "undecodable bytes": bytes([97, 44, 98, 10, 152, 44, 49]),
    "a row longer than the header": lines(b"a,b", b"1,2,3,4"),
}


@pytest.mark.parametrize("raw", BAD_UPLOADS.values(), ids=BAD_UPLOADS.keys())
def test_a_bad_file_is_rejected_before_anything_is_stored(raw: bytes) -> None:
    store = DatasetStore(max_datasets=5, ttl_s=60)

    with pytest.raises(InvalidCsvError):
        store.add(load(raw))

    assert len(store) == 0


def test_a_file_over_the_size_limit_is_rejected_before_anything_is_stored() -> None:
    store = DatasetStore(max_datasets=5, ttl_s=60)

    with pytest.raises(DatasetTooLargeError):
        store.add(load_csv(CsvFactory.build(), max_bytes=10))

    assert len(store) == 0


def test_repeated_column_names_are_made_unique_in_the_stored_dataset() -> None:
    store = DatasetStore(max_datasets=5, ttl_s=60)

    stored = store.get(store.add(load(lines(b"a,a", b"1,2"))))

    assert stored.columns.tolist() == ["a", "a_2"]


def test_the_summary_of_a_stored_dataset_lists_kinds_and_json_safe_preview_rows() -> None:
    store = DatasetStore(max_datasets=5, ttl_s=60)
    raw = CsvFactory.build({"name": ["Anna", ""], "age": [31, 25], "since": ["2024-01-05", "2024-02-06"]})

    info = describe_dataset(store.get(store.add(load(raw))))

    assert info.rows == 2
    assert [(c.name, c.kind) for c in info.columns] == [("name", "text"), ("age", "number"), ("since", "date")]
    assert info.preview == [
        {"name": "Anna", "age": 31, "since": "2024-01-05T00:00:00"},
        {"name": None, "age": 25, "since": "2024-02-06T00:00:00"},
    ]
