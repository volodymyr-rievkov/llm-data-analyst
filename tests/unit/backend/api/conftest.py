import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pytest_mock import MockerFixture

from llm_data_analyst.backend.api.app import create_api
from llm_data_analyst.backend.api.deps import get_agent, get_llm_client, get_settings, get_store
from llm_data_analyst.backend.config import Settings
from llm_data_analyst.backend.data.store import DatasetStore
from llm_data_analyst.backend.domain.models import AgentResult
from tests.shared.factories.chat import AgentResultFactory
from tests.shared.factories.config import SettingsFactory
from tests.shared.scripted_llm import ScriptedLLM

API_KEY = "gsk_super_secret_key"


@pytest.fixture
def settings() -> Settings:
    return SettingsFactory.build()


@pytest.fixture
def store(settings: Settings) -> DatasetStore:
    return DatasetStore(settings.max_datasets, settings.dataset_ttl_s)


@pytest.fixture
def result() -> AgentResult:
    return AgentResultFactory.build(with_chart=True)


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM([])


@pytest.fixture
def agent(mocker: MockerFixture, result: AgentResult) -> object:
    return mocker.AsyncMock(return_value=result)


@pytest.fixture
def api(settings: Settings, store: DatasetStore, llm: ScriptedLLM, agent: object) -> FastAPI:
    app = create_api()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[get_agent] = lambda: agent
    return app


@pytest.fixture
def client(api: FastAPI) -> TestClient:
    return TestClient(api, raise_server_exceptions=False)
