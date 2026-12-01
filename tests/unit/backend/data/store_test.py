from concurrent.futures import ThreadPoolExecutor

import pytest

from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.domain.errors import DatasetNotFoundError
from tests.shared.factories.frames import DataFrameFactory
from tests.unit.mocks import FakeClock

TTL = 100


@pytest.fixture
def store(clock: FakeClock) -> DatasetStore:
    return DatasetStore(max_datasets=2, ttl_s=TTL, clock=clock)


def test_a_stored_dataset_can_be_read_back(store: DatasetStore) -> None:
    df = DataFrameFactory.build()

    assert store.get(store.add(df)) is df


def test_an_unknown_id_is_not_found(store: DatasetStore) -> None:
    with pytest.raises(DatasetNotFoundError):
        store.get("nope")


def test_ids_are_unique_and_hard_to_guess() -> None:
    store = DatasetStore(max_datasets=500, ttl_s=TTL)

    ids = {store.add(DataFrameFactory.build()) for _ in range(300)}

    assert len(ids) == 300
    assert all(len(dataset_id) >= 22 for dataset_id in ids)


def test_a_dataset_idle_for_exactly_the_ttl_is_still_there(store: DatasetStore, clock: FakeClock) -> None:
    dataset_id = store.add(DataFrameFactory.build())

    clock.advance(TTL)

    assert store.get(dataset_id) is not None


def test_a_dataset_idle_for_longer_than_the_ttl_expires(store: DatasetStore, clock: FakeClock) -> None:
    dataset_id = store.add(DataFrameFactory.build())

    clock.advance(TTL + 1)

    with pytest.raises(DatasetNotFoundError):
        store.get(dataset_id)
    assert len(store) == 0


def test_reading_a_dataset_resets_its_idle_time(store: DatasetStore, clock: FakeClock) -> None:
    dataset_id = store.add(DataFrameFactory.build())

    for _ in range(3):
        clock.advance(TTL - 1)
        store.get(dataset_id)

    assert len(store) == 1


def test_expired_datasets_are_dropped_when_another_is_added(store: DatasetStore, clock: FakeClock) -> None:
    store.add(DataFrameFactory.build())
    store.add(DataFrameFactory.build())
    clock.advance(TTL + 1)

    store.add(DataFrameFactory.build())

    assert len(store) == 1


def test_the_least_recently_used_dataset_is_evicted_when_full(store: DatasetStore) -> None:
    first = store.add(DataFrameFactory.build())
    second = store.add(DataFrameFactory.build())
    store.get(first)

    third = store.add(DataFrameFactory.build())

    assert len(store) == 2
    assert store.get(first) is not None
    assert store.get(third) is not None
    with pytest.raises(DatasetNotFoundError):
        store.get(second)


def test_the_store_never_holds_more_than_the_limit(store: DatasetStore) -> None:
    for _ in range(5):
        store.add(DataFrameFactory.build())

    assert len(store) == 2


def test_many_threads_can_add_and_read_at_once() -> None:
    store = DatasetStore(max_datasets=1000, ttl_s=TTL)

    def work(_: int) -> str:
        dataset_id = store.add(DataFrameFactory.build())
        store.get(dataset_id)
        return dataset_id

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(work, range(400)))

    assert len(set(ids)) == 400
    assert len(store) == 400
