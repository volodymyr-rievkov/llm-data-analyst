from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from llm_data_analyst.backend.api import app as app_module
from llm_data_analyst.backend.api.app import create_api
from llm_data_analyst.backend.api.deps import get_settings
from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.store import DatasetStore


def test_each_call_builds_a_fresh_app() -> None:
    assert create_api() is not create_api()


def test_lifespan_owns_a_shared_http_client_and_one_store(settings: Settings) -> None:
    app = create_api()
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app):
        http = app.state.http_client
        assert not http.is_closed
        assert isinstance(app.state.store, DatasetStore)

    assert http.is_closed


def test_store_is_built_from_the_settings(mocker: MockerFixture, settings: Settings) -> None:
    store_cls = mocker.patch.object(app_module, "DatasetStore")
    app = create_api()
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app):
        pass

    store_cls.assert_called_once_with(settings.max_datasets, settings.dataset_ttl_s)
