"""In-memory, thread-safe storage of uploaded datasets with idle expiry and least-recently-used eviction."""

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

from llm_data_analyst.backend.domain.errors import DatasetNotFoundError


@dataclass
class _Entry:
    df: pd.DataFrame
    last_used: float


class DatasetStore:
    """Holds DataFrames by id. Callers must treat the returned frames as read-only."""

    def __init__(self, max_datasets: int, ttl_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._max_datasets = max_datasets
        self._ttl_s = ttl_s
        self._clock = clock
        self._entries: OrderedDict[str, _Entry] = OrderedDict()  # oldest use first
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def add(self, df: pd.DataFrame) -> str:
        with self._lock:
            self._drop_expired()
            self._make_room()
            dataset_id = secrets.token_urlsafe(16)
            self._entries[dataset_id] = _Entry(df, self._clock())
            return dataset_id

    def get(self, dataset_id: str) -> pd.DataFrame:
        with self._lock:
            self._drop_expired()
            entry = self._entries.get(dataset_id)
            if entry is None:
                raise DatasetNotFoundError
            entry.last_used = self._clock()
            self._entries.move_to_end(dataset_id)
            return entry.df

    def _drop_expired(self) -> None:
        now = self._clock()
        expired = [key for key, entry in self._entries.items() if now - entry.last_used > self._ttl_s]
        for key in expired:
            del self._entries[key]

    def _make_room(self) -> None:
        while len(self._entries) >= self._max_datasets:
            self._entries.popitem(last=False)
