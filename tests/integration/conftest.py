from typing import Any

import pytest

from llm_data_analyst.backend.data.loader import load_csv
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.domain.models import ToolContext
from tests.shared.factories.config import SettingsFactory
from tests.shared.factories.frames import CsvFactory


@pytest.fixture
def sales_context() -> ToolContext:
    """A context built the way the app builds it: upload bytes, load, store, then read back by id."""
    settings = SettingsFactory.build()
    store = DatasetStore(settings.max_datasets, settings.dataset_ttl_s)
    dataset_id = store.add(load_csv(CsvFactory.ukrainian_sales(), settings.max_upload_bytes))
    return ToolContext(df=store.get(dataset_id), settings=settings)


@pytest.fixture
def mixed_context() -> ToolContext:
    """Six rows with every column kind and some empty cells, loaded and stored like an upload."""
    settings = SettingsFactory.build()
    columns: dict[str, list[Any]] = {
        "name": ["alpha", "beta", "gamma", "delta", "epsilon", ""],
        "flag": ["true", "false", "true", "", "false", "true"],
        "score": [1, 2, 3, 4, 100, ""],
        "other": [2, 4, 6, 8, 10, 12],
        "const": [5, 5, 5, 5, 5, 5],
        "when": ["2024-01-05", "2024-02-05", "2024-03-05", "2024-04-05", "", "2024-06-05"],
        "grp": ["x", "x", "y", "y", "y", "x"],
    }
    store = DatasetStore(settings.max_datasets, settings.dataset_ttl_s)
    dataset_id = store.add(load_csv(CsvFactory.build(columns), settings.max_upload_bytes))
    return ToolContext(df=store.get(dataset_id), settings=settings)
